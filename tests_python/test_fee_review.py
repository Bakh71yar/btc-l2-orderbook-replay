import pytest
from research.fee_review import fee_threshold


def test_exact_two_leg_fee_break_even():
    assert fee_threshold(2, 2) == pytest.approx(4/(1-.0002))
    assert fee_threshold(0, 0) == 0
    assert fee_threshold(-.35, -.35) == pytest.approx(-.7/(1+.000035))
    assert fee_threshold(2, 5.5) == pytest.approx(7.5/(1-.00055))


def test_fee_threshold_rejects_nonfinite_or_singular_exit_fee():
    with pytest.raises(ValueError):
        fee_threshold(0, 10000)
    with pytest.raises(ValueError):
        fee_threshold(float('nan'), 0)
