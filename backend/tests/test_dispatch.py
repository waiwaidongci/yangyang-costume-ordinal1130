"""Domain checks for sampled dispatch intervals."""
from fractions import Fraction

from src.domain.dispatch import (
    GRADES, _alternatives, _shares, minimal_intervals, proportions, publish_high, publish_low,
    weight_of,
)


def item(garment, grade, weight):
    return {"id": garment, "grade": grade, "weight": Fraction(weight)}


def first_sample():
    return [
        item("a", "ready", 1), item("b", "ready", 1),
        item("c", "spot", 1), item("d", "spot", 1),
    ]


def plausible_grade_count(reports, garment_id):
    """How many grades a garment could hold given every published dispatch."""
    appearances = []
    own = None
    for items, intervals in reports:
        shares = _shares(items)
        if garment_id in shares:
            own = next(it["grade"] for it in items if it["id"] == garment_id)
            appearances.append((shares[garment_id], proportions(items), intervals))
    if own is None:
        return 0
    return 1 + len(_alternatives(own, appearances))


def test_weight_is_reciprocal_of_inclusion_probability():
    assert weight_of(0.5) == 2
    assert weight_of(0.25) == 4
    assert weight_of(1) == 1
    assert weight_of(0.2) == 5


def test_weight_is_canonicalized_to_six_decimals():
    assert weight_of(0.3) == Fraction(3333333, 1_000_000)


def test_proportions_follow_weights():
    items = [item("a", "ready", 2), item("b", "ready", 2), item("c", "spot", 1)]
    estimated = proportions(items)
    assert estimated["ready"] == Fraction(4, 5)
    assert estimated["spot"] == Fraction(1, 5)
    assert estimated["stitch"] == 0
    assert estimated["rebuild"] == 0


def test_first_dispatch_intervals_minimize_total_width():
    intervals = minimal_intervals(first_sample(), [])
    assert intervals == {
        "ready": (Fraction(1, 4), Fraction(1, 2)),
        "spot": (Fraction(1, 4), Fraction(1, 2)),
        "stitch": (Fraction(0), Fraction(0)),
        "rebuild": (Fraction(0), Fraction(1, 4)),
    }
    assert sum(high - low for low, high in intervals.values()) == Fraction(3, 4)


def test_weighted_sample_shares_one_margin():
    sample = [item("a", "ready", 3), item("b", "ready", 1), item("c", "spot", 1)]
    intervals = minimal_intervals(sample, [])
    assert intervals == {
        "ready": (Fraction(1, 5), Fraction(4, 5)),
        "spot": (Fraction(0), Fraction(1, 5)),
        "stitch": (Fraction(0), Fraction(0)),
        "rebuild": (Fraction(0), Fraction(3, 5)),
    }


def test_single_garment_dispatch():
    intervals = minimal_intervals([item("a", "ready", 1)], [])
    assert intervals["ready"] == (Fraction(0), Fraction(1))
    assert intervals["rebuild"] == (Fraction(0), Fraction(1))
    assert intervals["spot"] == (Fraction(0), Fraction(0))
    assert intervals["stitch"] == (Fraction(0), Fraction(0))


def test_earlier_dispatch_constrains_later_intervals():
    history = [(first_sample(), minimal_intervals(first_sample(), []))]
    sample = [item("a", "ready", 1), item("e", "stitch", 1)]
    intervals = minimal_intervals(sample, history)
    assert intervals == {
        "ready": (Fraction(0), Fraction(1, 2)),
        "spot": (Fraction(0), Fraction(0)),
        "stitch": (Fraction(0), Fraction(1, 2)),
        "rebuild": (Fraction(0), Fraction(1, 2)),
    }


def test_every_published_garment_keeps_two_plausible_grades():
    reports = []
    samples = [
        [item("a", "ready", 2), item("b", "spot", 1), item("c", "stitch", 3)],
        [item("a", "ready", 2), item("d", "rebuild", 1), item("e", "ready", 1)],
        [item("b", "spot", 1), item("e", "ready", 1), item("f", "stitch", 2), item("g", "rebuild", 1)],
        [item("a", "ready", 1), item("g", "rebuild", 2), item("h", "spot", 1)],
    ]
    for sample in samples:
        reports.append((sample, minimal_intervals(sample, reports)))
    garments = {it["id"] for items, _intervals in reports for it in items}
    assert garments == {"a", "b", "c", "d", "e", "f", "g", "h"}
    for garment in garments:
        assert plausible_grade_count(reports, garment) >= 2, garment


def test_intervals_cover_estimated_shares():
    sample = [item("a", "ready", 2), item("b", "spot", 3), item("c", "spot", 1), item("d", "rebuild", 1)]
    intervals = minimal_intervals(sample, [])
    estimated = proportions(sample)
    for grade in GRADES:
        low, high = intervals[grade]
        assert low <= estimated[grade] <= high


def test_shrinking_any_bound_breaks_the_cover():
    sample = first_sample()
    intervals = minimal_intervals(sample, [])
    estimated = proportions(sample)
    eps = Fraction(1, 1_000)
    for grade in GRADES:
        low, high = intervals[grade]
        for narrowed in (
            {**intervals, grade: (low + eps, high)},
            {**intervals, grade: (low, high - eps)},
        ):
            narrowed_low, narrowed_high = narrowed[grade]
            if narrowed_low > narrowed_high:
                continue
            covers = all(narrowed[g][0] <= estimated[g] <= narrowed[g][1] for g in GRADES)
            counts = [plausible_grade_count([(sample, narrowed)], g) for g in ("a", "b", "c", "d")]
            assert not covers or min(counts) < 2


def test_publication_rounds_outward():
    assert publish_low(Fraction(1, 3)) == 0.333333
    assert publish_high(Fraction(1, 3)) == 0.333334
    assert publish_low(Fraction(1, 4)) == 0.25
    assert publish_high(Fraction(1, 4)) == 0.25
    assert publish_low(Fraction(0)) == 0
    assert publish_high(Fraction(1)) == 1
