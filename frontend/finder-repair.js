const finderRepairPanel = document.querySelector("#finder-extensions-repair");
const finderRepairStatus = finderRepairPanel.querySelector("#finder-repair-status");
const finderRepairIndicator = finderRepairPanel.querySelector("#finder-repair-indicator");
const finderRepairCheck = finderRepairPanel.querySelector("#finder-repair-check");
const finderRepairReview = finderRepairPanel.querySelector("#finder-repair-review");
const finderRepairUndo = finderRepairPanel.querySelector("#finder-repair-undo");
const finderRepairApproval = finderRepairPanel.querySelector("#finder-repair-approval");
const finderRepairApprove = finderRepairPanel.querySelector("#finder-repair-approve");
const finderRepairCancel = finderRepairPanel.querySelector("#finder-repair-cancel");
const finderRepairRecommendation = finderRepairPanel.querySelector("#finder-repair-recommendation");
const finderRepairRefreshHelp = finderRepairPanel.querySelector("#finder-repair-refresh-help");
const finderRepairValues = { off: "Off", on: "On", unset: "System default", unavailable: "Unavailable", unsupported: "macOS only" };
let finderRepairReading;
let finderRepairDecision;

function finderRepairRequest(action, body = {}) {
  return sendRequest(`/repairs/finder-extensions/${action}`, "application/json", JSON.stringify(body));
}

function closeFinderRepairApproval() {
  finderRepairDecision = null;
  finderRepairApproval.hidden = true;
}

async function readFinderRepair() {
  const response = await fetch("/repairs/finder-extensions/status", { cache: "no-store" });
  if (!response.ok) throw new Error("Couldn’t read the Finder preference in this app.");
  finderRepairReading = await response.json();
  const { state, can_repair: canRepair, rollback_id: rollbackId } = finderRepairReading;
  const label = state === "on" || state === "off" ? `${finderRepairValues[state]} (saved)` : finderRepairValues[state];
  setRepairIndicator(finderRepairIndicator, label, state === "on" ? "good" : "neutral");
  finderRepairReview.hidden = !canRepair;
  finderRepairUndo.hidden = !rollbackId;
  finderRepairRefreshHelp.hidden = state === "unsupported";
}

async function finderRepairTask(work) {
  if (finderRepairCheck.disabled) return;
  const controls = [finderRepairCheck, finderRepairReview, finderRepairUndo, finderRepairApprove, finderRepairCancel];
  for (const control of controls) control.disabled = true;
  try {
    await work();
  } catch (error) {
    setStatus(finderRepairStatus, error.message, true);
  } finally {
    for (const control of controls) control.disabled = false;
  }
}

function checkFinderRepair() {
  return finderRepairTask(async () => {
    closeFinderRepairApproval();
    setStatus(finderRepairStatus, "Reading the Finder preference…");
    await readFinderRepair();
    setStatus(finderRepairStatus, "");
  });
}

function showFinderRepairApproval(decision, title, from, to, recommendation, expiry) {
  finderRepairDecision = decision;
  finderRepairPanel.querySelector("#finder-repair-approval-title").textContent = title;
  finderRepairRecommendation.hidden = !recommendation;
  finderRepairRecommendation.textContent = recommendation || "";
  renderDiagnosticDetails(finderRepairPanel.querySelector("#finder-repair-preview"), {
    "Preference": "Show all filename extensions",
    "Current value": from,
    "New value": to,
    ...(expiry && { "Approval expires": `${expiry} seconds after review` }),
  });
  finderRepairApprove.textContent = decision.action === "rollback" ? "Approve undo" : "Approve change";
  finderRepairApproval.hidden = false;
  setStatus(finderRepairStatus, "");
}

finderRepairCheck.addEventListener("click", checkFinderRepair);
finderRepairReview.addEventListener("click", async () => {
  await finderRepairTask(async () => {
    closeFinderRepairApproval();
    setStatus(finderRepairStatus, "Reviewing the Finder preference with Qwen…");
    const preview = await finderRepairRequest("preview", { model: modelPicker.value || null });
    showFinderRepairApproval({ action: "execute", body: { approval: preview.approval } },
      "Approve showing filename extensions", preview.before, preview.expected,
      preview.model_status === "selected" ? "Qwen recommends this setting change." : "You can review and approve the built-in change.",
      preview.expires_in);
  });
  if (finderRepairDecision) finderRepairApprove.focus();
});

finderRepairUndo.addEventListener("click", () => {
  if (!finderRepairReading?.rollback_id) return;
  showFinderRepairApproval({ action: "rollback", body: { repair_id: finderRepairReading.rollback_id } },
    "Restore the previous Finder preference", "On", finderRepairReading.restore);
  finderRepairApprove.focus();
});

finderRepairApprove.addEventListener("click", () => finderRepairTask(async () => {
  if (!finderRepairDecision) return;
  const { action, body } = finderRepairDecision;
  closeFinderRepairApproval();
  setStatus(finderRepairStatus, "Applying the approved change and checking the stored value…");
  try {
    const result = await finderRepairRequest(action, { ...body, approved: true });
    const feedback = result.verified
      ? `Saved the Finder preference (${finderRepairValues[result.before]} → ${finderRepairValues[result.after]}). If Finder still shows the old value, relaunch it.`
      : "The expected value could not be confirmed in the stored Finder preference.";
    setStatus(finderRepairStatus, [feedback, result.audit_warning].filter(Boolean).join(" "),
      !result.verified || Boolean(result.audit_warning));
  } finally {
    await readFinderRepair();
  }
}));

finderRepairCancel.addEventListener("click", () => finderRepairTask(async () => {
  const approval = finderRepairDecision?.body.approval;
  closeFinderRepairApproval();
  if (approval) await finderRepairRequest("cancel", { approval });
  setStatus(finderRepairStatus, "Change canceled.");
}));
