const repairIndicator = document.querySelector("#ollama-indicator");
const repairStateLabel = document.querySelector("#ollama-state");
const repairCheck = document.querySelector("#ollama-check");
const repairPreview = document.querySelector("#ollama-preview");
const repairUndo = document.querySelector("#ollama-undo");
const repairApproval = document.querySelector("#ollama-approval");
const repairApprove = document.querySelector("#ollama-approve");
const repairCancel = document.querySelector("#ollama-cancel");
const repairActionStatus = document.querySelector("#ollama-action-status");
const repairResult = document.querySelector("#ollama-repair-result");

let repairAvailability;
let repairDecision;
let repairBusy = false;

function setRepairBusy(busy) {
  repairBusy = busy;
  for (const button of [repairCheck, repairPreview, repairUndo, repairApprove, repairCancel]) {
    button.disabled = busy;
  }
}

const repairIndicators = {
  ready: ["Ready", "good"],
  offline: ["Stopped", "attention"],
  port_busy: ["Port in use", "attention"],
  missing_runtime: ["Setup required", "attention"],
  managed_unavailable: ["Unresponsive", "attention"],
  unsupported: ["macOS only", "neutral"],
};

function setRepairIndicator(element, title, tone = "neutral") {
  element.textContent = title;
  element.dataset.tone = tone;
}

function setRepairFlowStage(selector, text, tone = "neutral") {
  const stage = document.querySelector(selector);
  stage.dataset.tone = tone;
  stage.querySelector("p").textContent = text;
}

function displayOllamaStatus(status) {
  repairAvailability = status;
  setRepairIndicator(repairIndicator, ...(repairIndicators[status.state] || ["Unavailable", "attention"]));
  repairStateLabel.textContent = status.message;
  repairPreview.hidden = !status.can_start;
  repairUndo.hidden = !status.rollback_id;
}

async function refreshOllamaStatus() {
  const response = await fetch("/repairs/ollama/status", { cache: "no-store" });
  if (!response.ok) throw new Error("Repair status is only available in the local app.");
  displayOllamaStatus(await response.json());
}

async function checkRepairAvailability() {
  if (repairBusy) return;
  repairDecision = null;
  repairApproval.hidden = true;
  setRepairBusy(true);
  setRepairIndicator(repairIndicator, "Checking…");
  setStatus(repairActionStatus, "Checking Ollama availability…");
  try {
    await refreshOllamaStatus();
    const checkedAt = new Date().toLocaleTimeString();
    const next = repairAvailability.state === "ready" ? " No repair needed." :
      repairAvailability.can_start ? " Select Review repair to continue." : "";
    setStatus(repairActionStatus, `Checked at ${checkedAt}.${next}`);
  } catch (error) {
    displayOllamaStatus({ state: "unknown", message: "", can_start: false });
    setStatus(repairActionStatus, error.message, true);
  } finally {
    setRepairBusy(false);
  }
}

repairCheck.addEventListener("click", checkRepairAvailability);

function showRepairReview(title, details, buttonLabel) {
  document.querySelector("#ollama-approval-title").textContent = title;
  renderDiagnosticDetails(document.querySelector("#ollama-approval-details"), details);
  repairApprove.textContent = buttonLabel;
  repairApproval.hidden = false;
  repairResult.hidden = true;
  setStatus(repairActionStatus, "");
  repairApprove.focus();
}

repairPreview.addEventListener("click", async () => {
  if (repairBusy) return;
  setRepairBusy(true);
  try {
    const preview = await sendRequest("/repairs/ollama/preview", "application/json", "{}");
    repairDecision = { path: "execute", payload: { approval: preview.approval } };
    showRepairReview(preview.title, {
      "Risk": preview.risk,
      "Before": preview.before,
      "Change": preview.change,
      "Recovery": preview.recovery,
      "Approval expires": `${preview.expires_in} seconds after preview`,
    }, "Approve and start");
  } catch (error) {
    setStatus(repairActionStatus, error.message, true);
  } finally {
    setRepairBusy(false);
    if (repairDecision) repairApprove.focus();
  }
});

repairUndo.addEventListener("click", () => {
  if (repairBusy || !repairAvailability?.rollback_id) return;
  repairDecision = { path: "rollback", payload: { repair_id: repairAvailability.rollback_id } };
  showRepairReview("Undo the local Ollama repair", {
    "Change": "Stop the Ollama process started by this repair.",
    "Impact": "An active model response may be interrupted.",
  }, "Approve and undo");
});

repairCancel.addEventListener("click", async () => {
  const decision = repairDecision;
  repairDecision = null;
  repairApproval.hidden = true;
  setStatus(repairActionStatus, "Repair canceled.");
  if (decision?.path !== "execute") return;
  setRepairBusy(true);
  try {
    await sendRequest("/repairs/ollama/cancel", "application/json", JSON.stringify(decision.payload));
  } catch (error) {
    setStatus(repairActionStatus, error.message, true);
  } finally {
    setRepairBusy(false);
  }
});

const repairStates = {
  ready: "Ollama responding",
  offline: "Ollama stopped",
  port_busy: "Local port occupied",
  missing_runtime: "Bundled runtime unavailable",
  managed_unavailable: "Repair process unresponsive",
  unknown: "Verification incomplete",
};

repairApprove.addEventListener("click", async () => {
  if (repairBusy || !repairDecision) return;
  const { path, payload } = repairDecision;
  repairDecision = null;
  repairApproval.hidden = true;
  setRepairBusy(true);
  setStatus(repairActionStatus, path === "execute" ? "Starting and verifying Ollama…" : "Undoing the repair…");
  try {
    const result = await sendRequest(
      `/repairs/ollama/${path}`, "application/json", JSON.stringify({ ...payload, approved: true }),
    );
    document.querySelector("#ollama-result-title").textContent = {
      verified: "Repair verified",
      rolled_back: "Repair undone",
      start_failed: "Repair did not verify",
      cleanup_incomplete: "Repair needs attention",
    }[result.state];
    renderDiagnosticDetails(document.querySelector("#ollama-results"), {
      "Before": repairStates[result.before] ?? result.before,
      "After": repairStates[result.after] ?? result.after,
    });
    repairResult.hidden = false;
    setStatus(repairActionStatus, [result.message, result.audit_warning].filter(Boolean).join(" "),
      !["verified", "rolled_back"].includes(result.state) || Boolean(result.audit_warning));
    displayOllamaStatus({
      state: result.after,
      message: repairStates[result.after] ?? result.after,
      can_start: result.after === "offline",
      rollback_id: result.rollback_id,
    });
    void loadModels();
  } catch (error) {
    setStatus(repairActionStatus, error.message, true);
  } finally {
    setRepairBusy(false);
  }
});
