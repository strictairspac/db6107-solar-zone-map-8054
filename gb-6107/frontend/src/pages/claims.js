import { api } from "../api/workbench.js";
import { errorText, field } from "../components/common/fields.js";
import { empty, pageHeading, section } from "../components/common/panel.js";
import { table } from "../components/common/table.js";
import { ClaimStates } from "../constants/states.js";
import { submit } from "../hooks/submit.js";
import { el } from "../utils/dom.js";

function watts(cw) {
  return `${(cw / 100).toFixed(2)} W`;
}

function pageChips(label, pageIndexes, tone) {
  if (!pageIndexes.length) return el("p", {class: "page-chips muted"}, `${label}：无`);
  return el("p", {class: "page-chips"},
    el("span", {class: `chip chip-${tone}`}, label),
    pageIndexes.map(no => el("span", {class: `chip chip-${tone}`}, `第 ${no} 页`)));
}

function receipt(screen) {
  const payload = screen.payload;
  const rows = payload.boards.map(board => [
    board.serial, board.batch_code, watts(board.power_cw), watts(board.distance_cw),
    `第 ${board.page_index} 页`, board.row_order,
  ]);
  return el("div", {class: "stack"},
    el("div", {class: "receipt-head"},
      el("strong", {}, `第 ${payload.screen_no} 屏回执`),
      el("span", {class: `status state-${screen.status}`}, ClaimStates[screen.status] || screen.status),
      el("span", {}, `目标 ${watts(payload.target_cw)} · 本屏 ${payload.boards.length} 块`)),
    table(["板号", "质保批", "瓦数", "距目标", "所在页", "批内原行序"], rows, "本屏领板回执"),
    pageChips("实际读过的页", payload.read_pages, "read"),
    pageChips("其中首次读页", payload.first_read_pages, "first"),
    pageChips("Zone Map 跳过页", payload.pruned_pages, "prune"));
}

function ingestForm(refresh) {
  const form = el("form", {class: "queue-form"},
    field("质保批编号", el("input", {name: "batch_code", required: true, maxlength: 48, placeholder: "WB-D3-1125"})),
    field("批次名称", el("input", {name: "title", required: true, minlength: 2, maxlength: 120})),
    field("板件记录 JSON", el("textarea", {name: "records", rows: 6, spellcheck: "false", required: true},
      JSON.stringify([{serial: "D3-0201", power_cw: 42000}, {serial: "D3-0202", power_cw: null}], null, 2)),
      "每项含 serial 与 power_cw（整数厘瓦，null 表示缺测）。"),
    el("button", {type: "submit"}, "入库质保批"), errorText());
  submit(form, async values => {
    let records;
    try {
      records = JSON.parse(values.get("records"));
    } catch {
      throw new Error("记录 JSON 无法解析，请检查括号、引号和逗号");
    }
    await api.ingestBatch({
      batch_code: values.get("batch_code"), title: values.get("title"), records,
    });
    refresh();
  });
  return form;
}

function openListForm(refresh) {
  const form = el("form", {class: "queue-form"},
    field("名单名称", el("input", {name: "title", required: true, minlength: 2, maxlength: 120,
      placeholder: "420W 复测领板"})),
    field("目标瓦数（厘瓦）", el("input", {name: "target_cw", type: "number", min: 0, max: 500000,
      required: true, value: 42000})),
    field("每屏件数（1–256）", el("input", {name: "screen_size", type: "number", min: 1, max: 256,
      required: true, value: 5})),
    el("button", {type: "submit"}, "开出领板名单"), errorText());
  submit(form, async values => {
    const entry = await api.openClaim({
      title: values.get("title"),
      target_cw: Number(values.get("target_cw")),
      screen_size: Number(values.get("screen_size")),
    });
    // 仅靠 hashchange 触发全局刷新，避免与旧页面实例重复渲染。
    location.hash = `claims/${entry.id}`;
  });
  return form;
}

function workspace(entry, refresh, isOperator) {
  const issue = errorText();
  const current = entry.current_screen;
  const buttons = el("div", {class: "actions"});
  if (isOperator) {
    if (entry.status === "finished" && !current) {
      buttons.append(el("p", {class: "empty"}, "名单已全部领完。"));
    } else if (current) {
      const confirmBtn = el("button", {type: "button", class: "primary"}, "确认本屏并推进");
      confirmBtn.addEventListener("click", async () => {
        confirmBtn.disabled = true;
        issue.textContent = "";
        try {
          await api.confirmScreen(entry.id, current.screen_no);
          refresh();
        } catch (error) {
          issue.textContent = error.message;
          confirmBtn.disabled = false;
        }
      });
      buttons.append(confirmBtn, el("p", {class: "hint"}, "未确认前刷新或重开，本屏原样返回。"));
    } else {
      const openBtn = el("button", {type: "button", class: "primary"}, "开屏取板");
      openBtn.addEventListener("click", async () => {
        openBtn.disabled = true;
        issue.textContent = "";
        try {
          await api.openScreen(entry.id);
          refresh();
        } catch (error) {
          issue.textContent = error.message;
          openBtn.disabled = false;
        }
      });
      buttons.append(openBtn);
    }
  }
  return el("div", {class: "stack"},
    el("dl", {class: "metrics compact"},
      el("div", {}, el("dt", {}, "名单编号"), el("dd", {}, entry.code)),
      el("div", {}, el("dt", {}, "目标瓦数"), el("dd", {}, watts(entry.target_cw))),
      el("div", {}, el("dt", {}, "每屏件数"), el("dd", {}, String(entry.screen_size))),
      el("div", {}, el("dt", {}, "状态"),
        el("dd", {}, el("span", {class: `status state-${entry.status}`},
          ClaimStates[entry.status] || entry.status))),
      el("div", {}, el("dt", {}, "已领 / 快照板数"),
        el("dd", {}, `${entry.consumed_serials.length} / ${entry.snapshot.boards.length}`))),
    current ? receipt(current) : empty(entry.status === "finished" ?
      "名单已领完，没有待确认屏。" : "点击「开屏取板」物化下一屏。"),
    buttons, issue);
}

export async function claimsPage(config, user, route) {
  const refresh = () => claimsPage(config, user, route).then(page => root.replaceChildren(page));
  const root = el("div", {class: "page"});
  const [batches, entries] = await Promise.all([api.warrantyBatches(), api.claimLists()]);
  const selected = entries.find(item => item.id === route.id) ?? entries.at(-1);
  const isOperator = user.role === "operator";

  root.append(
    pageHeading(config.modules[4], "按离指定瓦数从近到远领板，缺测不参与；同距按质保批编号与原行序。"),
    el("div", {class: "split"},
      section("质保批入库",
        batches.length ? table(["编号", "名称", "记录数", "登记人"],
          batches.map(b => [b.batch_code, b.title, b.records.length, b.created_by]), "质保批目录") :
          empty("还没有质保批。"),
        isOperator ? ingestForm(refresh) : empty("当前账号可查看已入库批次。")),
      section("领板名单",
        entries.length ? table(["编号", "名称", "目标瓦数", "状态", "操作"],
          entries.map(item => [item.code, item.title, watts(item.target_cw),
            el("span", {class: `status state-${item.status}`}, ClaimStates[item.status] || item.status),
            el("a", {href: `#claims/${item.id}`,
              "aria-current": item.id === selected?.id ? "true" : null}, "打开")]), "名单目录") :
          empty("开出第一张领板名单。"),
        isOperator ? openListForm(refresh) : empty("当前账号可查看名单与回执。"))),
    selected ? section(`名单工作区 · ${selected.title}`, workspace(selected, refresh, isOperator)) : null,
  );
  return root;
}
