"""Projection of an eigenfunction onto TGLF/GFTM's Hermite basis (Fusion_PhD-g25z)."""
import numpy as np


def hermite_functions(x, nbasis):
    """Orthonormal h_n(x) exp(-x^2/2), n = 0 .. nbasis-1, by the recurrence of tglf_LS.f90 get_wavefunction (GFTM's is the same)."""
    functions = np.zeros((max(nbasis, 2), len(x)))
    functions[0] = np.pi ** -0.25 * np.exp(-x ** 2 / 2)
    functions[1] = np.sqrt(2) * x * functions[0]
    for n in range(2, nbasis):
        functions[n] = np.sqrt(2 / n) * x * functions[n - 1] - np.sqrt((n - 1) / n) * functions[n - 2]
    return functions[:nbasis]


def projection_errors(field, basis_angle, widths, nbasis_values):
    """Relative L2 error of a complex field after projection, shape (nbasis_values, widths).

    The first N functions of x = basis_angle / WIDTH; norm in basis_angle with trapezoid weights on the given grid.
    Projected through a QR factorisation: the functions are orthonormal on the line but only to ~1e-2 on an uneven grid at small WIDTH.
    """
    spacing = np.diff(basis_angle)
    root_weights = np.sqrt((np.append(spacing, 0) + np.insert(spacing, 0, 0)) / 2)
    weighted_field = root_weights * field
    errors = np.empty((len(nbasis_values), len(widths)))
    for j, width in enumerate(widths):
        functions = hermite_functions(basis_angle / width, max(nbasis_values))
        orthonormal = np.linalg.qr((functions * root_weights).T)[0]   # its first N columns span the first N functions
        coefficients = orthonormal.T @ weighted_field
        for i, nbasis in enumerate(nbasis_values):
            residual = weighted_field - orthonormal[:, :nbasis] @ coefficients[:nbasis]
            errors[i, j] = np.linalg.norm(residual) / np.linalg.norm(weighted_field)
    return errors
