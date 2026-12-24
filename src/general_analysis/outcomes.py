"""Run-outcome tables (Fusion_PhD-941v): the scan's raw output reduced to one number per run (and mode), in GS2 units.

pyroscan.nc / cube.nc (raw, source of truth) -> outcomes (this module) -> notebooks that plot from the outcome tables.
Pyrokinetics does the loading, the unit conversion, the tearing parameter (computed on load for a cube saved
without it) and the extent (Extent);
mode_classification.classify_modes does the labelling. What is here is the part pyro does not have: putting another
code's output in the GS2 reference's units, and the outcome labels (KBM / MTM / none / stable).
"""
from pathlib import Path

import numpy as np
import xarray as xr
from pyrokinetics import PyroHypercube
from pyrokinetics.diagnostics.extent import Extent
from pyrokinetics.diagnostics.field_line import FieldLine

from general_analysis import mode_classification as mc

LABELS = ("KBM", "MTM", "none", "stable")
EXTENT_FRACTION = 0.95  # Extent's default: the theta width holding 95% of |eigenfunction|^2
BASIS_EXTENT = ("Extent of |eigenfunction|^2 (extent_fraction of its integral) in the basis angle theta_b = "
                "2 pi l_par/L_turn of each sample's geometry (pyrokinetics FieldLine.compute_basis_angle), radians")
OUTCOMES = ("growth_rate", "growth_rate_tolerance", "mode_frequency", "mode_frequency_tolerance", "tearing_parameter",
            "apar_even_fraction", "phi_even_fraction", "chi_ratio", "extent", "gaussian_width")


def load(cube_dir, reference=None, chunks=None):
    """PyroHypercube of a cube directory (pyroscan.json beside pyroscan.nc or a legacy cube.nc), output in GS2 units.

    GS2 units are the reference GS2 deck's own convention (gk_input.norm_convention, as GyroRun units: gs2).
    reference: the GS2 deck (a Pyro) whose units to use, for another code's scan: the GS2 scan's base_pyro, or the GS2
    template its decks were converted from when the GS2 scan is not there; None for the GS2 scan itself.
    chunks: dask chunks, to read a cube larger than memory lazily (pyro load_gk_output), e.g. one numerics point each.
    Another code's output is read in pyrokinetics units, which name the same physical references in every code,
    and converted with the reference's norms: its decks were written from the same GS2 cases.
    """
    cube_dir = Path(cube_dir)
    netcdf_file = next(cube_dir / name for name in ("pyroscan.nc", "cube.nc") if (cube_dir / name).exists())
    scan = PyroHypercube(pyroscan_json=cube_dir / "pyroscan.json", load_base_pyro=True)
    gs2_pyro = reference or scan.base_pyro
    convention = gs2_pyro.gk_input.norm_convention
    if reference is None:
        scan.load_gk_output(netcdf_file=netcdf_file, output_convention=convention, load_tearing_parameter=True,
                            chunks=chunks)
    else:
        convention = getattr(gs2_pyro.norms, convention)
        scan.load_gk_output(netcdf_file=netcdf_file, load_tearing_parameter=True, chunks=chunks)
        scan.gk_output._norms = gs2_pyro.norms
        scan.gk_output.to(convention, convention.context)
    return scan


def mode_type(table):
    """classify_modes' label under the outcome names: 'neither' -> 'none'; 'stable' where gamma <= 0 or NaN."""
    label = table["mode_type"].where(table["mode_type"] != "neither", "none")
    return label.where(table["growth_rate"] > 0, "stable")


def outcomes(scan):
    """The outcome table of one loaded scan: OUTCOMES present in it, plus mode_type and (per 'mode') dominant_mode.

    Plain numbers, each with a 'units' attribute. Fields, eigenfunctions and fluxes are dropped: they stay in the cube.
    """
    mc.classify_modes(scan)
    Extent(scan.gk_output, fraction=EXTENT_FRACTION)
    data = scan.gk_output.data

    # the same extent in theta_b, TGLF/GFTM's Hermite coordinate; theta_b depends on geometry, so on the scan point
    axes = [name for name, _ in scan.axes()]
    points = [name for name in axes if name in data.dims and name != "ky"]
    theta = data["run_theta"] if "run_theta" in data.coords else data["theta"]
    theta_dims = [*points, *(["ky"] if "ky" in theta.dims else []), "theta"]  # GS2 hypercubes save run_theta per ky too
    theta = theta.reset_coords(drop=True).broadcast_like(data[points + ["theta"]]).transpose(*theta_dims)
    values = np.asarray(getattr(theta.data, "magnitude", theta.data), dtype=float)
    basis_angle = np.empty(values.shape)
    for point in np.ndindex(values.shape[:len(points)]):
        index = {name: 0 for name in axes} | dict(zip(points, point))
        if "sample" in scan.joint_axes and len(axes) > 1:
            pyro = scan.sample_pyro(index.pop("sample"), gk_output=xr.Dataset(), **index)
        else:
            flat = np.ravel_multi_index([index[name] for name in axes], [scan.axis_length(name) for name in axes])
            pyro = scan.sample_pyro(flat, gk_output=xr.Dataset())
        basis_angle[point] = FieldLine(pyro).compute_basis_angle(values[point])
    power = data["eigenfunctions_squared"] if "eigenfunctions_squared" in data else abs(data["eigenfunctions"]) ** 2
    power = power.assign_coords(run_theta=(theta_dims, basis_angle))
    extent_basis_angle = Extent._compute(power, EXTENT_FRACTION)[0].reset_coords(drop=True)

    table = data[[name for name in OUTCOMES if name in data]].pint.dequantify()
    table["extent_basis_angle"] = extent_basis_angle.assign_attrs(units="radian", long_name=BASIS_EXTENT)
    table["mode_type"] = data["mode_type"]
    table["mode_type"] = mode_type(table)
    if "kx" in table.dims:
        table = table.squeeze("kx", drop=True)
    if "mode" in table.dims:  # argmax of growth_rate, never mode 0 (CLAUDE.md); all-NaN runs get -1
        unstable = table["growth_rate"].fillna(-float("inf"))
        table["dominant_mode"] = unstable.argmax("mode").where(table["growth_rate"].notnull().any("mode"), -1)
    table.attrs = {"extent_fraction": EXTENT_FRACTION, "extent_basis_angle": BASIS_EXTENT, "mode_type_labels": " / ".join(LABELS),
                   "T_BAL": mc.T_BAL, "T_TEAR": mc.T_TEAR, "CHI_KBM": list(mc.CHI_KBM),
                   "mode_frequency_sign": "pyrokinetics: > 0 ion direction, < 0 electron direction"}
    return table
