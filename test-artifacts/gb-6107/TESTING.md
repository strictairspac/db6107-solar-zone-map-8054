# 复测领板验收记录

对应需求：复测班按离指定瓦数从近到远领板，缺测不参与，同距按质保批编号和原行序排；新批照样入库，已开名单以开单时入库批次为准；每屏按指定件数取板，能凭页段范围判定进不了本屏的瓦数页先不读；翻页中断后恢复，未确认的一屏原样返回；两个窗口同时确认同一屏只往后推进一次；回执列出本屏板号、瓦数和实际读过的页。

## 环境与限制

- 后端 Python 3.11，依赖（FastAPI / SQLAlchemy / Pydantic / PyJWT）本机已装，可直接跑单测。
- 本沙箱无 Docker daemon（`/var/run/docker.sock` 不可用），未能启动 docker compose 的 PostgreSQL 16 全栈。
  因此数据库行为用 SQLite 内存/文件库做端到端验证；PostgreSQL 专有部分（`FOR UPDATE` 行锁、
  `ON CONFLICT DO NOTHING`、JSON 列、唯一约束）按 SQLAlchemy 2.0 方言与 PG16 语义人工核对，
  待有 Docker 环境时按 README 启动后复跑。

## 一、领域与服务层单元测试

命令：`cd backend && python3 -m unittest discover -s tests -v`

结果：15 个用例全部通过。

覆盖点：

| 用例 | 对应需求 |
|---|---|
| `test_null_readings_are_excluded` | 缺测不参与，构建期即剔除 |
| `test_pages_carry_zone_extremes` | 每页 Zone Map 最小/最大厘瓦正确，页容量 4 |
| `test_snapshot_is_decoupled_from_later_ingest` | 新批入库不改变已开名单快照 |
| `test_global_order_distance_then_batch_then_row` | 距离升序，同距按质保批编号、原行序 |
| `test_tie_break_across_batches_uses_batch_code` | 跨批同距以质保批编号定序 |
| `test_zone_map_prunes_pages_that_cannot_enter_screen` | 凭页段范围剪枝，跳过页不读且与读页不重叠 |
| `test_screens_continue_after_consumption_without_reordering` | 跨屏续领不重叠、全局次序不破坏 |
| `test_last_screen_returns_remainder` | 末屏返回余量，每块板恰好领一次 |
| `test_all_null_batch_rejected` | 全缺测数据拒绝开单 |
| `test_screen_payload_records_read_pages_and_watts` | 回执含板号、瓦数、读过的页 |
| `test_open_freezes_snapshot_and_excludes_nulls` | 服务层开单冻结 + 新批不影响旧名单 |
| `test_pending_screen_is_returned_unchanged_on_recovery` | 中断恢复未确认屏原样返回 |
| `test_dual_confirm_advances_once_and_is_idempotent` | 双窗口确认只推进一次，重复确认幂等 |
| `test_walk_entire_list_consumes_every_board_once` | 整单领完，每板一次，存在 Zone Map 剪枝 |
| `test_receipt_lists_serials_watts_and_read_pages` | 回执字段与距离次序 |

## 二、HTTP 端到端冒烟（TestClient + SQLite）

用 `fastapi.testclient.TestClient` 走完整链路：登录 → 质保批入库 → 开单 → 开屏 → 中断重开 →
两个窗口确认同一屏 → 逐屏领完 → 领完再开屏 → 非法输入 → 开单后再入库验证快照冻结。

实测输出（节选）：

```
screen1 boards: [('A2-0104', 0), ('A2-0108', 0)]
read_pages: [3, 4, 5, 6, 7] pruned: [1, 2]
dual confirm OK, confirmed_by: operator / operator
claimed: ['A2-0104', ... 共 26 块 ...] | 缺测 T-2 排除: True
领完后再开屏 -> 409 名单已领完，没有下一屏
非法批次 -> 422
新名单板数: 27 旧名单板数: 3
HTTP SMOKE OK
```

要点核对：

- 第 1、2 页（40.0–40.9 kW 远瓦段）仅凭 Zone Map 即被剪枝，未出现在 `read_pages`。
- 同一屏两次确认返回同一条 `id` 的已确认屏，屏记录不增加，下一屏号为 2（只推进一次）。
- 含 `null` 的板 `T-2` 未出现在领板结果。
- 开单后入库的新批只进入之后新开的名单（27 块），旧名单快照不变。

## 三、PostgreSQL 行为人工核对

- 行锁：`services/claims.py` 在开屏与确认事务内对 `claim_lists` 行 `SELECT ... FOR UPDATE`，
  串行化同一名单的开屏/确认；配合 `UPDATE ... WHERE status='pending'` 条件更新，
  第二个窗口影响 0 行，名单不重复推进。
- 幂等种子：`seed_demo.insert_new` 在 PG 走 `ON CONFLICT DO NOTHING`（另补 SQLite 分支便于本地测试）。
- 迁移：`migrations/v002_claim.py` 经 `metadata.create_all` 增量建 `warranty_batches`、
  `claim_lists`、`claim_screens`；`schema_migrations` 记录版本，v001 行为保持不变。
- 唯一约束：`claim_screens.unique_list_screen`（list_id:screen_no）防止同名单重复屏号。

## 四、前端

- 新增 `frontend/src/pages/claims.js`，路由 `#claims`，导航模块「复测领板」。
- 改动文件均通过 `node --check` 语法校验。
- 页面提供：质保批入库表单、开单表单（目标厘瓦、每屏件数）、名单工作区（开屏/确认按钮、
  待确认屏状态、回执表格、读页/首读页/跳过页芯片、已领与快照板数）。
- operator 可写；reviewer、viewer 只读。

## 五、待有 Docker 环境的复跑步骤

```sh
cp -n .env.example .env
docker compose config --quiet
docker compose up -d --build --wait
# 浏览器开 http://localhost:18256，operator 登录
# 复测领板：观察首屏跳过页芯片 → 确认 → 双窗口重复确认 → 领完全部屏
cd backend && python -m unittest discover -s tests -v   # 容器外本地回归
```
