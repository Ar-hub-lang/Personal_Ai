const macDemoIndicator = document.querySelector("#mac-demo-indicator");
const macDemoSeed = document.querySelector("#mac-demo-seed");
const macDemoRepair = document.querySelector("#mac-demo-repair");
const macDemoApproval = document.querySelector("#mac-demo-approval");
const macDemoApprove = document.querySelector("#mac-demo-approve");
const macDemoCancel = document.querySelector("#mac-demo-cancel");
const macDemoUndo = document.querySelector("#mac-demo-undo");
const macDemoReset = document.querySelector("#mac-demo-reset");
const macDemoFeedback = document.querySelector("#mac-demo-feedback");

let macDemoStatus;
let macDemoPreview;
let macDemoBusy = false;

function setMacDemoBusy(busy) {
  macDemoBusy = busy;
  for (const control of [macDemoSeed, macDemoRepair, macDemoUndo, macDemoReset, macDemoApprove, macDemoCancel]) {
    control.disabled = busy;
  }
}

const macDemoIndicators = {
  unset: ["Ready to test", "neutral"],
  off: ["Test issue detected", "attention"],
  on: ["On", "good"],
  unsupported: ["macOS only", "neutral"],
};

async function refreshMacDemo() {
  const response = await fetch("/repairs/macos-demo/status", { cache: "no-store" });
  if (!response.ok) {
    const data = await response.json();
    throw new Error(typeof data.detail === "string" ? data.detail : "The demo setting could not be read.");
  }
  macDemoStatus = await response.json();
  const indicator = macDemoStatus.rollback_id ? ["Verified", "good"] : macDemoIndicators[macDemoStatus.state];
  setRepairIndicator(macDemoIndicator, ...(indicator || ["Unavailable", "attention"]));
  document.querySelector("#mac-demo-state").textContent = macDemoStatus.message;
  macDemoSeed.hidden = macDemoStatus.state !== "unset";
  macDemoRepair.hidden = macDemoStatus.state !== "off" || Boolean(macDemoPreview);
  if (macDemoStatus.state !== "off") clearMacDemoPreview();
  macDemoUndo.hidden = !macDemoStatus.rollback_id;
  macDemoReset.hidden = !["off", "on"].includes(macDemoStatus.state);
}

function macDemoRequest(action, body = {}) {
  return sendRequest(`/repairs/macos-demo/${action}`, "application/json", JSON.stringify(body));
}

async function checkMacDemoStatus() {
  if (macDemoBusy) return;
  setMacDemoBusy(true);
  setRepairIndicator(macDemoIndicator, "Checking…");
  try {
    await refreshMacDemo();
  } catch (error) {
    setRepairIndicator(macDemoIndicator, "Unavailable", "attention");
    setStatus(macDemoFeedback, error.message, true);
  } finally {
    setMacDemoBusy(false);
  }
}

const macDemoActionLabels = {
  seed: "Test issue created.",
  "auto-repair": "Qwen selected the fix. Test repair verified.",
  execute: "Built-in test repair verified.",
  rollback: "Test repair undone.",
  reset: "Test setting cleaned up.",
};
const macDemoValueLabels = { unset: "Unset", off: "Off", on: "On", unavailable: "Unavailable" };

async function runMacDemoAction(action, fields = {}) {
  if (macDemoBusy) return;
  clearMacDemoPreview();
  setMacDemoBusy(true);
  setStatus(macDemoFeedback, "Updating and checking the demo preference…");
  try {
    const result = await macDemoRequest(action, { ...fields, approved: true });
    renderDiagnosticDetails(document.querySelector("#mac-demo-result"), {
      "Before": macDemoValueLabels[result.before],
      "After": macDemoValueLabels[result.after],
    });
    const feedback = result.verified ? macDemoActionLabels[action] : "The expected value could not be verified.";
    setStatus(macDemoFeedback, [feedback, result.audit_warning].filter(Boolean).join(" "),
      !result.verified || Boolean(result.audit_warning));
    await refreshMacDemo();
  } catch (error) {
    setStatus(macDemoFeedback, error.message, true);
  } finally {
    setMacDemoBusy(false);
  }
}

macDemoSeed.addEventListener("click", () => runMacDemoAction("seed"));
macDemoUndo.addEventListener("click", () => runMacDemoAction("rollback", { repair_id: macDemoStatus.rollback_id }));
macDemoReset.addEventListener("click", () => runMacDemoAction("reset"));

function clearMacDemoPreview() {
  macDemoPreview = null;
  macDemoApproval.hidden = true;
  macDemoRepair.hidden = macDemoStatus?.state !== "off";
}

macDemoRepair.addEventListener("click", async () => {
  if (macDemoBusy) return;
  setMacDemoBusy(true);
  setStatus(macDemoFeedback, "Qwen is reviewing the test preference…");
  try {
    const preview = await macDemoRequest("preview", { model: modelPicker.value || null });
    macDemoPreview = preview;
    document.querySelector("#mac-demo-recommendation").textContent = preview.recommended
      ? "Qwen recommends this change." : "You can approve the built-in test repair.";
    renderDiagnosticDetails(document.querySelector("#mac-demo-approval-details"), {
      "Preference": `${preview.domain} / ${preview.key}`,
      "Change": `${preview.before} → ${preview.expected}`,
      "Undo": "Restore Off.",
      "Approval expires": `${preview.expires_in} seconds after review`,
    });
    macDemoRepair.hidden = true;
    macDemoApproval.hidden = false;
    setStatus(macDemoFeedback, "");
  } catch (error) {
    setStatus(macDemoFeedback, error.message, true);
  } finally {
    setMacDemoBusy(false);
    if (macDemoPreview) macDemoApprove.focus();
  }
});

macDemoApprove.addEventListener("click", () => {
  if (!macDemoPreview) return;
  const { recommended, approval } = macDemoPreview;
  void runMacDemoAction(recommended ? "auto-repair" : "execute", { approval });
});

macDemoCancel.addEventListener("click", async () => {
  if (macDemoBusy || !macDemoPreview) return;
  const { approval } = macDemoPreview;
  clearMacDemoPreview();
  setMacDemoBusy(true);
  try {
    await macDemoRequest("cancel", { approval });
    setStatus(macDemoFeedback, "Repair canceled.");
  } catch (error) {
    setStatus(macDemoFeedback, error.message, true);
  } finally {
    setMacDemoBusy(false);
    if (!macDemoRepair.hidden) macDemoRepair.focus();
  }
});
