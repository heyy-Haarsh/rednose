from checkout import amount_due
from coupons import is_valid


def test_any_capitals_everywhere():
    order = [("train", 100_000, 1)]
    for code in ("ELF25", "elf25", "Elf25", "eLF25"):
        assert is_valid(code) and amount_due(order, code) == 75_000
    assert amount_due(order, "sleigh10") == 90_000


def test_other_codes_still_do_nothing():
    order = [("train", 100_000, 1)]
    assert not is_valid("nope") and amount_due(order, "nope") == 100_000
    assert amount_due(order) == 100_000
