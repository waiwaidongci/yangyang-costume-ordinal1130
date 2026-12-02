from uuid import uuid4

from psycopg.types.json import Jsonb


SUMMARY = "id, seq, state, sample_hash, items, intervals, created_at"


def by_key(conn, actor, key):
    return conn.execute(
        f"SELECT {SUMMARY} FROM dispatches WHERE created_by=%s AND request_key=%s", (actor, key),
    ).fetchone()


def insert(conn, actor, key, sample_hash, state, items, intervals):
    return conn.execute(
        f"""INSERT INTO dispatches(id, created_by, request_key, sample_hash, state, items, intervals)
        VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING {SUMMARY}""",
        (
            uuid4(), actor, key, sample_hash, state,
            Jsonb(items) if items is not None else None,
            Jsonb(intervals) if intervals is not None else None,
        ),
    ).fetchone()


def published(conn):
    return conn.execute(
        f"SELECT {SUMMARY} FROM dispatches WHERE state='published' ORDER BY seq"
    ).fetchall()


def retrieve(conn, dispatch_id):
    return conn.execute(f"SELECT {SUMMARY} FROM dispatches WHERE id=%s", (dispatch_id,)).fetchone()


def latest(conn, limit, offset):
    return conn.execute(
        f"SELECT {SUMMARY} FROM dispatches ORDER BY seq DESC LIMIT %s OFFSET %s", (limit, offset),
    ).fetchall()
