from fastapi import HTTPException
from sqlalchemy import insert, select
from sqlalchemy.exc import IntegrityError

from src.models.warranty import warranty_batches
from .audit import record


def list_entries(db):
    rows = db.execute(select(warranty_batches).order_by(warranty_batches.c.id)).mappings()
    return [dict(row) for row in rows]


def get(db, batch_id):
    row = db.execute(select(warranty_batches).where(warranty_batches.c.id == batch_id)).mappings().first()
    if row is None:
        raise HTTPException(404, "质保批不存在")
    return dict(row)


def create(db, data, actor):
    try:
        change = db.execute(insert(warranty_batches).values(
            batch_code=data.batch_code, title=data.title,
            records=data.records, created_by=actor,
        ))
    except IntegrityError as exc:
        raise HTTPException(409, f"质保批编号已存在：{data.batch_code}") from exc
    batch_id = change.inserted_primary_key[0]
    record(db, "warranty_in", actor, "warranty_batch", batch_id)
    return get(db, batch_id)
