from sqlalchemy import JSON, Column, Integer, String, Table
from .base import metadata


# 质保批入库：复测领板的上游数据。新批照常入库，是否影响名单取决于开单时刻。
warranty_batches = Table(
    "warranty_batches", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("batch_code", String(48), unique=True, nullable=False),
    Column("title", String(120), nullable=False),
    Column("records", JSON(none_as_null=True), nullable=False),
    Column("created_by", String(48), nullable=False),
)
