from sqlalchemy import inspect
from sqlalchemy.engine import Connection

# 导入模型以注册全部表：v001 的表与 v002 新增的质保批/领板名单/屏。
from src.models import audit, cases, claims, reviews, runs, users, warranty  # noqa: F401
from src.models.base import metadata


def upgrade(connection: Connection):
    # Version 2：复测领板工作流（质保批、领板名单、屏），纯增量建表。
    # create_all 按现有 metadata 建出缺失的表，已存在的表保持不动。
    metadata.create_all(connection)
    # 防御性校验：新增表必须在升级后可见。
    present = set(inspect(connection).get_table_names())
    missing = {"warranty_batches", "claim_lists", "claim_screens"} - present
    if missing:
        raise RuntimeError(f"复测领板表创建失败：{sorted(missing)}")
