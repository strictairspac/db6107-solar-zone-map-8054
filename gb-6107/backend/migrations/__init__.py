"""轻量迁移运行器：按版本顺序执行尚未应用的迁移。

教学项目的迁移都是声明式增量建表（metadata.create_all 天然幂等），这里额外用
schema_migrations 记录已应用版本，便于说明每个版本新增了哪些表。
"""

from importlib import import_module

from sqlalchemy import text

VERSIONS = ("v001_workbench", "v002_claim")


def run_all(engine):
    with engine.begin() as connection:
        connection.execute(text(
            "CREATE TABLE IF NOT EXISTS schema_migrations (version VARCHAR(64) PRIMARY KEY)"
        ))
        applied = {row[0] for row in connection.execute(text("SELECT version FROM schema_migrations"))}
        for version in VERSIONS:
            if version in applied:
                continue
            import_module(f"migrations.{version}").upgrade(connection)
            connection.execute(text("INSERT INTO schema_migrations (version) VALUES (:version)"),
                               {"version": version})
