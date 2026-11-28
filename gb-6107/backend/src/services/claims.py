from time import time
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import insert, select, update

from src.constants.claim_state import ClaimListState, ClaimScreenState
from src.domain import claim as domain
from src.models.claims import claim_lists, claim_screens
from src.models.warranty import warranty_batches
from .audit import record


def _hydrate_snapshot(stored):
    """把持久化的 JSON 快照还原成领域 Snapshot 对象。"""

    pages = tuple(
        domain.SnapshotPage(
            page_index=page["page_index"], minimum=page["minimum"], maximum=page["maximum"],
            boards=tuple(domain.ClaimBoard(**board) for board in page["boards"]),
            consumed_serials=frozenset(),
        )
        for page in stored["pages"]
    )
    boards = tuple(domain.ClaimBoard(**board) for board in stored["boards"])
    return domain.Snapshot(target_cw=stored["target_cw"], pages=pages, boards=boards)


def _serialize_snapshot(snapshot):
    return {
        "target_cw": snapshot.target_cw,
        "pages": [
            {
                "page_index": page.page_index, "minimum": page.minimum, "maximum": page.maximum,
                "boards": [board.__dict__ for board in page.boards],
            }
            for page in snapshot.pages
        ],
        "boards": [board.__dict__ for board in snapshot.boards],
    }


def _screen_dict(row):
    return dict(row) if row is not None else None


def _pending_screen(db, list_id):
    return db.execute(
        select(claim_screens)
        .where(claim_screens.c.list_id == list_id, claim_screens.c.status == ClaimScreenState.PENDING)
        .order_by(claim_screens.c.screen_no.desc()).limit(1)
    ).mappings().first()


def get_list(db, list_id):
    row = db.execute(select(claim_lists).where(claim_lists.c.id == list_id)).mappings().first()
    if row is None:
        raise HTTPException(404, "领板名单不存在")
    entry = dict(row)
    entry["current_screen"] = _screen_dict(_pending_screen(db, list_id))
    return entry


def list_entries(db):
    rows = db.execute(select(claim_lists).order_by(claim_lists.c.id.desc()).limit(100)).mappings()
    entries = []
    for row in rows:
        entry = dict(row)
        entry["current_screen"] = _screen_dict(_pending_screen(db, entry["id"]))
        entries.append(entry)
    return entries


def open_list(db, data, actor):
    """开单：冻结当前已入库批次快照，已开名单不受后续新批影响。"""

    batches = [dict(row) for row in db.execute(select(warranty_batches).order_by(warranty_batches.c.id)).mappings()]
    if not batches:
        raise HTTPException(422, "还没有质保批入库，无法开出领板名单")
    try:
        snapshot = domain.build_snapshot(batches, data.target_cw)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc

    change = db.execute(insert(claim_lists).values(
        code=f"CLM-{uuid4().hex[:12].upper()}",
        title=data.title, target_cw=data.target_cw, screen_size=data.screen_size,
        snapshot=_serialize_snapshot(snapshot), consumed_serials=[],
        status=ClaimListState.OPEN, created_by=actor, created_at=int(time()),
    ))
    list_id = change.inserted_primary_key[0]
    record(db, "open_claim", actor, "claim_list", list_id)
    return get_list(db, list_id)


def _open_next_screen(db, entry, actor):
    """在已持有名单行锁的事务里物化下一屏。"""

    list_id = entry["id"]
    consumed = frozenset(entry["consumed_serials"])
    snapshot = _hydrate_snapshot(entry["snapshot"])
    last_no = db.scalar(
        select(claim_screens.c.screen_no).where(claim_screens.c.list_id == list_id)
        .order_by(claim_screens.c.screen_no.desc()).limit(1)
    )
    screen_no = (last_no or 0) + 1
    payload = domain.screen_payload(snapshot, consumed, entry["screen_size"], screen_no)
    db.execute(insert(claim_screens).values(
        list_id=list_id, screen_no=screen_no, status=ClaimScreenState.PENDING, payload=payload,
        opened_by=actor, created_at=int(time()), unique_list_screen=f"{list_id}:{screen_no}",
    ))


def current_screen(db, list_id, actor):
    """取当前屏：有待确认屏则原样返回（中断恢复），否则物化下一屏。

    调用方需在事务内调用；这里对名单行加 ``FOR UPDATE`` 行锁，串行化开屏与确认。
    """

    entry = db.execute(
        select(claim_lists).where(claim_lists.c.id == list_id).with_for_update()
    ).mappings().first()
    if entry is None:
        raise HTTPException(404, "领板名单不存在")
    pending = _pending_screen(db, list_id)
    if pending is not None:
        # 翻页中断恢复：未确认的一屏原样返回，不重新物化、不重复读页。
        return _screen_dict(pending)
    if entry["status"] == ClaimListState.FINISHED:
        raise HTTPException(409, "名单已领完，没有下一屏")
    _open_next_screen(db, dict(entry), actor)
    record(db, "open_screen", actor, "claim_list", list_id)
    return _screen_dict(_pending_screen(db, list_id))


def confirm_screen(db, list_id, actor, expected_screen_no=None):
    """确认当前屏。

    并发控制：确认在一个事务内对名单行加锁，并用条件更新把 pending 屏置为
    confirmed。两个窗口同时提交时，第二个窗口的条件更新影响 0 行，名单不会
    重复推进，而是返回已经确认的同一屏——同一屏只往后推进一次。
    """

    entry = db.execute(
        select(claim_lists).where(claim_lists.c.id == list_id).with_for_update()
    ).mappings().first()
    if entry is None:
        raise HTTPException(404, "领板名单不存在")
    pending = _pending_screen(db, list_id)
    if pending is None:
        latest = db.execute(
            select(claim_screens).where(claim_screens.c.list_id == list_id)
            .order_by(claim_screens.c.screen_no.desc()).limit(1)
        ).mappings().first()
        if latest is None:
            raise HTTPException(409, "没有待确认的屏，请先开屏")
        # 幂等：另一个窗口已确认同一屏时，原样返回已确认屏，名单不再推进。
        # 仅当调用方显式带了对不上的屏号（过期窗口）才报冲突。
        if (latest["status"] == ClaimScreenState.CONFIRMED
                and (expected_screen_no is None or expected_screen_no == latest["screen_no"])):
            return _screen_dict(latest)
        raise HTTPException(409, "该屏已被其他窗口确认，名单已推进到下一屏")

    if expected_screen_no is not None and pending["screen_no"] != expected_screen_no:
        raise HTTPException(422, "屏编号与当前待确认屏不一致，请刷新后重试")

    now = int(time())
    changed = db.execute(
        update(claim_screens)
        .where(claim_screens.c.id == pending["id"],
               claim_screens.c.status == ClaimScreenState.PENDING)
        .values(status=ClaimScreenState.CONFIRMED, confirmed_by=actor, confirmed_at=now)
    )
    if changed.rowcount == 0:
        # 极端竞态：行锁等待期间状态已被改，返回已确认屏，保证只推进一次。
        return _screen_dict(db.execute(
            select(claim_screens).where(claim_screens.c.id == pending["id"])
        ).mappings().first())

    consumed = set(entry["consumed_serials"])
    consumed.update(board["serial"] for board in pending["payload"]["boards"])
    snapshot = _hydrate_snapshot(entry["snapshot"])
    remaining = [board for board in snapshot.boards if board.serial not in consumed]
    new_status = ClaimListState.FINISHED if not remaining else ClaimListState.OPEN
    db.execute(
        update(claim_lists).where(claim_lists.c.id == list_id)
        .values(consumed_serials=sorted(consumed), status=new_status)
    )
    record(db, "confirm_screen", actor, "claim_screen", pending["id"])
    return _screen_dict(db.execute(
        select(claim_screens).where(claim_screens.c.id == pending["id"])
    ).mappings().first())


def screens(db, list_id):
    get_list(db, list_id)
    rows = db.execute(
        select(claim_screens).where(claim_screens.c.list_id == list_id)
        .order_by(claim_screens.c.screen_no)
    ).mappings()
    return [dict(row) for row in rows]
