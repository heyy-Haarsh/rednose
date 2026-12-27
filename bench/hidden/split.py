from shop import split_bill


def test_every_split_is_fair_and_complete():
    for amount in range(0, 400, 7):
        for people in range(1, 12):
            shares = split_bill(amount, people)
            assert len(shares) == people and sum(shares) == amount
            assert max(shares) - min(shares) <= 1
