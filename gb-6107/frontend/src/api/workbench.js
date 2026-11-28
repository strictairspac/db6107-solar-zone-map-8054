import { request } from "./http.js";

export const api = {
  config: () => request("/workbench"),
  login: data => request("/auth/login", {method: "POST", data}),
  cases: () => request("/cases"),
  createCase: data => request("/cases", {method: "POST", data}),
  runs: () => request("/runs"),
  run: (id, signal) => request(`/runs/${id}`, {signal}),
  enqueue: (id, data) => request(`/cases/${id}/runs`, {method: "POST", data}),
  review: id => request(`/runs/${id}/review`),
  submitReview: (id, data) => request(`/runs/${id}/review`, {method: "POST", data}),
  export: id => request(`/runs/${id}/export`, {raw: true}),
  audit: () => request("/audit", {signal: AbortSignal.timeout(5000)}),
  warrantyBatches: () => request("/warranty-batches"),
  ingestBatch: data => request("/warranty-batches", {method: "POST", data}),
  claimLists: () => request("/claim-lists"),
  claimList: id => request(`/claim-lists/${id}`),
  openClaim: data => request("/claim-lists", {method: "POST", data}),
  openScreen: id => request(`/claim-lists/${id}/screens`, {method: "POST", data: {}}),
  confirmScreen: (id, expectedScreenNo) =>
    request(`/claim-lists/${id}/screens/confirm`, {method: "POST", data: {expected_screen_no: expectedScreenNo}}),
  claimScreens: id => request(`/claim-lists/${id}/screens`),
};
