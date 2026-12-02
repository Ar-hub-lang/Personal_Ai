const dashboardRefresh = document.querySelector("#dashboard-refresh");
const dashboardLive = document.querySelector("#dashboard-live");
const dashboardStatus = document.querySelector("#dashboard-status");
const healthCards = [...dashboardPanel.querySelectorAll("[data-health-check]")];
let dashboardInterval;

function syncDashboardPolling() {
  const active = dashboardLive.checked && !dashboardPanel.hidden && !document.hidden;
  if (active && !dashboardInterval) {
    dashboardInterval = setInterval(refreshDashboard, 15000);
  } else if (!active && dashboardInterval) {
    clearInterval(dashboardInterval);
    dashboardInterval = undefined;
  }
}

function healthMetric(check, finding) {
  const details = finding.details;
  if (finding.status === "unavailable") return ["Unavailable", finding.summary];
  if (check === "cpu") return [`${details["Busy %"]}%`, finding.summary];
  if (check === "memory") {
    const estimate = details["macOS memory free estimate %"];
    return [`${estimate ?? details["Available %"]}% free`,
      `${details["Physical RAM (GiB)"]} GiB physical RAM${estimate === undefined ? "" : " · macOS estimate"}`];
  }
  if (check === "disk") return [`${details["Available (GiB)"]} GiB free`, `${details["Used %"]}% used on the project volume`];
  return [finding.status === "attention" ? "Needs attention" : "Connected locally", finding.summary];
}

async function refreshDashboard() {
  if (dashboardRefresh.disabled || dashboardPanel.hidden) return;
  dashboardRefresh.disabled = true;
  setStatus(dashboardStatus, "Reading system health…");
  let incomplete = false;
  try {
    for (const card of healthCards) {
      if (dashboardPanel.hidden) return;
      const value = card.querySelector(".health-value");
      const detail = card.querySelector(".health-detail");
      const check = card.dataset.healthCheck;
      try {
        const { finding } = await sendRequest("/diagnostics/run", "application/json", JSON.stringify({ check }));
        [value.textContent, detail.textContent] = healthMetric(check, finding);
        card.dataset.state = finding.status;
        incomplete ||= finding.status === "unavailable";
      } catch (error) {
        value.textContent = "Unavailable";
        detail.textContent = error.message;
        card.dataset.state = "unavailable";
        incomplete = true;
      }
    }
    const time = new Date().toLocaleTimeString();
    setStatus(dashboardStatus, incomplete ? `Checked at ${time}. Some readings are unavailable.` : `Updated at ${time}.`);
  } finally {
    dashboardRefresh.disabled = false;
  }
}

dashboardRefresh.addEventListener("click", refreshDashboard);
dashboardLive.addEventListener("change", () => {
  syncDashboardPolling();
  if (dashboardLive.checked) void refreshDashboard();
});
document.addEventListener("visibilitychange", syncDashboardPolling);

for (const button of dashboardPanel.querySelectorAll("[data-open-check]")) {
  button.addEventListener("click", async () => {
    selectMode("diagnostics");
    await loadDiagnosticChecks();
    if (diagnosticPicker.disabled || diagnosticsPanel.hidden) return;
    diagnosticPicker.value = button.dataset.openCheck;
    updateDiagnosticSelection();
    await runDiagnosticCheck();
  });
}

const historyFilter = document.querySelector("#history-filter");
const historyRefresh = document.querySelector("#history-refresh");
const historyStatus = document.querySelector("#history-status");
const historyEntries = document.querySelector("#history-entries");
const diagnosticHistoryKey = "it-support.recent-checks";
const diagnosticHistory = [];
let savedHistory = [];
let unavailableHistory = [];

try {
  const stored = JSON.parse(window.sessionStorage.getItem(diagnosticHistoryKey) || "[]");
  if (Array.isArray(stored)) diagnosticHistory.push(...stored.slice(0, 20));
} catch {}

function recordDiagnosticHistory(title, status, time) {
  const summary = { ok: "Check complete", attention: "Needs attention", unavailable: "Unavailable" }[status];
  diagnosticHistory.unshift({ type: "diagnostic", title, summary, time });
  diagnosticHistory.length = Math.min(20, diagnosticHistory.length);
  try { window.sessionStorage.setItem(diagnosticHistoryKey, JSON.stringify(diagnosticHistory)); } catch {}
}

function renderHistory() {
  const types = { diagnostic: "Diagnostic", case: "Saved case", repair: "Repair" };
  const entries = [...diagnosticHistory, ...savedHistory]
    .filter((entry) => entry && (historyFilter.value === "all" || entry.type === historyFilter.value))
    .sort((left, right) => Date.parse(right.time) - Date.parse(left.time));
  historyEntries.replaceChildren(...entries.map((entry) => {
    const row = document.createElement("li");
    const title = document.createElement("strong");
    title.textContent = entry.title;
    const detail = document.createElement("p");
    detail.textContent = [types[entry.type], entry.summary].filter(Boolean).join(" · ");
    const time = document.createElement("time");
    time.dateTime = entry.time;
    time.textContent = new Date(entry.time).toLocaleString();
    const heading = document.createElement("div");
    heading.append(title, time);
    row.append(heading, detail);
    return row;
  }));
  const missing = unavailableHistory.filter(({ type }) => historyFilter.value === "all" || historyFilter.value === type);
  setStatus(historyStatus, missing.length ? `Couldn’t load ${missing.map(({ label }) => label).join(" or ")}.` :
    entries.length ? "" : "No activity in this view yet.", Boolean(missing.length));
}

async function refreshHistory() {
  if (historyRefresh.disabled) return;
  historyRefresh.disabled = true;
  setStatus(historyStatus, "Loading history…");
  const workflows = { vpn: "VPN", printer: "Printer", password: "Password reset", software: "Software installation" };
  const [cases, repairs] = await Promise.allSettled([
    policyData("/resolution/experience").then(({ cases }) => cases.map((row) => ({
      type: "case", title: row.title, time: row.recorded_at,
      summary: `${workflows[row.workflow]} · ${row.outcome === "worked" ? "Worked" : "Still failing"}`,
    }))),
    policyData("/repairs/audit").then(({ events }) => events.map((row) => ({
      type: "repair", title: row.action, time: row.time, summary: row.event.replaceAll("_", " "),
    }))),
  ]);
  unavailableHistory = [];
  if (cases.status === "rejected") unavailableHistory.push({ type: "case", label: "saved cases" });
  if (repairs.status === "rejected") unavailableHistory.push({ type: "repair", label: "repair events" });
  savedHistory = [...(cases.value || []), ...(repairs.value || [])];
  historyRefresh.disabled = false;
  renderHistory();
}

historyFilter.addEventListener("change", renderHistory);
historyRefresh.addEventListener("click", refreshHistory);

const approvalOverview = document.querySelector("#approval-overview-status");
const approvalActions = document.querySelector("#approval-overview-actions");

function showPendingApprovals() {
  const pending = [...resolutionRepairs.querySelectorAll(".repair-approval:not([hidden])")];
  approvalOverview.textContent = pending.length ? `${pending.length} ${pending.length === 1 ? "repair needs" : "repairs need"} your decision.` :
    "Select a repair to review what it changes before approving it.";
  approvalActions.replaceChildren(...pending.map((panel) => {
    const title = panel.closest(".repair-panel").querySelector("h2");
    const button = document.createElement("button");
    button.type = "button";
    button.className = "secondary";
    button.textContent = `Review ${title.textContent}`;
    button.addEventListener("click", () => {
      const heading = panel.querySelector("h3");
      heading.tabIndex = -1;
      heading.focus();
    });
    return button;
  }));
}

new MutationObserver(showPendingApprovals).observe(resolutionRepairs, {
  subtree: true, attributes: true, attributeFilter: ["hidden"],
});
