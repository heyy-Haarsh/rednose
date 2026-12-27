from delivery import delivery_days


def test_every_boundary():
    assert [delivery_days(k) for k in (0, 9, 10, 11, 49, 50, 51, 500)] == [1, 1, 1, 3, 3, 3, 7, 7]
