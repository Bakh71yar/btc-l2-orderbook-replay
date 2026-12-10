import numpy as np
import pandas as pd
from research.hac_review import hac_cov, infer, coverage_diagnostic


def test_cov_matches_explicit_bartlett_matrix_and_does_not_cross_days():
    x = np.array([[1., 2.], [3., 1.], [-1., 4.], [2., -2.]])
    days = np.array(['a', 'a', 'b', 'b']); ids = np.array([0, 1, 2, 3])
    weights = np.eye(4)
    weights[0, 1] = weights[1, 0] = .5
    weights[2, 3] = weights[3, 2] = .5
    np.testing.assert_allclose(hac_cov(x, days, ids, 1), x.T @ weights @ x * 4/3)
    np.testing.assert_allclose(hac_cov(x[:2], days[:2], np.array([0, 10]), 1), x[:2].T @ x[:2]*2)


def test_weighted_mse_and_paired_ratio():
    b = pd.DataFrame({'group': ['a']*10, 'block_id': np.arange(10), 'count': np.arange(1, 11),
                      'model_loss_sum': np.arange(1,11)*2., 'baseline_loss_sum': np.arange(1,11)*4.,
                      'loss_improvement_sum': np.arange(1,11)*2.})
    r = infer(b, 2)
    assert r['model_mse'] == 2 and r['control_mse'] == 4
    assert r['relative_mse_reduction'] == .5 and r['p_equal_mse'] == 0


def test_serial_dependence_diagnostic_improves_over_iid():
    r = coverage_diagnostic(runs=1000)
    assert r['hac_95_coverage'] > .85
    assert r['hac_95_coverage'] > r['iid_95_coverage'] + .2
