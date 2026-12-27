from shop import shipping, total


def test_boundary_and_both_sides():
    assert [shipping(a) for a in (0, 49_999, 50_000, 50_001)] == [4_900, 4_900, 0, 0]
    assert total([("bell", 25_000, 2)]) == 50_000
