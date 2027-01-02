const BASE = import.meta.env.VITE_API_URL || "http://localhost:8000";

function token() {
  return localStorage.getItem("beast_token") || "";
}

export function setToken(t) {
  localStorage.setItem("beast_token", t);
}

export function clearToken() {
  localStorage.removeItem("beast_token");
}

export function loggedIn() {
  return !!token();
}

async function req(path, { method = "GET", body, auth = true } = {}) {
  const headers = { "Content-Type": "application/json" };
  if (auth && token()) headers.Authorization = `Bearer ${token()}`;
  const res = await fetch(`${BASE}${path}`, {
    method,
    headers,
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = await res.json().catch(() => ({}));
  if (res.status === 401 && auth) {
    // Token missing/expired — drop it and send the user back to login instead of
    // leaving pages stuck on "loading".
    const had = !!token();
    clearToken();
    if (had) { window.location.reload(); return new Promise(() => {}); }
  }
  if (!res.ok) throw new Error(data.detail || `Request failed (${res.status})`);
  return data;
}

export const api = {
  register: (email, password) => req("/auth/register", { method: "POST", body: { email, password }, auth: false }),
  login: (login, password, totp_code) =>
    req("/auth/login", { method: "POST", body: { login, password, totp_code }, auth: false }),
  me: () => req("/auth/me"),
  adminOverview: () => req("/admin/overview"),
  adminUsers: () => req("/admin/users"),
  adminCreateUser: (payload) => req("/admin/users", { method: "POST", body: payload }),
  adminUpdateUser: (id, payload) => req(`/admin/users/${id}`, { method: "PATCH", body: payload }),
  adminResetPw: (id, new_password) => req(`/admin/users/${id}/password`, { method: "POST", body: { new_password } }),
  adminDeleteUser: (id) => req(`/admin/users/${id}`, { method: "DELETE" }),
  setup2fa: () => req("/auth/2fa/setup", { method: "POST" }),
  enable2fa: (code) => req("/auth/2fa/enable", { method: "POST", body: { code } }),
  disable2fa: (password, code) => req("/auth/2fa/disable", { method: "POST", body: { password, code } }),
  changePassword: (payload) => req("/auth/password", { method: "POST", body: payload }),
  smtpTest: () => req("/smtp/test", { method: "POST" }),
  testSend: (payload) => req("/smtp/test-send", { method: "POST", body: payload }),
  getSettings: () => req("/smtp/settings"),
  saveSettings: (payload) => req("/smtp/settings", { method: "PUT", body: payload }),
  clearAiKey: (f) => req("/smtp/settings", { method: "PUT", body: { ...f, smtp_password: null, ai_api_key: null, ai_clear_key: true } }),
  smtpAccounts: () => req("/smtp/accounts"),
  addSmtpAccount: (payload) => req("/smtp/accounts", { method: "POST", body: payload }),
  updateSmtpAccount: (id, payload) => req(`/smtp/accounts/${id}`, { method: "PUT", body: payload }),
  deleteSmtpAccount: (id) => req(`/smtp/accounts/${id}`, { method: "DELETE" }),
  testSmtpAccount: (id) => req(`/smtp/accounts/${id}/test`, { method: "POST" }),
  listTemplates: () => req("/templates"),
  saveTemplate: (payload) => req("/templates", { method: "POST", body: payload }),
  deleteTemplate: (id) => req(`/templates/${id}`, { method: "DELETE" }),
  listSuppressions: () => req("/suppressions"),
  addSuppression: (payload) => req("/suppressions", { method: "POST", body: payload }),
  deleteSuppression: (id) => req(`/suppressions/${id}`, { method: "DELETE" }),
  createCampaign: (payload) => req("/campaigns", { method: "POST", body: payload }),
  previewCampaign: (payload) => req("/campaigns/preview", { method: "POST", body: payload }),
  aiCommand: (payload) => req("/ai/command", { method: "POST", body: payload }),
  testAi: () => req("/ai/test", { method: "POST" }),
  aiSubjects: (payload) => req("/ai/subjects", { method: "POST", body: payload }),
  aiPolish: (payload) => req("/ai/polish", { method: "POST", body: payload }),
  uploadAttachment: async (id, file) => {
    const fd = new FormData();
    fd.append("file", file);
    const res = await fetch(`${BASE}/campaigns/${id}/attachment`, {
      method: "POST", headers: { Authorization: `Bearer ${token()}` }, body: fd,
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.detail || `Upload failed (${res.status})`);
    return data;
  },
  dnsCheck: (payload) => req("/deliverability/dns", { method: "POST", body: payload }),
  spamCheck: (payload) => req("/deliverability/spam", { method: "POST", body: payload }),
  subjectCheck: (payload) => req("/deliverability/subject", { method: "POST", body: payload }),
  listCheck: (payload) => req("/deliverability/list", { method: "POST", body: payload }),
  sendCampaign: (id) => req(`/campaigns/${id}/send`, { method: "POST" }),
  stopCampaign: (id) => req(`/campaigns/${id}/stop`, { method: "POST" }),
  getCampaign: (id) => req(`/campaigns/${id}`),
  listCampaigns: () => req("/campaigns"),
};
