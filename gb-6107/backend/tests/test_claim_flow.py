"""服务层端到端冒烟测试：快照冻结、开屏/恢复、幂等确认、并发推进、整单领完。

使用独立的临时 SQLite 引擎，不依赖 src.config.resources 的全局 engine；
FOR UPDATE 由 SQLite 方言忽略，行锁语义在 PostgreSQL（docker 栈）中生效。
"""

import unittest

from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

from migrations import run_all
from src.constants.claim_state import ClaimListState, ClaimScreenState
from src.domain.claim_fixtures import WARRANTY_FIXTURES
from src.models.claims import claim_lists, claim_screens
from src.schemas.claims import ClaimListInput, WarrantyInput
from src.services import claims, warranty


class ClaimFlowTests(unittest.TestCase):
    def setUp(self):
        # StaticPool 让多个连接共享同一个内存库。
        self.engine = create_engine(
            "sqlite+pysqlite:///:memory:",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        run_all(self.engine)

    def tearDown(self):
        self.engine.dispose()

    def _ingest(self):
        ids = []
        for fixture in WARRANTY_FIXTURES:
            with self.engine.begin() as db:
                entry = warranty.create(db, WarrantyInput(**fixture), "operator")
                ids.append(entry["id"])
        return ids

    def _open_list(self, target=42000, size=5):
        with self.engine.begin() as db:
            return claims.open_list(db, ClaimListInput(
                title="复测领板 420W", target_cw=target, screen_size=size), "operator")

    def test_open_freezes_snapshot_and_excludes_nulls(self):
        self._ingest()
        entry = self._open_list()
        nulls = sum(1 for b in WARRANTY_FIXTURES for r in b["records"] if r["power_cw"] is None)
        total = sum(len(b["records"]) for b in WARRANTY_FIXTURES)
        self.assertEqual(len(entry["snapshot"]["boards"]), total - nulls)

        # 开单后新批照常入库，但已开名单的快照不变。
        with self.engine.begin() as db:
            warranty.create(db, WarrantyInput(
                batch_code="WB-Z9-9999", title="后续批次",
                records=[{"serial": "Z9-0901", "power_cw": 42000}]), "operator")
        with self.engine.begin() as db:
            again = claims.get_list(db, entry["id"])
        self.assertEqual(len(again["snapshot"]["boards"]), total - nulls)

    def test_pending_screen_is_returned_unchanged_on_recovery(self):
        self._ingest()
        entry = self._open_list()
        with self.engine.begin() as db:
            first = claims.current_screen(db, entry["id"], "window-a")
        with self.engine.begin() as db:
            recovered = claims.current_screen(db, entry["id"], "window-b")
        self.assertEqual(first["id"], recovered["id"])
        self.assertEqual(first["payload"], recovered["payload"])
        self.assertEqual(recovered["status"], ClaimScreenState.PENDING)

    def test_dual_confirm_advances_once_and_is_idempotent(self):
        self._ingest()
        entry = self._open_list()
        with self.engine.begin() as db:
            screen = claims.current_screen(db, entry["id"], "window-a")
        # 两个窗口几乎同时确认同一屏（串行模拟并发：同一事务语义由行锁保证）。
        with self.engine.begin() as db:
            confirmed_a = claims.confirm_screen(db, entry["id"], "window-a", screen["screen_no"])
        with self.engine.begin() as db:
            confirmed_b = claims.confirm_screen(db, entry["id"], "window-b", screen["screen_no"])
        self.assertEqual(confirmed_a["id"], confirmed_b["id"])
        self.assertEqual(confirmed_b["status"], ClaimScreenState.CONFIRMED)
        self.assertEqual(confirmed_a["confirmed_by"], "window-a")
        with self.engine.begin() as db:
            screen_rows = claims.screens(db, entry["id"])
        # 没有因重复确认多出屏记录。
        self.assertEqual(len(screen_rows), 1)
        # 下一屏是新的屏号，说明名单只推进了一次。
        with self.engine.begin() as db:
            next_screen = claims.current_screen(db, entry["id"], "window-a")
        self.assertEqual(next_screen["screen_no"], 2)

    def test_walk_entire_list_consumes_every_board_once(self):
        self._ingest()
        entry = self._open_list(size=5)
        list_id = entry["id"]
        seen = []
        read_page_sets = []
        while True:
            with self.engine.begin() as db:
                screen = claims.current_screen(db, list_id, "operator")
            payload = screen["payload"]
            self.assertTrue(payload["read_pages"], "每屏至少实际读过一个页")
            self.assertLessEqual(len(payload["boards"]), entry["screen_size"])
            read_page_sets.append(set(payload["pruned_pages"]))
            seen.extend(board["serial"] for board in payload["boards"])
            with self.engine.begin() as db:
                claims.confirm_screen(db, list_id, "operator", screen["screen_no"])
            with self.engine.begin() as db:
                refreshed = claims.get_list(db, list_id)
            if refreshed["status"] == ClaimListState.FINISHED:
                break
        # 每块板恰好领一次。
        self.assertEqual(len(seen), len(set(seen)))
        self.assertEqual(len(seen), len(entry["snapshot"]["boards"]))
        # 至少有一屏出现过 Zone Map 剪枝。
        self.assertTrue(any(pages for pages in read_page_sets))
        with self.engine.begin() as db:
            with self.assertRaises(Exception):
                claims.current_screen(db, list_id, "operator")

    def test_receipt_lists_serials_watts_and_read_pages(self):
        self._ingest()
        entry = self._open_list(size=5)
        with self.engine.begin() as db:
            screen = claims.current_screen(db, entry["id"], "operator")
        payload = screen["payload"]
        for board in payload["boards"]:
            self.assertIn("serial", board)
            self.assertIn("power_cw", board)
        self.assertIn("read_pages", payload)
        self.assertIn("pruned_pages", payload)
        # 全局距离次序。
        distances = [board["distance_cw"] for board in payload["boards"]]
        self.assertEqual(distances, sorted(distances))


if __name__ == "__main__":
    unittest.main()
