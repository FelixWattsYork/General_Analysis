"""Consensus KBM / MTM / neither classification of linear gyrokinetic modes (Fusion_PhD-7k70).

Three indicators:
  T      tearing parameter |int A_par dl| / int |A_par| dl (Hatch et al. 2012, PRL 108, 235002)
  omega  signed mode frequency, ion direction > 0, electron direction < 0
  chi    chi_e/chi_i from chi_s = (Q_s - 1.5 T_s Gamma_s)/(n_s T_s a/L_Ts)
         (Kotschenreuther et al. 2019, NF 59 096001; Kennedy et al. 2023)

Purpose: find regions of parameter space that are CLEARLY one mode type, so this is a tough consensus
filter: anything not agreeing on every indicator is 'neither'.
"""
import numpy as np
import xarray as xr
from pyrokinetics import Pyro
from pyrokinetics.diagnostics.field_line import FieldLine

# Pyrokinetics' convention: mode_frequency > 0 is the ion direction, < 0 the electron direction.
# Source: pyrokinetics gk_code/cgyro.py ("-ve is electron direction"), gene.py ("Match pyro
# convention for ion/electron direction"); confirmed on our GS2 data in
# Fusion_PhD results/mode_classification (NSTX MTM cases are omega < 0, see README).
ION_DIRECTION = +1

# ---- default cutoffs. User's final criteria, 2026-10-01 (Fusion_PhD docs/mode_filtering.md, Fusion_PhD-lqwx) ----
T_BAL = 0.05           # KBM: T below this (ballooning parity)
T_TEAR = 0.15          # MTM: T above this (tearing parity)
CHI_KBM = (0.25, 4.0)  # KBM: chi_e/chi_i band


def _magnitude(da):
    return da.pint.dequantify() if hasattr(da, "pint") else da


def _species_profiles(source, species):
    """(temp, dens, inverse_lt) of each species as DataArrays on the output's scan dims (none for a single Pyro)."""
    if isinstance(source, Pyro):
        pyros, dims, shape = [source], (), ()
    else:  # PyroScan / PyroHypercube: sample_pyro applies each run's parameters and derived settings; empty output = no slicing
        layout = source.output_layout()
        dims, shape = layout.dims, layout.shape
        runs = [dict(zip(dims, index)) for index in np.ndindex(*shape)]  # C order = sample_pyro's flat position
        # a hypercube with grid axes besides sample (sample x ky) takes one index per axis, else the flat position
        pyros = (source.sample_pyro(run.pop("sample"), gk_output=xr.Dataset(), **run) if "sample" in run and len(run) > 1
                 else source.sample_pyro(i, gk_output=xr.Dataset()) for i, run in enumerate(runs))
    values = np.array([[[float(getattr(pyro.local_species[name], key).m) for name in species]
                        for key in ("temp", "dens", "inverse_lt")] for pyro in pyros])
    values = values.reshape(*shape, 3, len(species))
    return [xr.DataArray(values[..., k, :], dims=(*dims, "species"), coords={"species": species}) for k in range(3)]


def classify_modes(source, t_bal=T_BAL, t_tear=T_TEAR, chi_kbm=CHI_KBM):
    """source.gk_output with a 'mode_type' field added: 'KBM', 'MTM' or 'neither' for every mode (and 'chi_ratio' when used).

    source: a Pyro, PyroScan or PyroHypercube with gk_output loaded. Scans need 'tearing_parameter' in their output
    (load_gk_output(load_tearing_parameter=True)); a single Pyro's T is computed here from its apar.
    KBM: omega > 0, T < t_bal and chi_kbm[0] < chi_e/chi_i < chi_kbm[1].  MTM: omega < 0, T > t_tear.
    chi_kbm=None drops the chi criterion; it is also dropped when the output has no fluxes or is per 'mode'
    (TGLF/GFTM: no per-mode flux weights, Fusion_PhD-9lgj).
    """
    gk_output = source.gk_output
    data = gk_output.data
    if isinstance(source, Pyro):
        tearing = FieldLine(source).compute_linear_tearing_parameter()
    elif "tearing_parameter" in data:
        tearing = data["tearing_parameter"]
    else:
        raise KeyError("no 'tearing_parameter' in the scan output: load it with load_gk_output(load_tearing_parameter=True)")
    tearing, omega = _magnitude(tearing), ION_DIRECTION * _magnitude(data["mode_frequency"])

    is_kbm = (omega > 0) & (tearing < t_bal)
    if chi_kbm is not None and "heat" in data and "particle" in data and "mode" not in data.dims:
        species = [str(name) for name in data.species.values]
        temp, dens, inverse_lt = _species_profiles(source, species)
        conductive = _magnitude(data["heat"]).sum("field") - 1.5 * temp * _magnitude(data["particle"]).sum("field")
        weight = dens * temp * inverse_lt
        with np.errstate(divide="ignore", invalid="ignore"):  # zero-flux (non-converged) runs give nan -> 'neither'
            chi_e = conductive.sel(species="electron") / weight.sel(species="electron")
            chi_i = (conductive.drop_sel(species="electron").sum("species", skipna=False)
                     / weight.drop_sel(species="electron").sum("species", skipna=False))
            chi_ratio = chi_e / chi_i
        data["chi_ratio"] = chi_ratio
        is_kbm = is_kbm & (chi_kbm[0] < chi_ratio) & (chi_ratio < chi_kbm[1])
    is_mtm = (omega < 0) & (tearing > t_tear)

    data["mode_type"] = xr.where(is_kbm, "KBM", xr.where(is_mtm, "MTM", "neither"))
    return gk_output
