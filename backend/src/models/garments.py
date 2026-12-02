def register(conn, pairs):
    """Record inspection grades; a garment seen before keeps the grade of the same inspection."""
    for garment_id, grade in pairs:
        conn.execute(
            "INSERT INTO garment_grades(garment_id, grade) VALUES (%s,%s) ON CONFLICT(garment_id) DO NOTHING",
            (garment_id, grade),
        )
    rows = conn.execute(
        "SELECT garment_id, grade FROM garment_grades WHERE garment_id = ANY(%s)",
        ([garment_id for garment_id, _grade in pairs],),
    ).fetchall()
    return {row["garment_id"]: row["grade"] for row in rows}


def withdrawn_ids(conn, ids):
    if not ids:
        return set()
    rows = conn.execute(
        "SELECT garment_id FROM garment_withdrawals WHERE garment_id = ANY(%s)", (list(ids),),
    ).fetchall()
    return {row["garment_id"] for row in rows}


def withdraw(conn, ids, actor):
    added = []
    for garment_id in ids:
        row = conn.execute(
            "INSERT INTO garment_withdrawals(garment_id, created_by) VALUES (%s,%s) "
            "ON CONFLICT(garment_id) DO NOTHING RETURNING garment_id",
            (garment_id, actor),
        ).fetchone()
        if row is not None:
            added.append(row["garment_id"])
    return added
