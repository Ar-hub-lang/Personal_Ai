const repairCoverageFields = document.querySelector("#repair-coverage-fields");
const repairCoverageFeedback = document.querySelector("#repair-coverage-feedback");
const coverageLabels = { test: "Disposable repair test", guided: "Guided troubleshooting", diagnostic: "Diagnostic guidance" };
let repairCoveragePending = false;

async function loadRepairCoverage() {
  if (repairCoverageFields.children.length || repairCoveragePending) return;
  repairCoveragePending = true;
  try {
    const response = await fetch("/repairs/coverage", { cache: "no-store" });
    if (!response.ok) throw new Error("Repair coverage is available from the local app.");
    const { fields } = await response.json();
    for (const field of fields) {
      const row = document.createElement("tr");
      const name = document.createElement("th");
      name.scope = "row";
      name.textContent = field.label;
      const level = document.createElement("td");
      level.textContent = coverageLabels[field.level];
      const action = document.createElement("td");
      if (field.repair) {
        const link = document.createElement("a");
        link.href = "#" + field.repair;
        link.textContent = "Open repair test";
        action.append(link);
      } else {
        const button = document.createElement("button");
        button.type = "button";
        button.className = "secondary";
        button.textContent = "Open guidance";
        button.addEventListener("click", async () => {
          selectResolutionView("guided");
          await loadResolutionWorkflows();
          selectResolutionSuggestion({ check: field.id, label: field.label });
        });
        action.append(button);
      }
      row.append(name, level, action);
      repairCoverageFields.append(row);
    }
    document.querySelector("#repair-coverage-summary").textContent = "Repair coverage across " + fields.length + " fields";
    document.querySelector("#repair-coverage-table").hidden = false;
    setStatus(repairCoverageFeedback, "");
  } catch (error) {
    setStatus(repairCoverageFeedback, error.message, true);
  } finally {
    repairCoveragePending = false;
  }
}

function makeSampleRepair(kind, title) {
  const template = document.querySelector("#sample-repair-template");
  const card = template.content.firstElementChild.cloneNode(true);
  card.id = kind + "-repair";
  const heading = card.querySelector("h2");
  heading.textContent = title;
  heading.id = card.id + "-title";
  card.setAttribute("aria-labelledby", heading.id);
  document.querySelector("#sample-repairs").append(card);

  const button = (action) => card.querySelector('[data-action="' + action + '"]');
  const feedback = card.querySelector(".status");
  const approval = card.querySelector(".repair-approval");
  const indicator = card.querySelector(".repair-indicator");
  const path = "/repairs/sample/" + kind + "/";
  const labels = {
    idle: ["Ready to test", "neutral"],
    fault: ["Fault detected", "attention"],
    verified: ["Verified", "good"],
    unavailable: ["Verification incomplete", "attention"],
    unsupported: ["Unavailable", "neutral"],
  };
  const stage = (key, text, tone) => setRepairFlowStage(
    "#" + card.id + ' [data-stage="' + key + '"]', text, tone,
  );
  let decision;
  let rollback;
  let busy = false;

  function render(result) {
    rollback = result.rollback_id;
    const active = !["idle", "unsupported"].includes(result.state);
    const verified = result.state === "verified";
    setRepairIndicator(indicator, ...labels[result.state]);
    card.querySelector(".repair-state").textContent = result.message;
    card.querySelector(".repair-flow").hidden = !active;
    button("seed").hidden = result.state !== "idle";
    button("preview").hidden = !result.can_repair || Boolean(decision);
    button("undo").hidden = !rollback || !verified;
    button("reset").hidden = !active;
    approval.hidden = !decision;
    if (!active) return;
    approval.querySelector("p").textContent = result.fix;
    stage("fault", result.state === "unavailable" ? "The test state needs a fresh check." : result.fault, "attention");
    stage("action", result.fix, verified ? "good" : "neutral");
    stage("verification", verified ? result.verification : result.state === "fault"
      ? "Waiting for the follow-up check." : "The app could not verify the test state.", verified ? "good" : "neutral");
  }

  function setBusy(value) {
    busy = value;
    for (const control of card.querySelectorAll("button")) control.disabled = value;
  }

  async function readStatus() {
    const response = await fetch(path + "status", { cache: "no-store" });
    if (!response.ok) throw new Error("Test status is available from the local app.");
    render(await response.json());
  }

  async function refresh() {
    if (busy || decision) return;
    setBusy(true);
    try {
      await readStatus();
      setStatus(feedback, "");
    } catch (error) {
      setRepairIndicator(indicator, "Unavailable", "attention");
      setStatus(feedback, error.message, true);
    } finally {
      setBusy(false);
    }
  }

  async function run(action, body, pending, done = "") {
    if (busy) return;
    decision = null;
    approval.hidden = true;
    setBusy(true);
    setStatus(feedback, pending);
    if (action === "execute") stage("verification", "Checking the restored test state…");
    try {
      const result = await sendRequest(path + action, "application/json", JSON.stringify(body));
      if (action === "cancel") await readStatus();
      else {
        decision = result.approval || null;
        render(result);
      }
      setStatus(feedback, result.audit_warning || done, Boolean(result.audit_warning));
    } catch (error) {
      try { await readStatus(); } catch { /* Keep the action error visible. */ }
      setStatus(feedback, error.message, true);
    } finally {
      setBusy(false);
      if (decision) button("approve").focus();
    }
  }

  button("seed").addEventListener("click", () => run("seed", { approved: true }, "Creating the test fault…"));
  button("preview").addEventListener("click", () => run("preview", {}, "Checking the test fault…"));
  button("approve").addEventListener("click", () => {
    if (decision) void run("execute", { approval: decision, approved: true }, "Repairing and verifying…");
  });
  button("cancel").addEventListener("click", () => {
    if (decision) void run("cancel", { approval: decision }, "Canceling the preview…", "Repair canceled.");
  });
  button("undo").addEventListener("click", () => {
    if (rollback) void run("rollback", { approved: true, repair_id: rollback }, "Restoring the test before state…", "Repair undone.");
  });
  button("reset").addEventListener("click", () => run("reset", { approved: true }, "Cleaning up the test…"));
  return refresh;
}

const sampleRepairChecks = [
  makeSampleRepair("sqlite", "SQLite backup restore"),
  makeSampleRepair("dns", "DNS resolver profile test"),
];

async function checkSampleRepairs() {
  await Promise.all(sampleRepairChecks.map((refresh) => refresh()));
}
