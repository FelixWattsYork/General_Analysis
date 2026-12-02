"""Run-outcome tables (Fusion_PhD-941v): the scan's raw output reduced to one number per run (and mode), in GS2 units.

pyroscan.nc / cube.nc (raw, source of truth) -> outcomes (this module) -> notebooks that plot from the outcome tables.
Pyrokinetics does the loading, the unit conversion, the tearing parameter (FieldLine) and the extent (Extent);
mode_classification.classify_modes does the labelling. What is here is the part pyro does not have: putting another
code's output in the GS2 reference's units, computing the tearing parameter on a cube saved without it, and the
outcome labels (KBM / MTM / none / stable).
"""
from pathlib import Path

import xarray as xr
from pyrokinetics import PyroHypercube
from pyrokinetics.diagnostics.extent import Extent
from pyrokinetics.diagnostics.field_line import FieldLine

from general_analysis import mode_classification as mc

LABELS = ("KBM", "MTM", "none", "stable")
EXTENT_FRACTION = 0.95  # Extent's default: the theta width holding 95% of |eigenfunction|^2
OUTCOMES = ("growth_rate", "growth_rate_tolerance", "mode_frequency", "mode_frequency_tolerance", "tearing_parameter",
            "apar_even_fraction", "phi_even_fraction", "chi_ratio", "extent", "gaussian_width")


def load(cube_dir, reference=None):
    """PyroHypercube of a cube directory (pyroscan.json beside pyroscan.nc or a legacy cube.nc), output in GS2 units.

    GS2 units are the reference GS2 deck's own convention (gk_input.norm_convention, as GyroRun units: gs2).
    reference: the GS2 scan of the same database, for another code's scan; None for the GS2 scan itself.
    Another code's output is read in pyrokinetics units, which name the same physical references in every code,
    and converted with the reference's norms: its decks were written from the same GS2 cases.
    """
    cube_dir = Path(cube_dir)
    netcdf_file = next(cube_dir / name for name in ("pyroscan.nc", "cube.nc") if (cube_dir / name).exists())
    scan = PyroHypercube(pyroscan_json=cube_dir / "pyroscan.json", load_base_pyro=True)
    gs2_pyro = (reference or scan).base_pyro
    convention = gs2_pyro.gk_input.norm_convention
    if reference is None:
        scan.load_gk_output(netcdf_file=netcdf_file, output_convention=convention)
    else:
        convention = getattr(gs2_pyro.norms, convention)
        scan.load_gk_output(netcdf_file=netcdf_file)
        scan.gk_output._norms = gs2_pyro.norms
        scan.gk_output.to(convention, convention.context)
    return scan


def add_tearing_parameter(scan):
    """Add tearing_parameter, apar_even_fraction and phi_even_fraction to a cube saved without them.

    The same FieldLine calls as load_gk_output(load_tearing_parameter=True), which needs the run directories: these
    cubes outlived theirs. Sample i's geometry is scan.sample_pyro(i) (the base deck with that sample's parameters);
    phi and apar are the cube's fields, or the fields of its eigenfunctions (older cubes store only those).
    Hypercubes (one 'sample' dim) only.
    """
    data = scan.gk_output.data
    fields = xr.Dataset({name: data[name] if name in data else data["eigenfunctions"].sel(field=name, drop=True)
                         for name in ("phi", "apar")})
    rows = []
    for i in range(data.sizes["sample"]):
        field_line = FieldLine(scan.sample_pyro(i, gk_output=fields))
        rows.append(xr.Dataset({"tearing_parameter": field_line.compute_linear_tearing_parameter(),
                                "apar_even_fraction": field_line.compute_linear_parity(),
                                "phi_even_fraction": field_line.compute_linear_parity("phi")}).reset_coords(drop=True))
    for name, values in xr.concat(rows, "sample").items():
        data[name] = values.transpose("sample", ...)


def mode_type(table):
    """classify_modes' label under the outcome names: 'neither' -> 'none'; 'stable' where gamma <= 0 or NaN."""
    label = table["mode_type"].where(table["mode_type"] != "neither", "none")
    return label.where(table["growth_rate"] > 0, "stable")


def outcomes(scan):
    """The outcome table of one loaded scan: OUTCOMES present in it, plus mode_type and (per 'mode') dominant_mode.

    Plain numbers, each with a 'units' attribute. Fields, eigenfunctions and fluxes are dropped: they stay in the cube.
    """
    if "tearing_parameter" not in scan.gk_output.data:
        add_tearing_parameter(scan)
    mc.classify_modes(scan)
    Extent(scan.gk_output, fraction=EXTENT_FRACTION)
    data = scan.gk_output.data
    table = data[[name for name in OUTCOMES if name in data]].pint.dequantify()
    table["mode_type"] = data["mode_type"]
    table["mode_type"] = mode_type(table)
    if "kx" in table.dims:
        table = table.squeeze("kx", drop=True)
    if "mode" in table.dims:  # argmax of growth_rate, never mode 0 (CLAUDE.md); all-NaN runs get -1
        unstable = table["growth_rate"].fillna(-float("inf"))
        table["dominant_mode"] = unstable.argmax("mode").where(table["growth_rate"].notnull().any("mode"), -1)
    table.attrs = {"extent_fraction": EXTENT_FRACTION, "mode_type_labels": " / ".join(LABELS),
                   "T_BAL": mc.T_BAL, "T_TEAR": mc.T_TEAR, "CHI_KBM": list(mc.CHI_KBM),
                   "mode_frequency_sign": "pyrokinetics: > 0 ion direction, < 0 electron direction"}
    return table
