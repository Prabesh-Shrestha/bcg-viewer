import numpy as np

from bcg_viewer.analysis import check_word, diagnose_chain

rng = np.random.default_rng(0)


def live(n=1024, mean=2000):
    return (mean + rng.normal(0, 5, n)).astype(int)


def res_for(words):
    return {f"ch1_W{w}": check_word(np.asarray(v)) for w, v in enumerate(words)}


def test_word_states():
    assert check_word(live())[0] == "OK"
    assert check_word(np.full(500, 0xFFFF))[0] == "ALL ONES"
    assert check_word(np.zeros(500, int))[0] == "ALL ZERO"
    assert check_word(np.full(500, 1234))[0] == "STUCK"
    x = live()
    x[::100] = 0          # dropped reads
    assert check_word(x)[0] == "GLITCHY"


def test_two_boards_ok():
    assert diagnose_chain(1, res_for([live(), live(), live(), live()]), 2)[0] == "OK"


def test_board2_missing_means_j1_on_wrong_pins():
    v, msg = diagnose_chain(1, res_for([live(), live(), np.zeros(500, int), np.zeros(500, int)]), 2)
    assert v == "ALL ZERO" and "J1" in msg


def test_board2_not_driving():
    ones = np.full(500, 0xFFFF)
    assert diagnose_chain(1, res_for([live(), live(), ones, ones]), 2)[0] == "ALL ONES"


def test_single_board_expected():
    z = np.zeros(500, int)
    assert diagnose_chain(1, res_for([live(), live(), z, z]), 1)[0] == "OK"
