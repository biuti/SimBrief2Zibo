"""weight_transform"""

import pytest

from PI_SimBrief2Zibo.scripts.simbrief import KG_TO_LB, LB_TO_KG, weight_transform


@pytest.mark.parametrize('weight, unit, expected', [
    ('60000', 'kgs', '132277 lbs'),
    ('132277', 'lbs', '60000 kgs'),
    ('42890', 'kgs', '94556 lbs'),
    (60000, 'kgs', '132277 lbs'),  # ints are fine too
    (' +120 ', 'kgs', '265 lbs'),  # what SimBrief sends is not always tidy
    ('', 'kgs', '0 lbs'),
    ('0', 'lbs', '0 kgs'),
    ('100', 'anything else', '45 kgs'),  # any unit but kgs is read as lbs
])
def test_weight_transform(weight, unit, expected):
    assert weight_transform(weight, unit) == expected


def test_constants_are_exact_and_consistent():
    assert LB_TO_KG == pytest.approx(0.45359237)
    assert KG_TO_LB * LB_TO_KG == pytest.approx(1)


def test_not_a_number_raises():
    with pytest.raises(ValueError):
        weight_transform('heavy', 'kgs')
