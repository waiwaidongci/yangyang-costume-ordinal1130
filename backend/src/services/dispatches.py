"""Business flow for sampled dispatch reports sent outside the troupe."""
import hashlib
import json
from fractions import Fraction

from src.database import pool
from src.domain import dispatch
from src.enums import DispatchState
from src.errors import Problem
from src.models import audit, dispatches, garments

# Withdrawals and concurrent dispatches confirm one at a time under this lock,
# so every dispatch is computed against all previously confirmed reports.
CONFIRM_LOCK = 40517


def _fingerprint(sample):
    rows = [item.model_dump() for item in sample]
    payload = json.dumps(rows, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(payload.encode()).hexdigest()


def _view(row):
    return {
        "id": row["id"],
        "seq": row["seq"],
        "state": row["state"],
        "items": (
            [{"id": item["id"], "weight": item["weight"]} for item in row["items"]]
            if row["items"] is not None else None
        ),
        "intervals": row["intervals"],
        "created_at": row["created_at"],
    }


def _history(conn):
    return [
        (
            [
                {"id": past["id"], "grade": past["grade"], "weight": Fraction(str(past["weight"]))}
                for past in row["items"]
            ],
            {
                grade: (Fraction(str(bounds[0])), Fraction(str(bounds[1])))
                for grade, bounds in row["intervals"].items()
            },
        )
        for row in dispatches.published(conn)
    ]


def submit(data, actor_id, key):
    fingerprint = _fingerprint(data.sample)
    with pool.connection() as conn:
        conn.execute("SELECT pg_advisory_xact_lock(%s)", (CONFIRM_LOCK,))
        if key is not None:
            existing = dispatches.by_key(conn, actor_id, key)
            if existing is not None:
                if existing["sample_hash"] != fingerprint:
                    raise Problem(409, "request_key_conflict", "Use a different idempotency key for this dispatch.")
                return _view(existing)
        ids = [item.id for item in data.sample]
        if len(set(ids)) != len(ids):
            raise Problem(422, "invalid_sample", "Garment IDs must be unique within a sample.")
        withdrawn = garments.withdrawn_ids(conn, ids)
        kept = [item for item in data.sample if item.id not in withdrawn]
        if not kept:
            record = dispatches.insert(conn, actor_id, key, fingerprint, DispatchState.STOPPED, None, None)
            audit.record(conn, actor_id, "dispatch.stopped", record["id"], {"sample": len(ids)})
            return _view(record)
        canonical = garments.register(conn, [(item.id, item.grade) for item in kept])
        items = [
            {"id": item.id, "grade": canonical[item.id], "weight": dispatch.weight_of(item.inclusion_probability)}
            for item in kept
        ]
        intervals = dispatch.minimal_intervals(items, _history(conn))
        stored_items = [
            {"id": item["id"], "grade": item["grade"], "weight": float(item["weight"])}
            for item in items
        ]
        stored_intervals = {
            grade: [dispatch.publish_low(low), dispatch.publish_high(high)]
            for grade, (low, high) in intervals.items()
        }
        record = dispatches.insert(
            conn, actor_id, key, fingerprint, DispatchState.PUBLISHED, stored_items, stored_intervals,
        )
        width = sum(high - low for low, high in stored_intervals.values())
        audit.record(
            conn, actor_id, "dispatch.published", record["id"],
            {"garments": len(items), "total_width": round(width, 6)},
        )
        return _view(record)


def withdraw(data, actor_id):
    ids = list(dict.fromkeys(data.ids))
    with pool.connection() as conn:
        conn.execute("SELECT pg_advisory_xact_lock(%s)", (CONFIRM_LOCK,))
        added = garments.withdraw(conn, ids, actor_id)
        if added:
            audit.record(conn, actor_id, "garments.withdrawn", "garments", {"ids": added})
    skipped = [garment_id for garment_id in ids if garment_id not in set(added)]
    return {"withdrawn": added, "skipped": skipped}


def detail(dispatch_id):
    with pool.connection() as conn:
        row = dispatches.retrieve(conn, dispatch_id)
    if row is None:
        raise Problem(404, "dispatch_missing", "Dispatch was not found.")
    return _view(row)


def list_dispatches(limit, offset):
    with pool.connection() as conn:
        return [_view(row) for row in dispatches.latest(conn, limit, offset)]
