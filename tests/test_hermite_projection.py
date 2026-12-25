import numpy as np
import pytest

from general_analysis.hermite_projection import hermite_functions, projection_errors


@pytest.mark.parametrize("stretch, tolerance", [(0, 1e-6), (0.2, 1e-4)])   # an uneven grid, as compute_basis_angle gives: trapezoid floor
def test_pure_hermite_function_has_zero_error_at_its_own_width_and_nbasis(stretch, tolerance):
    theta = np.linspace(-11 * np.pi, 11 * np.pi, 1761)
    basis_angle = theta + stretch * np.sin(theta)
    widths = 10 ** (np.arange(-14, 13) / 20)
    for n, width_index in ((0, 0), (3, 10), (7, 14), (15, 20)):
        field = (1 + 2j) * hermite_functions(basis_angle / widths[width_index], n + 1)[n]
        errors = projection_errors(field, basis_angle, widths, [n, n + 1] if n else [n + 1])
        assert errors[-1, width_index] < tolerance
        assert errors[-1].argmin() == width_index
        if n:
            assert abs(errors[0, width_index] - 1) < tolerance  # orthogonal to every lower function


def test_gaussian_matches_analytic_error():
    basis_angle = np.linspace(-11 * np.pi, 11 * np.pi, 1761)
    s = 2.0                                         # field width / WIDTH; |c_0|^2 = 2 s / (s^2 + 1)
    error = projection_errors(np.exp(-basis_angle ** 2 / (2 * s ** 2)), basis_angle, [1.0], [2])[0, 0]
    assert abs(error - np.sqrt(1 - 2 * s / (s ** 2 + 1))) < 1e-6
