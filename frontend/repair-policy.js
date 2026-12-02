const repairControls = document.querySelector("#repair-controls");

async function policyData(path) {
  const response = await fetch(path, { cache: "no-store" });
  if (!response.ok) throw new Error("This data is available from the local app.");
  return response.json();
}

async function showRepairPolicy() {
  const status = document.querySelector("#repair-policy-status");
  try {
    const { actions, supported } = await policyData("/repairs/policy");
    const table = document.querySelector("#repair-policy-table");
    table.hidden = !supported;
    const liveActions = actions.filter(action => action.scope !== "Disposable test");
    document.querySelector("#repair-policy-actions").replaceChildren(...liveActions.map((action) => {
      const row = document.createElement("tr");
      for (const value of [action.title, `${action.risk === "medium" ? "Medium" : "Low"} risk · ${action.scope}`, action.rollback]) {
        const cell = document.createElement("td");
        cell.textContent = value;
        row.append(cell);
      }
      return row;
    }));
    setStatus(status, supported ? "Repairs run only after approval." : "These repair actions are available on macOS.");
  } catch (error) {
    setStatus(status, error.message, true);
  }
}

async function showRepairAudit() {
  const status = document.querySelector("#repair-audit-status");
  try {
    const { events } = await policyData("/repairs/audit");
    document.querySelector("#repair-audit-list").replaceChildren(...events.map((event) => {
      const row = document.createElement("li");
      const state = [event.before, event.after].filter(Boolean).join(" → ");
      row.textContent = [event.action, event.event.replaceAll("_", " "), state,
        new Date(event.time).toLocaleString()].filter(Boolean).join(" · ");
      return row;
    }));
    setStatus(status, events.length ? "" : "No recorded repair events.");
  } catch (error) {
    setStatus(status, error.message, true);
  }
}

repairControls.addEventListener("toggle", () => {
  if (repairControls.open) void Promise.all([showRepairPolicy(), showRepairAudit()]);
});
