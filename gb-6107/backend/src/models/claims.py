from sqlalchemy import JSON, BigInteger, Column, ForeignKey, Integer, String, Table
from .base import metadata


# 复测领板名单：开单时冻结当时全部质保批的快照，新批入库不改变已开名单。
claim_lists = Table(
    "claim_lists", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("code", String(48), unique=True, nullable=False),
    Column("title", String(120), nullable=False),
    Column("target_cw", Integer, nullable=False),
    Column("screen_size", Integer, nullable=False),
    Column("snapshot", JSON(none_as_null=True), nullable=False),
    Column("consumed_serials", JSON(none_as_null=True), nullable=False),
    # open：仍有未领板件；finished：最后一屏已确认，名单结束。
    Column("status", String(16), nullable=False, index=True),
    Column("created_by", String(48), nullable=False),
    Column("created_at", BigInteger, nullable=False),
)


# 名单下的每一屏。pending 屏在中断恢复时原样返回；确认后置 confirmed 并推进名单。
claim_screens = Table(
    "claim_screens", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("list_id", ForeignKey("claim_lists.id"), nullable=False, index=True),
    Column("screen_no", Integer, nullable=False),
    Column("status", String(16), nullable=False, index=True),
    Column("payload", JSON(none_as_null=True), nullable=False),
    Column("opened_by", String(48), nullable=False),
    Column("confirmed_by", String(48), nullable=True),
    Column("created_at", BigInteger, nullable=False),
    Column("confirmed_at", BigInteger, nullable=True),
    Column("unique_list_screen", String(96), unique=True, nullable=False),
)
