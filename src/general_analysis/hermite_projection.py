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

    The first N functions of x = basis_angle / WIDTH; integrals over basis_angle by the trapezoid rule on the given grid.
    """
    spacing = np.diff(basis_angle)
    weights = (np.append(spacing, 0) + np.insert(spacing, 0, 0)) / 2
    field_norm = np.sum(weights * abs(field) ** 2)
    errors = np.empty((len(nbasis_values), len(widths)))
    for j, width in enumerate(widths):
        functions = hermite_functions(basis_angle / width, max(nbasis_values)) / np.sqrt(width)
        coefficients = functions @ (weights * field)
        for i, nbasis in enumerate(nbasis_values):
            residual = field - coefficients[:nbasis] @ functions[:nbasis]
            errors[i, j] = np.sqrt(np.sum(weights * abs(residual) ** 2) / field_norm)
    return errors
