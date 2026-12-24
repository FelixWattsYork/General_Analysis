"""outcomes on small synthetic cubes of the three layouts met by Fusion_PhD-941v.

GS2 legacy (sample x ky(1), eigenfunctions only), NSTX (per-sample ky, phi/apar, no ky dim), GFTM (mode dim).
Samples: 0 tearing apar, omega < 0 -> MTM; 1 ballooning apar, omega > 0 -> KBM (no fluxes, so no chi);
2 gamma < 0 -> stable; 3 tearing apar, omega > 0 -> none.
"""
import numpy as np
import pytest
import xarray as xr
from pyrokinetics import Pyro, PyroHypercube, template_dir
from pyrokinetics.pyroscan import PyroScanGKOutput
from pyrokinetics.units import ureg

from general_analysis import outcomes as oc

GAMMA = np.array([0.2, 0.3, -0.1, 0.1])
OMEGA = np.array([-0.5, 0.4, 0.2, 0.3])
EXPECTED = ["MTM", "KBM", "stable", "none"]
THETA = np.linspace(-3 * np.pi, 3 * np.pi, 193)
TEARING = np.exp(-THETA**2)                 # even apar: T = 1
BALLOONING = THETA * np.exp(-THETA**2)      # odd apar: T = 0


def write_cube(tmp_path, gk_code, per_sample_ky=False, modes=0):
    """A 4-sample hypercube on pyro's GS2 template, written as pyroscan.json + pyroscan_base.input + cube.nc."""
    pyro = Pyro(gk_file=template_dir / "input.gs2")
    params = {"shat": [0.5, 0.8, 1.1, 1.4], **({"ky": [0.1, 0.2, 0.3, 0.4]} if per_sample_ky else {})}
    if gk_code != "GS2":
        pyro.convert_gk_code(gk_code)
    scan = PyroHypercube(pyro, parameter_dict=params, sample_names=[f"iteration_{i}" for i in range(4)])
    scan.load_default_parameter_keys()
    scan.add_parameter_key("shat", "local_geometry", ["shat"])
    scan.write(base_directory=tmp_path)
    norms = scan.base_pyro.norms.pyrokinetics
    rate = norms.vref / norms.lref
    apar = np.array([TEARING, BALLOONING, TEARING, TEARING])
    eig = np.stack([np.exp(-THETA**2) * np.ones((4, 1)), apar], axis=1) + 0j          # (sample, field, theta)
    data = {"growth_rate": GAMMA, "mode_frequency": OMEGA}
    dims = ("sample",)
    if modes:  # mode 0 is the case above, mode 1 a slower copy
        data = {k: np.stack([v, v / 2], axis=-1) for k, v in data.items()}
        eig = np.stack([eig, eig], axis=-1)
        dims += ("mode",)
    if not per_sample_ky:
        data = {k: np.expand_dims(v, 1) for k, v in data.items()}
        dims = ("sample", "ky", *dims[1:])
    ds = xr.Dataset({k: (dims, v * rate) for k, v in data.items()},
                    coords={"sample": np.arange(4), "sample_name": ("sample", scan.sample_names),
                            "theta": THETA, "field": ["phi", "apar"]})
    if not per_sample_ky:
        ds = ds.assign_coords(ky=[0.3])
    if modes:
        ds = ds.assign_coords(mode=[0, 1])
    eig_dims = ("sample", "field", "theta", *(("mode",) if modes else ()))
    if per_sample_ky and not modes:  # the NSTX layout: phi and apar as their own variables
        ds["phi"] = (("sample", "theta"), eig[:, 0] * norms.rhoref)
        ds["apar"] = (("sample", "theta"), eig[:, 1] * norms.rhoref)
    ds["eigenfunctions"] = (eig_dims, eig * ureg.dimensionless)
    PyroScanGKOutput(ds, norms=scan.base_pyro.norms).to_netcdf(tmp_path / "cube.nc")
    return tmp_path


@pytest.mark.parametrize("per_sample_ky", [False, True])
def test_gs2_layouts(tmp_path, per_sample_ky):
    scan = oc.load(write_cube(tmp_path, "GS2", per_sample_ky))
    table = oc.outcomes(scan)
    assert table["mode_type"].values.ravel().tolist() == EXPECTED
    np.testing.assert_allclose(table["tearing_parameter"].values.ravel()[[0, 1]], [1, 0], atol=1e-6)
    # GS2 units: rates in vref_most_probable = sqrt(2) vref_nrl, so gamma_gs2 = gamma_pyro / sqrt(2)
    np.testing.assert_allclose(table["growth_rate"].values.ravel(), GAMMA / np.sqrt(2))
    assert "vref_most_probable" in table["growth_rate"].attrs["units"]
    assert table["extent"].sizes["field"] == 2 and np.isfinite(table["extent"]).all()
    assert table["extent_basis_angle"].dims == table["extent"].dims and np.isfinite(table["extent_basis_angle"]).all()


def test_run_theta_saved_per_ky(tmp_path):
    """The GS2 hypercubes carry run_theta(sample, ky, theta): same extents as with the shared theta."""
    scan = oc.load(write_cube(tmp_path, "GS2"))
    shared = oc.outcomes(scan)["extent_basis_angle"]
    data = scan.gk_output.data
    data["eigenfunctions"] = data["eigenfunctions"].expand_dims(ky=data["ky"], axis=1)
    scan.gk_output.data = data.assign_coords(run_theta=(("sample", "ky", "theta"), np.broadcast_to(THETA, (4, 1, THETA.size))))
    np.testing.assert_allclose(oc.outcomes(scan)["extent_basis_angle"].isel(ky=0).values, shared.values)


def test_gftm_modes_in_gs2_reference_units(tmp_path):
    reference = oc.load(write_cube(tmp_path / "gs2", "GS2"))
    table = oc.outcomes(oc.load(write_cube(tmp_path / "gftm", "GFTM", modes=2), reference=reference.base_pyro))
    assert table["mode_type"].isel(mode=0).values.ravel().tolist() == EXPECTED
    assert table["dominant_mode"].values.ravel().tolist() == [0, 0, 1, 0]  # sample 2: -0.05 > -0.1
    np.testing.assert_allclose(table["growth_rate"].isel(mode=0).values.ravel(), GAMMA / np.sqrt(2))
    np.testing.assert_allclose(table["ky"].values, reference.gk_output.data["ky"].values)


def test_species_profiles_sample_by_ky_grid():
    """A hypercube with a ky grid axis beside sample (the GS2 kbm_new_format layout): one sample_pyro per (sample, ky)."""
    from general_analysis.mode_classification import _species_profiles
    from pyrokinetics import PyroScan
    pyro = Pyro(gk_file=template_dir / "input.gs2")
    scan = PyroScan(pyro, cube={"shat": [0.5, 0.8, 1.1]}, grid={"ky": [0.1, 0.2]})
    scan.load_default_parameter_keys()
    scan.add_parameter_key("shat", "local_geometry", ["shat"])
    species = list(pyro.local_species.names)
    temp, _, _ = _species_profiles(scan, species)
    assert temp.dims == ("sample", "ky", "species") and temp.shape == (3, 2, len(species))
    assert np.allclose(temp.values, [float(pyro.local_species[name].temp.m) for name in species])
