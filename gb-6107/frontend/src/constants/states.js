export const States = Object.freeze({
  queued: "等待执行", done: "已完成", failed: "执行失败",
});

export const ClaimStates = Object.freeze({
  open: "领板中", finished: "已领完",
  pending: "待确认", confirmed: "已确认",
});

export const Actions = Object.freeze({
  create_case: "登记资料", enqueue: "提交执行", done: "执行完成", failed: "执行失败", review: "复核签署",
  warranty_in: "质保批入库", open_claim: "开出领板名单", open_screen: "开屏取板", confirm_screen: "确认领板",
});
