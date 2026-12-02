"""End-to-end checks for the sampled dispatch workflow."""
import threading
from fractions import Fraction

import pytest

from src.cache import client as redis_client
from src.database import pool
from src.domain.dispatch import _alternatives, _shares, proportions
from src.schemas.dispatches import DispatchInput
from src.services import dispatches as dispatch_service


@pytest.fixture(autouse=True)
def clean_tables(_schema):
    with pool.connection() as conn:
        conn.execute(
            "TRUNCATE dispatches, garment_grades, garment_withdrawals, users, audit_events RESTART IDENTITY CASCADE"
        )
    redis_client.flushdb()
    yield


def submit(client, headers, sample, key=None):
    request_headers = dict(headers)
    if key is not None:
        request_headers["Idempotency-Key"] = key
    return client.post("/api/dispatches", json={"sample": sample}, headers=request_headers)


def first_sample():
    return [
        {"id": "a", "grade": "ready", "inclusion_probability": 1},
        {"id": "b", "grade": "ready", "inclusion_probability": 1},
        {"id": "c", "grade": "spot", "inclusion_probability": 1},
        {"id": "d", "grade": "spot", "inclusion_probability": 1},
    ]


def reports_from_rows(rows):
    reports = []
    for row in rows:
        items = [
            {"id": it["id"], "grade": it["grade"], "weight": Fraction(str(it["weight"]))}
            for it in row["items"]
        ]
        intervals = {
            grade: (Fraction(str(low)), Fraction(str(high)))
            for grade, (low, high) in row["intervals"].items()
        }
        reports.append((items, intervals))
    return reports


def plausible_grade_count(reports, garment_id):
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


def test_first_dispatch_publishes_minimal_intervals(client, auth):
    response = submit(client, auth(), first_sample())
    assert response.status_code == 201
    body = response.json()
    assert body["state"] == "published"
    assert body["items"] == [
        {"id": "a", "weight": 1.0}, {"id": "b", "weight": 1.0},
        {"id": "c", "weight": 1.0}, {"id": "d", "weight": 1.0},
    ]
    assert "grade" not in body["items"][0]
    assert body["intervals"] == {
        "ready": [0.25, 0.5], "spot": [0.25, 0.5],
        "stitch": [0.0, 0.0], "rebuild": [0.0, 0.25],
    }


def test_weights_are_reciprocal_probabilities(client, auth):
    response = submit(client, auth(), [
        {"id": "a", "grade": "ready", "inclusion_probability": 0.5},
        {"id": "b", "grade": "spot", "inclusion_probability": 0.25},
    ])
    assert response.status_code == 201
    weights = {item["id"]: item["weight"] for item in response.json()["items"]}
    assert weights == {"a": 2.0, "b": 4.0}
    assert response.json()["intervals"] == {
        "ready": [0.0, 0.333334], "spot": [0.0, 0.666667],
        "stitch": [0.0, 0.0], "rebuild": [0.0, 0.666667],
    }


def test_earlier_dispatch_counts_in_later_intervals(client, auth):
    headers = auth()
    submit(client, headers, first_sample())
    response = submit(client, headers, [
        {"id": "a", "grade": "ready", "inclusion_probability": 1},
        {"id": "e", "grade": "stitch", "inclusion_probability": 1},
    ])
    assert response.json()["intervals"] == {
        "ready": [0.0, 0.5], "spot": [0.0, 0.0],
        "stitch": [0.0, 0.5], "rebuild": [0.0, 0.5],
    }


def test_same_garment_keeps_grade_of_same_inspection(client, auth):
    headers = auth()
    submit(client, headers, first_sample())
    # "a" is sampled again naming a different grade; the first inspection still governs.
    response = submit(client, headers, [
        {"id": "a", "grade": "stitch", "inclusion_probability": 1},
        {"id": "e", "grade": "stitch", "inclusion_probability": 1},
    ])
    assert response.json()["intervals"] == {
        "ready": [0.0, 0.5], "spot": [0.0, 0.0],
        "stitch": [0.0, 0.5], "rebuild": [0.0, 0.5],
    }


def test_retry_returns_original_dispatch(client, auth):
    headers = auth()
    sample = [{"id": "a", "grade": "ready", "inclusion_probability": 0.5}]
    first = submit(client, headers, sample, key="k-1")
    second = submit(client, headers, sample, key="k-1")
    assert first.status_code == second.status_code == 201
    assert first.json() == second.json()
    assert len(client.get("/api/dispatches", headers=headers).json()) == 1


def test_same_key_with_different_sample_conflicts(client, auth):
    headers = auth()
    submit(client, headers, [{"id": "a", "grade": "ready", "inclusion_probability": 1}], key="k-2")
    conflict = submit(client, headers, [{"id": "b", "grade": "ready", "inclusion_probability": 1}], key="k-2")
    assert conflict.status_code == 409


def test_withdrawn_garments_leave_new_dispatches_but_stay_in_old_ones(client, auth):
    headers = auth()
    first = submit(client, headers, [
        {"id": "a", "grade": "ready", "inclusion_probability": 1},
        {"id": "b", "grade": "spot", "inclusion_probability": 1},
    ])
    withdrawn = client.post("/api/dispatches/withdrawals", json={"ids": ["a"]}, headers=headers)
    assert withdrawn.status_code == 201
    assert withdrawn.json() == {"withdrawn": ["a"], "skipped": []}
    again = client.post("/api/dispatches/withdrawals", json={"ids": ["a"]}, headers=headers)
    assert again.json() == {"withdrawn": [], "skipped": ["a"]}
    second = submit(client, headers, [
        {"id": "a", "grade": "ready", "inclusion_probability": 1},
        {"id": "b", "grade": "spot", "inclusion_probability": 1},
    ])
    assert [item["id"] for item in second.json()["items"]] == ["b"]
    reread = client.get(f"/api/dispatches/{first.json()['id']}", headers=headers)
    assert [item["id"] for item in reread.json()["items"]] == ["a", "b"]


def test_empty_sample_stops_dispatch_and_replays(client, auth):
    headers = auth()
    client.post("/api/dispatches/withdrawals", json={"ids": ["a"]}, headers=headers)
    sample = [{"id": "a", "grade": "ready", "inclusion_probability": 1}]
    stopped = submit(client, headers, sample, key="k-3")
    assert stopped.status_code == 201
    assert stopped.json()["state"] == "stopped"
    assert stopped.json()["items"] is None
    assert stopped.json()["intervals"] is None
    replay = submit(client, headers, sample, key="k-3")
    assert replay.json() == stopped.json()
    assert len(client.get("/api/dispatches", headers=headers).json()) == 1


def test_blank_sample_stops_dispatch(client, auth):
    response = submit(client, auth(), [])
    assert response.status_code == 201
    assert response.json()["state"] == "stopped"


def test_invalid_sample_rejected(client, auth):
    headers = auth()
    assert submit(client, headers, [{"id": "a", "grade": "worn", "inclusion_probability": 1}]).status_code == 422
    assert submit(client, headers, [{"id": "a", "grade": "ready", "inclusion_probability": 0}]).status_code == 422
    assert submit(client, headers, [{"id": "a", "grade": "ready", "inclusion_probability": 1.5}]).status_code == 422
    duplicate = submit(client, headers, [
        {"id": "a", "grade": "ready", "inclusion_probability": 1},
        {"id": "a", "grade": "spot", "inclusion_probability": 1},
    ])
    assert duplicate.status_code == 422


def test_dispatch_roles(client, auth):
    assert client.post("/api/dispatches", json={"sample": []}).status_code == 401
    reader = auth("reader")
    assert submit(client, reader, []).status_code == 403
    assert client.get("/api/dispatches", headers=reader).status_code == 200


def test_concurrent_dispatches_confirm_in_order(make_user):
    actor = make_user()
    barrier = threading.Barrier(3)
    outcomes = []

    def send(sample, key):
        barrier.wait()
        data = DispatchInput.model_validate({"sample": sample})
        outcomes.append(dispatch_service.submit(data, actor, key))

    samples = [
        [{"id": "a", "grade": "ready", "inclusion_probability": 1},
         {"id": "b", "grade": "spot", "inclusion_probability": 1}],
        [{"id": "c", "grade": "stitch", "inclusion_probability": 1},
         {"id": "d", "grade": "rebuild", "inclusion_probability": 1}],
    ]
    threads = [
        threading.Thread(target=send, args=(sample, f"kc-{index}"))
        for index, sample in enumerate(samples)
    ]
    for thread in threads:
        thread.start()
    barrier.wait()
    for thread in threads:
        thread.join()

    assert {outcome["state"] for outcome in outcomes} == {"published"}
    assert sorted(outcome["seq"] for outcome in outcomes) == [1, 2]
    with pool.connection() as conn:
        rows = conn.execute(
            "SELECT items, intervals FROM dispatches WHERE state='published' ORDER BY seq"
        ).fetchall()
    reports = reports_from_rows(rows)
    garments = {it["id"] for items, _intervals in reports for it in items}
    assert garments == {"a", "b", "c", "d"}
    for garment in garments:
        assert plausible_grade_count(reports, garment) >= 2, garment
