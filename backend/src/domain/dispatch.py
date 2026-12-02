"""Sampled dispatches: Horvitz–Thompson grade shares with deniable intervals.

A dispatch publishes the sampled garment IDs, their Horvitz–Thompson weights
(the reciprocal of each sampling inclusion probability) and one interval per
damage grade. Every interval covers the share estimated from the sample, and
the four intervals together are just wide enough that each garment ever
published keeps at least two plausible grades when all published lists,
weights and intervals are combined. The total width is the smallest value
that still holds that line.
"""
from fractions import Fraction
from itertools import product
from math import ceil, floor

from src.domain.algorithm import GRADES

SCALE = 1_000_000


def weight_of(probability):
    """Canonical Horvitz–Thompson weight: the reciprocal inclusion probability.

    The weight is rounded to six decimals once, at intake. That rounded value
    is the canonical weight used by every later computation, so published
    numbers always reproduce the internal ones exactly.
    """
    return Fraction(str(round(float(1 / Fraction(str(probability))), 6)))


def _shares(items):
    total = sum(item["weight"] for item in items)
    return {item["id"]: item["weight"] / total for item in items}


def proportions(items):
    """Grade shares estimated from weighted sample items."""
    shares = _shares(items)
    estimated = {grade: Fraction(0) for grade in GRADES}
    for item in items:
        estimated[item["grade"]] += shares[item["id"]]
    return estimated


def _alternatives(grade, appearances):
    """Other grades a garment could plausibly hold across earlier dispatches.

    Each appearance is (share, proportions, intervals) of the garment in one
    earlier dispatch. A candidate grade stays plausible when flipping the
    garment to it keeps every earlier dispatch's shifted shares inside that
    dispatch's published intervals.
    """
    options = []
    for candidate in GRADES:
        if candidate == grade:
            continue
        if all(
            intervals[grade][0] <= estimated[grade] - share
            and estimated[candidate] + share <= intervals[candidate][1]
            for share, estimated, intervals in appearances
        ):
            options.append(candidate)
    return frozenset(options)


def _minimal_margins(groups):
    """Smallest per-grade upper margins covering every allowed-set group.

    Each group maps a set of plausible alternative grades to the largest
    share among the garments holding that set. A margin vector is feasible
    when every group has at least one of its grades covered up to its share.
    Only margin values equal to zero or to a group's share can be optimal, so
    enumerating those candidates yields the exact minimum; ties resolve to
    the lexicographically smallest vector for determinism.
    """
    candidates = {grade: {Fraction(0)} for grade in GRADES}
    for options, need in groups.items():
        for grade in options:
            candidates[grade].add(need)
    best = None
    for combo in product(*(sorted(candidates[grade]) for grade in GRADES)):
        margins = dict(zip(GRADES, combo))
        if all(max(margins[grade] for grade in options) >= need for options, need in groups.items()):
            key = (sum(combo), combo)
            if best is None or key < best[0]:
                best = (key, margins)
    return best[1]


def minimal_intervals(items, history):
    """Per-grade intervals covering the estimated shares with minimal total width.

    `items` are the dispatch's garments with canonical grades and canonical
    weights. `history` holds every earlier published dispatch as
    (items, intervals); earlier dispatches still count. Each garment must
    keep a second plausible grade: its own grade's lower bound must absorb
    losing its share, and some alternative's upper bound must absorb gaining
    it, here and in every earlier dispatch that listed the garment.
    """
    shares = _shares(items)
    estimated = proportions(items)
    lower = {}
    for grade in GRADES:
        own = [shares[item["id"]] for item in items if item["grade"] == grade]
        lower[grade] = estimated[grade] - (max(own) if own else Fraction(0))
    prepared = [
        (_shares(past_items), proportions(past_items), past_intervals)
        for past_items, past_intervals in history
    ]
    groups = {}
    for item in items:
        appearances = [
            (past_shares[item["id"]], past_estimated, past_intervals)
            for past_shares, past_estimated, past_intervals in prepared
            if item["id"] in past_shares
        ]
        options = _alternatives(item["grade"], appearances)
        if not options:
            raise ValueError(f"Garment {item['id']} has no plausible grade left.")
        groups[options] = max(groups.get(options, Fraction(0)), shares[item["id"]])
    margins = _minimal_margins(groups)
    return {
        grade: (
            max(lower[grade], Fraction(0)),
            min(estimated[grade] + margins[grade], Fraction(1)),
        )
        for grade in GRADES
    }


def publish_low(bound):
    """Round an exact lower bound down for publication."""
    return floor(bound * SCALE) / SCALE


def publish_high(bound):
    """Round an exact upper bound up for publication."""
    return ceil(bound * SCALE) / SCALE
