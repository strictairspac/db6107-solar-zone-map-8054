"""复测领板领域逻辑的单元测试（标准库 unittest，无需额外依赖）。

运行：cd backend && python -m unittest discover -s tests -v
"""

import unittest

from src.domain import claim
from src.domain.claim_fixtures import WARRANTY_FIXTURES


def snapshot(target_cw=42000):
    return claim.build_snapshot(WARRANTY_FIXTURES, target_cw)


class SnapshotTests(unittest.TestCase):
    def test_null_readings_are_excluded(self):
        snap = snapshot()
        self.assertTrue(all(board.power_cw is not None for board in snap.boards))
        # 20 + 12 条记录，其中 9 条缺测（D3 6 条、A2 3 条）。
        total = sum(len(batch["records"]) for batch in WARRANTY_FIXTURES)
        nulls = sum(1 for batch in WARRANTY_FIXTURES for row in batch["records"] if row["power_cw"] is None)
        self.assertEqual(nulls, 9)
        self.assertEqual(len(snap.boards), total - nulls)

    def test_pages_carry_zone_extremes(self):
        snap = snapshot()
        for page in snap.pages:
            powers = [board.power_cw for board in page.boards]
            self.assertEqual(page.minimum, min(powers))
            self.assertEqual(page.maximum, max(powers))
            self.assertLessEqual(len(page.boards), claim.PAGE_CAPACITY)

    def test_snapshot_is_decoupled_from_later_ingest(self):
        snap = snapshot()
        total = len(snap.boards)
        # 开单之后再“入库”新批，不改变已构建的快照对象。
        extended = WARRANTY_FIXTURES + [{
            "batch_code": "WB-Z9-9999", "title": "后续批次",
            "records": [{"serial": "Z9-0901", "power_cw": 42000}],
        }]
        snap2 = claim.build_snapshot(extended, 42000)
        self.assertEqual(len(snap.boards), total)
        self.assertEqual(len(snap2.boards), total + 1)


class MaterializeTests(unittest.TestCase):
    def test_global_order_distance_then_batch_then_row(self):
        snap = snapshot(42000)
        boards, read_pages, pruned, first_read = claim.materialize_screen(snap, frozenset(), 25)
        distances = [abs(board.power_cw - 42000) for board in boards]
        self.assertEqual(distances, sorted(distances))
        # 同距 0：42000W 有 A2-0104、A2-0108、D3?（D3 无 42000），同批按原行序。
        zero = [board.serial for board in boards if board.power_cw == 42000]
        self.assertEqual(zero, ["A2-0104", "A2-0108"])

    def test_tie_break_across_batches_uses_batch_code(self):
        batches = [{
            "batch_code": "WB-B", "title": "B",
            "records": [{"serial": "B-1", "power_cw": 42100}],
        }, {
            "batch_code": "WB-A", "title": "A",
            "records": [{"serial": "A-1", "power_cw": 41900}],
        }]
        snap = claim.build_snapshot(batches, 42000)
        boards, *_ = claim.materialize_screen(snap, frozenset(), 2)
        # 距离同为 100，质保批编号 WB-A 在前。
        self.assertEqual([board.serial for board in boards], ["A-1", "B-1"])

    def test_zone_map_prunes_pages_that_cannot_enter_screen(self):
        snap = snapshot(42000)
        boards, read_pages, pruned, first_read = claim.materialize_screen(snap, frozenset(), 5)
        self.assertEqual(len(boards), 5)
        self.assertEqual(read_pages, first_read)  # 第一屏所有读页都是首次读
        self.assertTrue(first_read)
        # 被跳过的页没有被读，且读页与跳过页互不重叠。
        self.assertTrue(set(read_pages).isdisjoint(pruned))
        all_pages = {page.page_index for page in snap.pages}
        self.assertTrue(set(read_pages) | set(pruned) <= all_pages)
        # 每个被剪枝页的 Zone Map 最小距离都大于本屏边界距离。
        boundary = max(abs(board.power_cw - 42000) for board in boards)
        for page in snap.pages:
            if page.page_index in pruned:
                self.assertGreater(claim._page_min_distance(page, 42000), boundary)

    def test_screens_continue_after_consumption_without_reordering(self):
        snap = snapshot(42000)
        first, *_ = claim.materialize_screen(snap, frozenset(), 5)
        consumed = frozenset(board.serial for board in first)
        second, *_ = claim.materialize_screen(snap, consumed, 5)
        # 两屏不重叠，且拼接后仍是严格的全局距离次序。
        self.assertFalse(consumed & {board.serial for board in second})
        combined = [abs(board.power_cw - 42000) for board in first + second]
        self.assertEqual(combined, sorted(combined))

    def test_last_screen_returns_remainder(self):
        snap = snapshot(42000)
        seen = set()
        screens = []
        while True:
            boards, *_ = claim.materialize_screen(snap, frozenset(seen), 5)
            if not boards:
                break
            screens.append(boards)
            seen.update(board.serial for board in boards)
            if len(boards) < 5:
                break
        self.assertEqual(len(seen), len(snap.boards))
        # 每块板恰好出现一次。
        serials = [board.serial for screen in screens for board in screen]
        self.assertEqual(len(serials), len(set(serials)))

    def test_all_null_batch_rejected(self):
        with self.assertRaises(ValueError):
            claim.build_snapshot([{
                "batch_code": "WB-X", "title": "X",
                "records": [{"serial": "X-1", "power_cw": None}],
            }], 42000)

    def test_screen_payload_records_read_pages_and_watts(self):
        snap = snapshot(42000)
        payload = claim.screen_payload(snap, frozenset(), 5, 1)
        self.assertEqual(payload["screen_no"], 1)
        self.assertEqual(len(payload["boards"]), 5)
        self.assertIn("read_pages", payload)
        for item in payload["boards"]:
            self.assertEqual(set(item), {"serial", "batch_code", "power_cw",
                                         "distance_cw", "row_order", "page_index"})


if __name__ == "__main__":
    unittest.main()
