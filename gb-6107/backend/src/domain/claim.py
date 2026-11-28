"""复测班按瓦数距离领板的领域逻辑。

业务规则
--------
1. 复测班按板件瓦数离指定目标瓦数从近到远领板；缺测（``power_cw is None``）
   不参与；距离相同时，先按质保批编号、再按批内原始行序排列。
2. 每个名单在开单时冻结当时已入库批次的快照，名单之后新入库的批次不影响
   已经开出的名单。
3. 板件按物理入库顺序切成定长列页，每页保留最小/最大厘瓦和有效位置位图
   （Zone Map）。每屏按指定件数取板，能仅凭页段范围判定进不了本屏的瓦数
   页先不读，并在回执中记录实际读过哪些页。
4. 翻页中断后恢复时，未确认的一屏原样返回；确认之后才生成下一屏。
5. 同一屏被两个窗口同时确认时，名单只往后推进一次（见 services 层）。
"""

from dataclasses import dataclass

from .columnar import build_pages

# 质保批瓦数列页的固定容量（与闪测页段教学口径一致，演示资料每页 4 条）。
PAGE_CAPACITY = 4
# 每屏可领板件数上限，防止一次性物化过多。
MAX_SCREEN_SIZE = 256


@dataclass(frozen=True)
class ClaimBoard:
    """快照中的一块可领板件。"""

    serial: str
    batch_code: str
    power_cw: int
    batch_order: int          # 批次编号排序名次（同距时的第一次序）
    row_order: int            # 批内原始行序（同距时的第二次序）
    page_index: int           # 所在瓦数页（从 1 开始）


@dataclass(frozen=True)
class SnapshotPage:
    """名单快照里的一个瓦数页，携带 Zone Map 与页内板件。"""

    page_index: int
    minimum: int
    maximum: int
    boards: tuple[ClaimBoard, ...]
    consumed_serials: frozenset[str]

    @property
    def remaining(self):
        return [board for board in self.boards if board.serial not in self.consumed_serials]


def _page_min_distance(page, target_cw):
    """仅凭 Zone Map 极值计算该页内可能出现的最小距离。

    目标落在 [minimum, maximum] 区间内时，页内必有板可命中目标，最小距离为 0；
    否则最小距离由较近的端点决定。缺测板不参与，构建页段时已保证每页至少有
    一个有效读数（见 :func:`build_snapshot`）。
    """

    if page.minimum <= target_cw <= page.maximum:
        return 0
    return min(abs(page.minimum - target_cw), abs(page.maximum - target_cw))


@dataclass
class Snapshot:
    """开单时冻结的名单快照。"""

    target_cw: int
    pages: tuple[SnapshotPage, ...]
    boards: tuple[ClaimBoard, ...]

    def live_pages(self, consumed_serials):
        """仍含有未领板件的页。"""

        return [
            SnapshotPage(page.page_index, page.minimum, page.maximum, page.boards, consumed_serials)
            for page in self.pages
            if any(board.serial not in consumed_serials for board in page.boards)
        ]


def build_snapshot(batches, target_cw):
    """把开单时刻的质保批冻结成带 Zone Map 的列页快照。

    ``batches`` 为 ``[{"batch_code", "records": [{"serial", "power_cw"}]}]``。
    缺测板在构建阶段即被剔除，不进入任何页段。
    """

    ordered_codes = sorted({batch["batch_code"] for batch in batches})
    batch_rank = {code: index for index, code in enumerate(ordered_codes)}
    boards = []
    for batch in batches:
        for row_order, record in enumerate(batch["records"]):
            power = record["power_cw"]
            if power is None:
                continue
            boards.append(ClaimBoard(
                serial=record["serial"],
                batch_code=batch["batch_code"],
                power_cw=power,
                batch_order=batch_rank[batch["batch_code"]],
                row_order=row_order,
                page_index=0,
            ))
    if not boards:
        raise ValueError("当前批次没有可领的有效读数板件（缺测不参与领板）")

    columnar_records = [(board.serial, board.power_cw) for board in boards]
    raw_pages = build_pages(columnar_records, PAGE_CAPACITY)
    snapshot_pages = []
    offset = 0
    for page_index, raw in enumerate(raw_pages, 1):
        page_boards = tuple(
            ClaimBoard(
                serial=board.serial, batch_code=board.batch_code, power_cw=board.power_cw,
                batch_order=board.batch_order, row_order=board.row_order, page_index=page_index,
            )
            for board in boards[offset:offset + len(raw.serials)]
        )
        offset += len(raw.serials)
        numeric = [board.power_cw for board in page_boards]
        snapshot_pages.append(SnapshotPage(
            page_index=page_index, minimum=min(numeric), maximum=max(numeric),
            boards=page_boards, consumed_serials=frozenset(),
        ))
    return Snapshot(target_cw=target_cw, pages=tuple(snapshot_pages), boards=tuple(boards))


def board_distance(board, target_cw):
    return abs(board.power_cw - target_cw)


def materialize_screen(snapshot, consumed_serials, screen_size):
    """按 Zone Map 裁剪物化下一屏，返回屏体与实际读过的页。

    裁剪过程
    --------
    1. 未读过的页只用 Zone Map 极值算页内最小距离 ``d_min``；已读过、但仍有
       剩余板件的页按页内最近的剩余板件算距离。
    2. 按距离由小到大处理页：距离最小的页必须读入；当已选满 ``screen_size``
       块且下一页的最小距离大于本屏边界距离时，该页及之后的页都进不了本屏，
       直接跳过不读。距离与边界相同的页仍需读入，以保证同距排序确定。
    3. 选中的板件按全局口径（距离、质保批编号、原行序）排序后取前 N 块。

    返回 ``(screen_boards, read_page_indexes, pruned_page_indexes,
    first_read_page_indexes)``。``read_pages`` 是本屏实际查阅的全部页，
    ``first_read_pages`` 是其中首次发生页 I/O 的页，``pruned_pages`` 是仅凭
    Zone Map 判定跳过、完全没有读入的页。
    """

    live = snapshot.live_pages(consumed_serials)
    target = snapshot.target_cw

    def page_distance(page):
        remaining = page.remaining
        if not remaining:
            return None
        # 已读过的页没有额外 I/O，直接按剩余板件的最近距离参与排序。
        if page.consumed_serials:
            return min(board_distance(board, target) for board in remaining)
        return _page_min_distance(page, target)

    ranked = sorted(live, key=lambda page: (page_distance(page), page.page_index))
    chosen = []
    read_pages = []
    first_read_pages = []
    pruned_pages = []
    boundary = None  # 已选满 N 块时，第 N 块的距离即本屏边界。

    for page in ranked:
        distance = page_distance(page)
        if boundary is not None and distance > boundary:
            # 本页及其后各页的最小距离都大于边界，凭页段范围即可判定进不了本屏。
            pruned_pages.append(page.page_index)
            continue
        read_pages.append(page.page_index)
        if not page.consumed_serials:
            first_read_pages.append(page.page_index)
        chosen.extend(page.remaining)
        chosen.sort(key=lambda board: (
            board_distance(board, target), board.batch_order, board.row_order
        ))
        if len(chosen) >= screen_size:
            chosen = chosen[:screen_size]
            boundary = board_distance(chosen[-1], target)

    screen_boards = chosen[:screen_size]
    return (screen_boards, sorted(set(read_pages)), sorted(set(pruned_pages)),
            sorted(set(first_read_pages)))


def screen_payload(snapshot, consumed_serials, screen_size, screen_no):
    """构建可持久化的一屏 JSON（含回执需要的板号、瓦数和读过的页）。"""

    boards, read_pages, pruned_pages, first_read_pages = materialize_screen(
        snapshot, consumed_serials, screen_size
    )
    target = snapshot.target_cw
    return {
        "screen_no": screen_no,
        "screen_size": screen_size,
        "target_cw": target,
        "read_pages": read_pages,
        "first_read_pages": first_read_pages,
        "pruned_pages": pruned_pages,
        "boards": [
            {
                "serial": board.serial,
                "batch_code": board.batch_code,
                "power_cw": board.power_cw,
                "distance_cw": board_distance(board, target),
                "row_order": board.row_order,
                "page_index": board.page_index,
            }
            for board in boards
        ],
    }
