"""Refusal-signal analysis contracts: ordering, cuts, frontier."""
from regrag.eval.refusal import auc, cuts, frontier


def test_auc_perfect_chance_and_inverted():
    assert auc([0.9, 0.8], [True, False]) == 1.0
    assert auc([0.5, 0.5], [True, False]) == 0.5
    assert auc([0.1, 0.9], [True, False]) == 0.0


def test_cut_refuses_strictly_below_tau():
    points = cuts([0.1, 0.9], [False, True], ["N", "A"])
    assert len(points) == 1
    assert points[0]["false_refusals"] == 0
    assert points[0]["false_answers"] == 0


def test_frontier_keeps_the_widest_undominated_cut():
    base = {"tau": 0.5, "refused_ids": [], "answered_ids": []}
    points = [
        {**base, "false_answers": 0, "false_refusals": 1, "gap": 0.05},
        {**base, "false_answers": 1, "false_refusals": 1, "gap": 0.09},
        {**base, "false_answers": 0, "false_refusals": 1, "gap": 0.07},
    ]
    kept = frontier(points)
    assert len(kept) == 1
    assert kept[0]["gap"] == 0.07