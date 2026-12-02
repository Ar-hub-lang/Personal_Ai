const pyRepairIndicator = document.querySelector("#python-dependency-indicator");
const pyRepairState = document.querySelector("#python-dependency-state");
const pyRepairFlow = document.querySelector("#python-dependency-flow");
const pyRepairSeed = document.querySelector("#python-dependency-seed");
const pyRepairPreview = document.querySelector("#python-dependency-preview");
const pyRepairUndo = document.querySelector("#python-dependency-undo");
const pyRepairReset = document.querySelector("#python-dependency-reset");
const pyRepairApproval = document.querySelector("#python-dependency-approval");
const pyRepairApprove = document.querySelector("#python-dependency-approve");
const pyRepairCancel = document.querySelector("#python-dependency-cancel");
const pyRepairFeedback = document.querySelector("#python-dependency-feedback");
const pyRepairLabels = {
  idle: ["Ready to test", "neutral"],
  missing: ["Dependency missing", "attention"],
  verified: ["Verified", "good"],
  unavailable: ["Check incomplete", "attention"],
  unsupported: ["macOS only", "neutral"],
};

let pyRepairToken;
let pyRepairRollback;
let pyRepairBusy = false;

function setPythonDependencyBusy(busy) {
  pyRepairBusy = busy;
  for (const button of [pyRepairSeed, pyRepairPreview, pyRepairUndo, pyRepairReset, pyRepairApprove, pyRepairCancel]) {
    button.disabled = busy;
  }
}

function renderPythonDependencyRepair(result) {
  const testing = result.state !== "idle" && result.state !== "unsupported";
  const verified = result.state === "verified";
  pyRepairRollback = result.rollback_id;
  setRepairIndicator(pyRepairIndicator, ...pyRepairLabels[result.state]);
  pyRepairState.textContent = result.message;
  pyRepairSeed.hidden = result.state !== "idle";
  pyRepairPreview.hidden = !result.can_repair || Boolean(pyRepairToken);
  pyRepairUndo.hidden = !pyRepairRollback;
  pyRepairReset.hidden = !testing;
  pyRepairFlow.hidden = !testing;
  if (!testing) return;

  const wanted = result.package + " " + result.expected_version;
  setRepairFlowStage("#python-dependency-cause", verified ? wanted + " was missing from the original environment."
    : wanted + " is the required package for this test.", "attention");
  setRepairFlowStage("#python-dependency-action", verified ? "Installed from the app’s local package file."
    : "Install the local package in a separate test environment after approval.", verified ? "good" : "neutral");
  const verification = {
    missing: "Waiting to check the installed version and import.",
    verified: "Version " + result.installed_version + " found. Import passed.",
    unavailable: "The version or import could not be verified.",
  };
  setRepairFlowStage("#python-dependency-result", verification[result.state],
    verified ? "good" : result.state === "unavailable" ? "attention" : "neutral");
}

async function fetchPythonDependencyRepair() {
  const response = await fetch("/repairs/python-dependency/status", { cache: "no-store" });
  if (!response.ok) throw new Error("Python repair status is available from the local app.");
  renderPythonDependencyRepair(await response.json());
}

async function checkPythonDependencyRepair() {
  if (pyRepairBusy || pyRepairToken) return;
  setPythonDependencyBusy(true);
  try {
    await fetchPythonDependencyRepair();
    setStatus(pyRepairFeedback, "");
  } catch (error) {
    setRepairIndicator(pyRepairIndicator, "Unavailable", "attention");
    setStatus(pyRepairFeedback, error.message, true);
  } finally {
    setPythonDependencyBusy(false);
  }
}

async function runPythonDependencyRepair(action, payload, pending, success = "") {
  if (pyRepairBusy) return;
  pyRepairToken = null;
  pyRepairApproval.hidden = true;
  setPythonDependencyBusy(true);
  setStatus(pyRepairFeedback, pending);
  if (action === "execute") {
    setRepairFlowStage("#python-dependency-action", "Installing the local test package…", "attention");
    setRepairFlowStage("#python-dependency-result", "Version and import checks will run after installation.");
  }
  try {
    const result = await sendRequest("/repairs/python-dependency/" + action, "application/json", JSON.stringify(payload));
    if (action === "cancel") {
      await fetchPythonDependencyRepair();
    } else {
      pyRepairToken = result.approval || null;
      renderPythonDependencyRepair(result);
      pyRepairApproval.hidden = !pyRepairToken;
    }
    setStatus(pyRepairFeedback, result.audit_warning || success, Boolean(result.audit_warning));
  } catch (error) {
    try { await fetchPythonDependencyRepair(); } catch { /* Keep the action error visible. */ }
    setStatus(pyRepairFeedback, error.message, true);
  } finally {
    setPythonDependencyBusy(false);
    if (pyRepairToken) pyRepairApprove.focus();
  }
}

pyRepairSeed.addEventListener("click", () => runPythonDependencyRepair("seed", { approved: true }, "Creating the test environment…"));
pyRepairPreview.addEventListener("click", () => runPythonDependencyRepair("preview", {}, "Confirming the missing package…"));
pyRepairApprove.addEventListener("click", () => {
  if (pyRepairToken) void runPythonDependencyRepair("execute", { approval: pyRepairToken, approved: true }, "Installing and verifying…");
});
pyRepairCancel.addEventListener("click", () => {
  if (pyRepairToken) void runPythonDependencyRepair("cancel", { approval: pyRepairToken }, "Canceling the preview…", "Repair canceled.");
});
pyRepairUndo.addEventListener("click", () => {
  if (pyRepairRollback) void runPythonDependencyRepair("rollback", { approved: true, repair_id: pyRepairRollback },
    "Restoring the original environment…", "Original test environment restored.");
});
pyRepairReset.addEventListener("click", () => runPythonDependencyRepair("reset", { approved: true }, "Cleaning up the test…"));
