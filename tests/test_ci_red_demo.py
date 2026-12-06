"""B3 demo: a deliberately failing test to prove CI goes red. Reverted in the next commit."""


def test_ci_must_go_red() -> None:
    assert 1 + 1 == 3
