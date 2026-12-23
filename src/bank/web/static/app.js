// The console. The token stays in memory, so closing the tab signs you out.
// Text from the server is only ever added with textContent, never as HTML.

const $ = (id) => document.getElementById(id);
let token = null;
let me = null;

function element(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [name, value] of Object.entries(props)) {
    if (name === "class") node.className = value;
    else if (name.startsWith("on")) node.addEventListener(name.slice(2), value);
    else if (name in node) node[name] = value;
    else node.setAttribute(name, value);
  }
  node.append(...children);
  return node;
}

function say(text, tone = "") {
  const box = $("message");
  box.textContent = text;
  box.className = tone;
  box.hidden = !text;
}

async function api(path, { method = "GET", body, key } = {}) {
  const headers = { Authorization: `Bearer ${token}` };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (key) headers["Idempotency-Key"] = key;
  const response = await fetch(`/v1${path}`, {
    method,
    headers,
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (response.status === 401) signOut("Your session has ended. Sign in again.");
  if (response.status === 204) return null;
  const data = await response.json();
  if (!response.ok) {
    const fields = (data.errors ?? []).map((e) => `${e.field}: ${e.message}`).join(" ");
    throw new Error(fields || data.detail);
  }
  return data;
}

const nzd = new Intl.NumberFormat("en-NZ", { style: "currency", currency: "NZD" });
const money = (text) => nzd.format(text);
const words = (text) => text.replaceAll("_", " ");
const sentence = (text) => words(text).replace(/^./, (first) => first.toUpperCase());

function table(columns, rows, emptyText) {
  if (!rows.length) return element("p", { class: "empty" }, emptyText);
  const head = element("tr", {}, ...columns.map((c) =>
    element("th", { scope: "col", class: c.number ? "number" : "" }, c.title)));
  const lines = rows.map((row) => element("tr", {}, ...columns.map((c) => {
    const value = c.value(row);
    const tone = c.tone?.(row) ?? "";
    return element("td", { class: `${c.number ? "number" : ""} ${tone}` }, value);
  })));
  return element("div", { class: "scroll" },
    element("table", {}, element("thead", {}, head), element("tbody", {}, ...lines)));
}

const panel = (title, ...children) => element("section", { class: "panel" }, element("h2", {}, title), ...children);

// ---- Accounts -------------------------------------------------------------------------

async function accountsView(view, selectedId) {
  const accounts = await api("/accounts");
  const selected = accounts.find((a) => a.id === selectedId) ?? accounts[0];
  if (!selected) return view.replaceChildren(panel("Accounts", element("p", { class: "empty" }, "No accounts yet.")));
  const cards = element("div", { class: "accounts" }, ...accounts.map((a) =>
    element("button", {
      type: "button", class: "account", "aria-pressed": String(a.id === selected.id),
      onclick: () => show("Accounts", a.id),
    }, a.name, element("b", {}, money(a.balance)), element("small", {}, `${a.number} · ${words(a.product)}${a.status === "active" ? "" : ` · ${a.status}`}`))));

  const lines = element("div");
  const more = element("button", { type: "button", class: "quiet", hidden: true }, "Show older");
  let loaded = [];
  const load = async (before) => {
    const page = await api(`/accounts/${selected.id}/statement?limit=15${before ? `&before=${before}` : ""}`);
    loaded = loaded.concat(page.lines);
    lines.replaceChildren(table([
      { title: "Date", value: (l) => l.value_date },
      { title: "Details", value: (l) => l.description || sentence(l.kind) },
      { title: "Amount", number: true, value: (l) => money(l.change), tone: (l) => (l.change.startsWith("-") ? "" : "good") },
      { title: "Balance", number: true, value: (l) => money(l.balance_after) },
    ], loaded, "Nothing has happened on this account."));
    more.hidden = page.next_before === null;
    more.onclick = () => load(page.next_before);
  };
  await load();
  const statement = panel(`Statement: ${selected.name}`, lines, more);
  if (!me.permissions.includes("transfer:own")) return view.replaceChildren(cards, statement);
  view.replaceChildren(cards, element("div", { class: "columns" }, statement, transferForm(accounts, selected)));
}

function transferForm(accounts, selected) {
  // The key belongs to this form. If the network fails, sending again cannot pay twice.
  let key = crypto.randomUUID();
  const from = element("select", { id: "from", name: "from" }, ...accounts
    .filter((a) => !a.product.startsWith("personal_loan"))
    .map((a) => element("option", { value: a.id, selected: a.id === selected.id }, `${a.name} (${money(a.available)})`)));
  const field = (id, label, props) => [
    element("label", { htmlFor: id }, label), element("input", { id, name: id, required: true, ...props })];
  const form = element("form", { class: "panel" },
    element("h2", {}, "Transfer"), element("label", { htmlFor: "from" }, "From (available balance)"), from,
    ...field("to", "To account number", { placeholder: "MCB and 10 digits", pattern: "MCB[0-9]{10}" }),
    ...field("amount", "Amount (NZD)", { inputMode: "decimal", pattern: "[0-9]+([.][0-9]{1,2})?" }),
    ...field("note", "Description", { maxLength: 140, required: false }),
    element("button", { type: "submit" }, "Send"));
  form.addEventListener("input", () => { key = crypto.randomUUID(); });
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    const data = new FormData(form);
    run(form, async () => {
      await api("/transfers", { method: "POST", key, body: {
        source_account_id: data.get("from"), target_account_number: data.get("to"),
        amount: data.get("amount"), description: data.get("note") } });
      await show("Accounts", data.get("from"));
      say("The transfer is complete.", "good");
    });
  });
  return form;
}

// ---- Staff views ----------------------------------------------------------------------

async function booksView(view) {
  const [report, lines] = await Promise.all([api("/reports/reconciliation"), api("/reports/trial-balance")]);
  const sum = (field) => lines.reduce((total, line) => total + Number(line[field]), 0).toFixed(2);
  view.replaceChildren(
    panel("Reconciliation", table([
      { title: "Check", value: (c) => sentence(c.name) },
      { title: "Result", value: (c) => (c.passed ? "Passed" : "Failed"), tone: (c) => (c.passed ? "good" : "bad") },
      { title: "Detail", value: (c) => c.detail },
    ], report.checks, "")),
    panel("Trial balance", table([
      { title: "Number", value: (l) => l.number }, { title: "Account", value: (l) => l.name },
      { title: "Type", value: (l) => l.category },
      { title: "Debits", number: true, value: (l) => money(l.debits) },
      { title: "Credits", number: true, value: (l) => money(l.credits) },
    ], [...lines, { number: "", name: "Total", category: "", debits: sum("debits"), credits: sum("credits") }], "")));
}

async function alertsView(view) {
  const alerts = await api("/aml/alerts");
  const decide = (alert, status) => () => run(view, async () => {
    const note = prompt(`Why is this alert ${status}? (5 to 140 characters)`);
    if (!note) return;
    await api(`/aml/alerts/${alert.id}/decision`, { method: "POST", body: { status, note } });
    await show("Alerts");
  });
  view.replaceChildren(panel("Open AML alerts", table([
    { title: "Rule", value: (a) => sentence(a.rule) },
    { title: "Severity", value: (a) => a.severity, tone: (a) => (a.severity === "high" ? "bad" : "warn") },
    { title: "Account", value: (a) => a.account_number },
    { title: "Details", value: (a) => Object.entries(a.details).map(([k, v]) => `${k}: ${v}`).join(", ") },
    { title: "Decision", value: (a) => element("div", { class: "actions" },
      element("button", { type: "button", class: "quiet", onclick: decide(a, "dismissed") }, "Dismiss"),
      element("button", { type: "button", class: "quiet", onclick: decide(a, "reported") }, "Report")) },
  ], alerts, "There are no open alerts.")));
}

async function changesView(view) {
  const changes = await api("/parameter-changes");
  const decide = (id, decision) => () => run(view, async () => {
    await api(`/parameter-changes/${id}/${decision}`, { method: "POST" });
    await show("Rate changes");
  });
  view.replaceChildren(panel("Parameter changes", table([
    { title: "Product", value: (c) => `${c.product_code} v${c.product_version}` },
    { title: "Parameter", value: (c) => sentence(c.name) },
    { title: "New value", number: true, value: (c) => String(Number(c.value)) },
    { title: "From", value: (c) => c.effective_from }, { title: "Reason", value: (c) => c.reason },
    { title: "Status", value: (c) => (c.status !== "pending" ? c.status : element("div", { class: "actions" },
      element("button", { type: "button", class: "quiet", onclick: decide(c.id, "approve") }, "Approve"),
      element("button", { type: "button", class: "quiet", onclick: decide(c.id, "reject") }, "Reject"))) },
  ], changes, "There are no changes.")));
}

async function auditView(view) {
  view.replaceChildren(panel("Audit log", table([
    { title: "Time", value: (e) => new Date(e.occurred_at).toLocaleString("en-NZ") },
    { title: "Action", value: (e) => e.action },
    { title: "Details", value: (e) => Object.entries(e.details).map(([k, v]) => `${k}: ${v}`).join(", ") },
    { title: "Hash", value: (e) => e.hash.slice(0, 12) },
  ], await api("/audit-log"), "Nothing has been recorded.")));
}

const VIEWS = [
  { name: "Accounts", open: accountsView, needs: ["accounts:read-own", "accounts:read-all"] },
  { name: "Books", open: booksView, needs: ["reports:read"] },
  { name: "Rate changes", open: changesView, needs: ["parameters:approve"] },
  { name: "Alerts", open: alertsView, needs: ["alerts:manage"] },
  { name: "Audit log", open: auditView, needs: ["audit:read"] },
];

// ---- Session and navigation -----------------------------------------------------------

async function run(area, work) {
  const buttons = area.querySelectorAll("button");
  buttons.forEach((b) => { b.disabled = true; });
  say("");
  try {
    await work();
  } catch (error) {
    say(error.message, "bad");
  } finally {
    buttons.forEach((b) => { b.disabled = false; });
  }
}

async function show(name, ...rest) {
  say("");
  for (const tab of $("tabs").children) tab.setAttribute("aria-current", tab.textContent === name ? "page" : "false");
  await VIEWS.find((v) => v.name === name).open($("view"), ...rest);
}

function signOut(text = "") {
  token = me = null;
  $("workspace").hidden = $("who").hidden = true;
  $("sign-in").hidden = false;
  $("view").replaceChildren();
  say(text);
}

$("sign-in").addEventListener("submit", (event) => {
  event.preventDefault();
  run(event.target, async () => {
    const response = await fetch("/v1/auth/token", { method: "POST", body: new URLSearchParams(new FormData(event.target)) });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail);
    token = data.access_token;
    event.target.reset();
    me = await api("/me");
    const views = VIEWS.filter((v) => v.needs.some((p) => me.permissions.includes(p)));
    $("tabs").replaceChildren(...views.map((v) =>
      element("button", { type: "button", onclick: () => run($("tabs"), () => show(v.name)) }, v.name)));
    $("who-name").textContent = `${me.username} (${me.role})`;
    $("sign-in").hidden = true;
    $("workspace").hidden = $("who").hidden = false;
    await show(views[0].name);
  });
});

$("sign-out").addEventListener("click", async () => {
  await api("/auth/logout", { method: "POST" }).catch(() => {});
  signOut("You are signed out.");
});
