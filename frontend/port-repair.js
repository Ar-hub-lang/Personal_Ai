const portRepairIndicator = document.querySelector("#port-repair-indicator");
const portRepairState = document.querySelector("#port-repair-state");
const portRepairFlow = document.querySelector("#port-repair-flow");
const portRepairSeed = document.querySelector("#port-repair-seed");
const portRepairPreview = document.querySelector("#port-repair-preview");
const portRepairUndo = document.querySelector("#port-repair-undo");
const portRepairCheck = document.querySelector("#port-repair-check");
const portRepairReset = document.querySelector("#port-repair-reset");
const portRepairApproval = document.querySelector("#port-repair-approval");
const portRepairApprove = document.querySelector("#port-repair-approve");
const portRepairCancel = document.querySelector("#port-repair-cancel");
const portRepairFeedback = document.querySelector("#port-repair-feedback");

const portRepairLabels = {
  idle: ["Ready to test", "neutral"],
  owned: ["Test conflict detected", "attention"],
  free: ["Port free", "good"],
  blocked: ["Port in use", "attention"],
  unavailable: ["Verification incomplete", "attention"],
  unsupported: ["macOS only", "neutral"],
};

let portRepairSnapshot;
let portRepairToken;
let portRepairBusy = false;

function setPortRepairBusy(busy) {
  portRepairBusy = busy;
  for (const button of [portRepairSeed, portRepairPreview, portRepairUndo, portRepairCheck, portRepairReset,
    portRepairApprove, portRepairCancel]) {
    button.disabled = busy;
  }
}

function renderPortRepair(result) {
  portRepairSnapshot = result;
  setRepairIndicator(portRepairIndicator, ...portRepairLabels[result.state]);
  portRepairState.textContent = result.message;
  portRepairSeed.hidden = result.state !== "idle";
  portRepairPreview.hidden = result.state !== "owned" || Boolean(portRepairToken);
  portRepairUndo.hidden = !result.rollback_id;
  portRepairReset.hidden = !result.port;
  portRepairCheck.hidden = !result.port;
  portRepairFlow.hidden = !result.port;
  if (!result.port) return;

  const target = "127.0.0.1:" + result.port;
  const owner = result.pid || result.stopped_pid;
  const tense = result.state === "owned" ? " is held" : " was held";
  setRepairFlowStage("#port-flow-cause", owner ? target + tense + " by the test listener (PID " + owner + ")."
    : target + " needs an ownership check.", "attention");
  setRepairFlowStage("#port-flow-action", result.stopped_pid ? "The app stopped its test listener."
    : result.state === "owned" ? "Stop the app-owned listener after approval."
      : "Confirm ownership before changing anything.", result.stopped_pid ? "good" : "neutral");
  const resultText = {
    free: "Verified. A new local bind succeeded.",
    owned: "Waiting for a fresh port check.",
    blocked: "The port is occupied. Use a different port.",
    unavailable: "Run the port check again.",
  };
  setRepairFlowStage("#port-flow-result", resultText[result.state], result.state === "free" ? "good"
    : result.state === "owned" ? "neutral" : "attention");
}

async function fetchPortRepair() {
  const response = await fetch("/repairs/tcp-port/status", { cache: "no-store" });
  if (!response.ok) throw new Error("Port repair status is available from the local app.");
  renderPortRepair(await response.json());
}

async function checkPortRepair() {
  if (portRepairBusy || portRepairToken) return;
  setPortRepairBusy(true);
  try {
    await fetchPortRepair();
    setStatus(portRepairFeedback, "");
  } catch (error) {
    setRepairIndicator(portRepairIndicator, "Unavailable", "attention");
    setStatus(portRepairFeedback, error.message, true);
  } finally {
    setPortRepairBusy(false);
  }
}

async function runPortRepair(path, body, pending, success = "") {
  if (portRepairBusy) return;
  portRepairToken = null;
  portRepairApproval.hidden = true;
  setPortRepairBusy(true);
  setStatus(portRepairFeedback, pending);
  if (path === "execute") {
    setRepairFlowStage("#port-flow-action", "Stopping the app-owned listener…", "attention");
    setRepairFlowStage("#port-flow-result", "Checking whether the same port is free.");
  }
  try {
    const result = await sendRequest("/repairs/tcp-port/" + path, "application/json", JSON.stringify(body));
    if (path === "cancel") {
      await fetchPortRepair();
    } else {
      portRepairToken = result.approval || null;
      renderPortRepair(result);
      portRepairApproval.hidden = !portRepairToken;
    }
    setStatus(portRepairFeedback, result.audit_warning || success, Boolean(result.audit_warning));
  } catch (error) {
    try { await fetchPortRepair(); } catch { /* Keep the action error visible. */ }
    setStatus(portRepairFeedback, error.message, true);
  } finally {
    setPortRepairBusy(false);
    if (portRepairToken) portRepairApprove.focus();
  }
}

portRepairCheck.addEventListener("click", checkPortRepair);
portRepairSeed.addEventListener("click", () => runPortRepair("seed", { approved: true }, "Creating a test listener…"));
portRepairPreview.addEventListener("click", () => runPortRepair("preview", {}, "Checking listener ownership…"));
portRepairApprove.addEventListener("click", () => {
  if (portRepairToken) void runPortRepair("execute", { approval: portRepairToken, approved: true }, "Freeing the port…");
});
portRepairCancel.addEventListener("click", () => {
  if (portRepairToken) void runPortRepair("cancel", { approval: portRepairToken }, "Canceling the preview…", "Repair canceled.");
});
portRepairUndo.addEventListener("click", () => {
  if (portRepairSnapshot?.rollback_id) void runPortRepair("rollback",
    { approved: true, repair_id: portRepairSnapshot.rollback_id }, "Restoring the test listener…", "Test listener restored.");
});
portRepairReset.addEventListener("click", () => runPortRepair("reset", { approved: true }, "Cleaning up the test…"));
