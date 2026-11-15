import pandas as pd

from app.ml.labelling.agreement import compare, label_noise


def s(d): return pd.Series(d)


def test_kappa_perfect_and_partial():
    a = s({"P1": "1", "P2": "0", "P3": "1", "P4": "0"})
    assert compare(a, a)["kappa"] == 1.0
    b = s({"P1": "1", "P2": "0", "P3": "0", "P4": "?"})
    r = compare(a, b)
    assert r["n_both"] == 3 and round(r["raw_agreement"], 3) == 0.667   # '?' is excluded


def test_label_noise_against_ean_labels():
    key = pd.DataFrame({"pair_id": ["P1", "P2", "P3"], "ean_label": [1.0, 0.0, None]})
    consensus = s({"P1": "1", "P2": "1", "P3": "0"})
    n = label_noise(consensus, key)
    assert n["n_ean_labelled"] == 2 and n["noise_rate"] == 0.5          # P3 has no EAN label, so it is not counted
    assert n["ean_says_different"]["human_disagrees"] == 1
