const chatMode = document.querySelector("#chat-mode");
const voiceMode = document.querySelector("#voice-mode");
const chatPanel = document.querySelector("#chat");
const voicePanel = document.querySelector("#voice");
const diagnosticsMode = document.querySelector("#diagnostics-mode");
const diagnosticsPanel = document.querySelector("#diagnostics");
const dashboardMode = document.querySelector("#dashboard-mode");
const dashboardPanel = document.querySelector("#dashboard");
const historyMode = document.querySelector("#history-mode");
const historyPanel = document.querySelector("#history");
const resolutionMode = document.querySelector("#resolution-mode");
const resolutionPanel = document.querySelector("#resolution");
const resolutionGuided = document.querySelector("#resolution-guided");
const resolutionRepairs = document.querySelector("#resolution-repairs");
const resolutionGuidedMode = document.querySelector("#resolution-guided-mode");
const resolutionRepairsMode = document.querySelector("#resolution-repairs-mode");
const resolutionGuidePicker = document.querySelector("#resolution-guide-picker");
const resolutionGuideShortcuts = document.querySelector("#resolution-guide-shortcuts");
const resolutionGuideStatus = document.querySelector("#resolution-guide-status");
const resolutionGuideRetry = document.querySelector("#resolution-guide-retry");
const resolutionClassification = document.querySelector("#resolution-classification");
const resolutionDescription = document.querySelector("#resolution-description");
const resolutionClassify = document.querySelector("#resolution-classify");
const resolutionClarification = document.querySelector("#resolution-clarification");
const resolutionChoices = document.querySelector("#resolution-choices");
const resolutionRefine = document.querySelector("#resolution-refine");
const resolutionObservation = document.querySelector("#resolution-observation");
const resolutionRefineButton = document.querySelector("#resolution-refine-button");
const resolutionForm = document.querySelector("#resolution-form");
const resolutionWorkflow = document.querySelector("#resolution-workflow");
const resolutionSymptom = document.querySelector("#resolution-symptom");
const resolutionPort = document.querySelector("#resolution-port");
const resolutionOpenDiagnostics = document.querySelector("#resolution-open-diagnostics");
const resolutionDifferences = document.querySelector("#resolution-differences");
const resolutionProbe = document.querySelector("#resolution-probe");
const resolutionSiteIssue = document.querySelector("#resolution-site-issue");
const resolutionAffectedSite = document.querySelector("#resolution-affected-site");
const resolutionSiteResult = document.querySelector("#resolution-site-result");
const runResolution = document.querySelector("#run-resolution");
const verifyResolution = document.querySelector("#verify-resolution");
const resolutionStatus = document.querySelector("#resolution-status");
const resolutionResult = document.querySelector("#resolution-result");
const resolutionEvidence = document.querySelector("#resolution-evidence");
const resolutionVerification = document.querySelector("#resolution-verification");
const resolveDiagnostic = document.querySelector("#resolve-diagnostic");
const resolutionManual = document.querySelector("#resolution-manual");
const resolutionWorked = document.querySelector("#resolution-worked");
const resolutionStillFailing = document.querySelector("#resolution-still-failing");
const resolutionSaveOutcome = document.querySelector("#resolution-save-outcome");
const resolutionAttemptedStep = document.querySelector("#resolution-attempted-step");
const resolutionAttemptedStepField = document.querySelector("#resolution-attempted-step-field");
const resolutionHistory = document.querySelector("#resolution-history");
const resolutionWorkflows = new Map();
let resolutionCatalogRequest;
let resolutionBusy = false;
let resolutionSnapshot = null;
let resolutionCase = null;
let resolutionExperience = null;
const diagnosticForm = document.querySelector("#diagnostic-form");
const diagnosticPicker = document.querySelector("#diagnostic-check");
const diagnosticPortField = document.querySelector("#diagnostic-port-field");
const diagnosticPort = document.querySelector("#diagnostic-port");
const diagnosticInternetField = document.querySelector("#diagnostic-internet-field");
const diagnosticProbe = document.querySelector("#diagnostic-probe");
const diagnosticLocal = document.querySelector("#diagnostic-local");
const diagnosticLocalDetails = document.querySelector("#diagnostic-local-details");
const runDiagnostic = document.querySelector("#run-diagnostic");
const diagnosticStatus = document.querySelector("#diagnostic-status");
const diagnosticResult = document.querySelector("#diagnostic-result");
const explainDiagnostic = document.querySelector("#explain-diagnostic");
const diagnosticExplanation = document.querySelector("#diagnostic-explanation");
let diagnosticSnapshot = null;
let measuredDiagnostic = null;
const messages = document.querySelector("#messages");
const chatForm = document.querySelector("#chat-form");
const promptInput = document.querySelector("#prompt");
const sendButton = document.querySelector("#send");
const chatStatus = document.querySelector("#chat-status");
const pdfFile = document.querySelector("#pdf-file");
const uploadPdf = document.querySelector("#upload-pdf");
const askPdf = document.querySelector("#ask-pdf");
const pdfStatus = document.querySelector("#pdf-status");
const voiceStatus = document.querySelector("#voice-status");
const recordButton = document.querySelector("#record");
const voiceReview = document.querySelector("#voice-review");
const voiceTranscript = document.querySelector("#voice-transcript");
const sendTranscript = document.querySelector("#send-transcript");
const voiceResult = document.querySelector("#voice-result");
const playback = document.querySelector("#playback");
const voiceSampleRate = 16000;
const maxRecordingSeconds = 20;
let recording;
let playbackUrl;
let previousPdfQuestion = "";
let pdfRevision = 0;
let supportProduct = false;
let supportTopics = [];
let conversationRevision = 0;
const modelPicker = document.querySelector("#model");
const modelStatus = document.querySelector("#model-status");
const refreshModels = document.querySelector("#refresh-models");
const newConversation = document.querySelector("#new-conversation");
const summaryButton = document.querySelector("#summary-button");
const summaryPanel = document.querySelector("#chat-summary");
const stopAnswer = document.querySelector("#stop-answer");
const pdfScopeControl = document.querySelector("#pdf-scope-control");
const pdfPicker = document.querySelector("#pdf-scope");
const pdfScopeStatus = document.querySelector("#pdf-scope-status");
let activePdf = "";
let activeAnswer;
const knowledgeForm = document.querySelector("#knowledge-form");
const knowledgeStatus = document.querySelector("#knowledge-status");
const knowledgeFilter = document.querySelector("#knowledge-filter");
let indexedGuides = [];
let replacingGuide = "";
const approvalHeaders = { "X-Knowledge-Approval": "yes" };

function setStatus(element, text, isError = false) {
  element.textContent = text;
  element.dataset.state = isError ? "error" : "";
}

function selectMode(mode) {
  const showVoice = mode === "voice";
  chatMode.setAttribute("aria-pressed", String(mode === "chat"));
  voiceMode.setAttribute("aria-pressed", String(showVoice));
  dashboardMode.setAttribute("aria-pressed", String(mode === "dashboard"));
  historyMode.setAttribute("aria-pressed", String(mode === "history"));
  diagnosticsMode.setAttribute("aria-pressed", String(mode === "diagnostics"));
  resolutionMode.setAttribute("aria-pressed", String(mode === "resolution"));
  chatPanel.hidden = mode !== "chat";
  voicePanel.hidden = !showVoice;
  dashboardPanel.hidden = mode !== "dashboard";
  historyPanel.hidden = mode !== "history";
  diagnosticsPanel.hidden = mode !== "diagnostics";
  resolutionPanel.hidden = mode !== "resolution";
  syncDashboardPolling();

  if (!showVoice) {
    playback.pause();
    if (recording) {
      recording.discard = true;
      stopRecording(recording);
      setStatus(voiceStatus, "");
    }
  }
}

chatMode.addEventListener("click", () => selectMode("chat"));
voiceMode.addEventListener("click", () => selectMode("voice"));
dashboardMode.addEventListener("click", () => {
  selectMode("dashboard");
  void refreshDashboard();
});
historyMode.addEventListener("click", () => {
  selectMode("history");
  void refreshHistory();
});
diagnosticsMode.addEventListener("click", () => {
  selectMode("diagnostics");
  void loadDiagnosticChecks();
});

resolutionMode.addEventListener("click", () => {
  selectMode("resolution");
  if (!resolutionGuided.hidden) void loadResolutionWorkflows();
});

function selectResolutionView(view) {
  const showRepairs = view === "repairs";
  const openingRepairs = showRepairs && resolutionRepairs.hidden;
  resolutionGuidedMode.setAttribute("aria-pressed", String(!showRepairs));
  resolutionRepairsMode.setAttribute("aria-pressed", String(showRepairs));
  resolutionGuided.hidden = showRepairs;
  resolutionRepairs.hidden = !showRepairs;
  if (openingRepairs) {
    void loadDeveloperSetup();
  }
}

resolutionGuidedMode.addEventListener("click", () => {
  selectResolutionView("guided");
  void loadResolutionWorkflows();
});
resolutionRepairsMode.addEventListener("click", () => selectResolutionView("repairs"));
resolutionGuideRetry.addEventListener("click", () => void loadResolutionWorkflows());

document.querySelector("#additional-repairs").addEventListener("toggle", (event) => {
  if (!event.currentTarget.open) return;
  void loadRepairCoverage();
  void checkRepairAvailability();
  void checkFinderRepair();
});

function openHttpsProxyRepair() {
  selectMode("resolution");
  selectResolutionView("repairs");
  document.querySelector("#additional-repairs").open = true;
  const card = document.querySelector("#network-https-proxy-repair");
  const button = card.querySelector('[data-action="check"]');
  card.scrollIntoView({ block: "start" });
  button.focus({ preventScroll: true });
  button.click();
}

document.querySelector("#open-proxy-repair").addEventListener("click", openHttpsProxyRepair);
document.querySelector("#resolution-proxy-shortcut").addEventListener("click", openHttpsProxyRepair);

let diagnosticCatalogRequest;

async function loadDiagnosticChecks() {
  if (diagnosticPicker.options.length) return;
  if (diagnosticCatalogRequest) return diagnosticCatalogRequest;
  setStatus(diagnosticStatus, "Loading checks…");
  diagnosticCatalogRequest = (async () => {
    try {
      const response = await fetch("/diagnostics", { cache: "no-store" });
      if (!response.ok) throw new Error("Diagnostic checks could not be loaded.");
      const { checks } = await response.json();
      for (const { id, label } of [...checks, { id: "https-proxy", label: "Wi-Fi HTTPS proxy" }]) {
        const option = document.createElement("option");
        option.value = id;
        option.textContent = label;
        diagnosticPicker.append(option);
      }
      if (checks.some(({ id }) => id === "connectivity")) diagnosticPicker.value = "connectivity";
      diagnosticPicker.disabled = false;
      runDiagnostic.disabled = false;
      updateDiagnosticSelection();
    } catch (error) {
      setStatus(diagnosticStatus, error.message, true);
    }
  })();
  try {
    await diagnosticCatalogRequest;
  } finally {
    diagnosticCatalogRequest = null;
  }
}

function renderDiagnosticDetails(list, details) {
  list.replaceChildren();
  for (const [name, value] of Object.entries(details)) {
    const term = document.createElement("dt");
    term.textContent = name;
    const description = document.createElement("dd");
    description.textContent = typeof value === "boolean" ? (value ? "Yes" : "No") : String(value);
    list.append(term, description);
  }
}

function clearDiagnosticResult() {
  diagnosticResult.hidden = true;
  diagnosticLocal.open = false;
  diagnosticLocal.hidden = true;
  diagnosticLocalDetails.replaceChildren();
  document.querySelector("#diagnostic-probe-help").hidden = true;
  diagnosticExplanation.hidden = true;
  diagnosticSnapshot = null;
  measuredDiagnostic = null;
  explainDiagnostic.disabled = true;
  resolveDiagnostic.hidden = true;
  document.querySelector("#open-proxy-repair").hidden = true;
}

explainDiagnostic.addEventListener("click", async () => {
  if (!diagnosticSnapshot || explainDiagnostic.disabled) return;
  const snapshot = diagnosticSnapshot;
  explainDiagnostic.disabled = true;
  diagnosticExplanation.hidden = true;
  setStatus(diagnosticStatus, "Qwen is reviewing the result…");
  try {
    const result = await sendRequest("/diagnostics/explain", "application/json", JSON.stringify({
      snapshot, model: modelPicker.value || null,
    }));
    if (snapshot !== diagnosticSnapshot) return;
    document.querySelector("#diagnostic-interpretation").textContent = result.interpretation;
    document.querySelector("#diagnostic-cause-section").hidden = !result.possible_cause;
    document.querySelector("#diagnostic-cause").textContent = result.possible_cause || "";
    document.querySelector("#diagnostic-next-section").hidden = !result.next_check;
    document.querySelector("#diagnostic-next-check").textContent = result.next_check || "";
    diagnosticExplanation.hidden = false;
    setStatus(diagnosticStatus, "");
  } catch (error) {
    if (snapshot === diagnosticSnapshot) setStatus(diagnosticStatus, error.message, true);
  } finally {
    if (snapshot === diagnosticSnapshot) explainDiagnostic.disabled = false;
  }
});

function updateDiagnosticSelection() {
  const check = diagnosticPicker.value;
  diagnosticPortField.hidden = check !== "ports";
  diagnosticInternetField.hidden = !["connectivity", "https-proxy"].includes(check);
  document.querySelector("#diagnostic-probe-label").textContent = check === "https-proxy"
    ? "Test example.com through the manual HTTPS proxy"
    : "Test DNS lookup and HTTPS at example.com";
  const hint = document.querySelector("#diagnostic-scope-hint");
  hint.hidden = !["connectivity", "network", "dns", "https-proxy"].includes(check);
  hint.textContent = check === "connectivity"
    ? "Run the check, then expand Show local IP, MAC, gateway, and DNS addresses."
    : check === "https-proxy" ? "Checks the manual HTTPS proxy on the current Mac Wi-Fi service. Compare it with the saved baseline."
      : "For local IP, MAC, gateway, and DNS server addresses, choose Wi-Fi & Internet.";
  diagnosticProbe.checked = false;
  clearDiagnosticResult();
  setStatus(diagnosticStatus, "");
}

diagnosticPicker.addEventListener("change", updateDiagnosticSelection);

diagnosticForm.addEventListener("submit", (event) => {
  event.preventDefault();
  void runDiagnosticCheck();
});

function checkPresentation(check, status, details, port, stage = details["Check stage"]) {
  if (check === "database" && status !== "ok" && details["Index status"]) {
    return { label: details["Index status"], state: status, needsGuidance: true };
  }
  if (status === "attention") return { label: "Needs attention", state: status, needsGuidance: true };
  if (status === "unavailable") return { label: "Unavailable", state: status, needsGuidance: true };
  if (check === "https-proxy") {
    if (details["Manual HTTPS proxy"] === "Off") return { label: "Proxy off", state: "complete", needsGuidance: false };
    if (details["HTTPS through proxy"] !== "Passed") return { label: "Setting checked", state: "complete", needsGuidance: false };
  }
  const listener = check === "ports" && port ? details[`TCP ${port}`] : null;
  if (listener && details["Expected listener"]) {
    return { label: "Expected listener", state: "ok", needsGuidance: false };
  }
  if (listener && listener !== "No visible listener") {
    return { label: "Port in use", state: "attention", needsGuidance: true };
  }
  if (["hardware", "processes", "logs"].includes(check) || (check === "ports" && !listener)) {
    return { label: "Check complete", state: "complete", needsGuidance: false };
  }
  const label = check === "connectivity" && stage === "Local connection" ? "Healthy · local connection" : "Healthy";
  return { label, state: "ok", needsGuidance: false };
}

async function diagnoseHttpsProxy(probe) {
  const response = await fetch("/repairs/network/https-proxy/status", { cache: "no-store" });
  const setting = await response.json();
  if (!response.ok) throw new Error(setting.detail || "The manual HTTPS proxy setting could not be read.");
  const details = {
    "Wi-Fi service": setting.target,
    "Manual HTTPS proxy": setting.value,
    "Saved baseline": setting.baseline ?? "None for this service",
  };
  let summary = setting.can_repair ? "The current setting differs from the saved baseline." :
    setting.baseline ? "The current setting matches the saved baseline." : "No baseline is saved for this service.";
  let status = setting.can_repair ? "attention" : "ok";
  details["HTTPS through proxy"] = setting.proxy_on ? "Not requested" : "Skipped · manual proxy off";
  if (probe && setting.proxy_on) {
    const { reachable, hostname } = await sendRequest("/repairs/network/https-proxy/probe", "application/json", "{}");
    details["HTTPS through proxy"] = reachable ? "Passed" : "Failed";
    summary += reachable ? ` ${hostname} responded through the manual proxy.` :
      ` The manual proxy did not open ${hostname}.`;
    if (!reachable) status = "attention";
  }
  return { label: "Wi-Fi HTTPS proxy", finding: { details, status, summary } };
}

async function runDiagnosticCheck() {
  if (runDiagnostic.disabled) return;
  const request = { check: diagnosticPicker.value };
  if (request.check === "ports" && diagnosticPort.value !== "") {
    request.port = diagnosticPort.valueAsNumber;
  }
  if (["connectivity", "https-proxy"].includes(request.check) && diagnosticProbe.checked) {
    request.probe_internet = true;
  }
  diagnosticProbe.checked = false;
  runDiagnostic.disabled = true;
  diagnosticPicker.disabled = true;
  diagnosticPort.disabled = true;
  diagnosticProbe.disabled = true;
  clearDiagnosticResult();
  setStatus(diagnosticStatus, "Running check…");
  try {
    const { label, finding, snapshot, local_details: localDetails } = request.check === "https-proxy"
      ? await diagnoseHttpsProxy(request.probe_internet)
      : await sendRequest(
      "/diagnostics/run", "application/json", JSON.stringify(request),
    );
    const state = document.querySelector("#diagnostic-finding-state");
    document.querySelector("#diagnostic-result-title").textContent = label;
    const presentation = checkPresentation(request.check, finding.status, finding.details, request.port);
    state.dataset.state = presentation.state;
    state.textContent = presentation.label;
    document.querySelector("#diagnostic-summary").textContent = finding.summary;
    const measured = document.querySelector("#diagnostic-measured-at");
    const now = new Date();
    measured.dateTime = now.toISOString();
    measured.textContent = now.toLocaleTimeString();
    renderDiagnosticDetails(document.querySelector("#diagnostic-details"), finding.details);
    if (localDetails) {
      renderDiagnosticDetails(diagnosticLocalDetails, localDetails);
      diagnosticLocal.hidden = false;
    }
    document.querySelector("#diagnostic-probe-help").hidden =
      request.check !== "connectivity" || finding.details["DNS lookup"] !== "Not requested";
    diagnosticSnapshot = snapshot;
    measuredDiagnostic = request;
    explainDiagnostic.disabled = !snapshot;
    resolveDiagnostic.hidden = !snapshot || !presentation.needsGuidance;
    document.querySelector("#open-proxy-repair").hidden = request.check !== "https-proxy";
    diagnosticResult.hidden = false;
    recordDiagnosticHistory(label, finding.status, measured.dateTime);
    setStatus(diagnosticStatus, "");
  } catch (error) {
    setStatus(diagnosticStatus, error.message, true);
  } finally {
    runDiagnostic.disabled = false;
    diagnosticPicker.disabled = false;
    diagnosticPort.disabled = false;
    diagnosticProbe.disabled = false;
  }
}

resolveDiagnostic.addEventListener("click", async () => {
  if (!diagnosticSnapshot || resolveDiagnostic.hidden || resolutionBusy) return;
  const snapshot = diagnosticSnapshot;
  const { check, port } = measuredDiagnostic;
  selectMode("resolution");
  selectResolutionView("guided");
  await loadResolutionWorkflows();
  if (snapshot !== diagnosticSnapshot) return;
  resolutionWorkflow.value = check === "connectivity" ? "network" : `check:${check}`;
  if (!resolutionWorkflow.value) return;
  resolutionPort.value = port ?? "";
  updateResolutionFields();
  await requestResolution(snapshot);
});

resolutionOpenDiagnostics.addEventListener("click", async () => {
  const check = selectedMeasurement();
  if (!check || check === "slow-computer") return;
  selectMode("diagnostics");
  await loadDiagnosticChecks();
  if (measuredDiagnostic?.check === check &&
      (check !== "ports" || (measuredDiagnostic.port ?? "") === (resolutionPort.valueAsNumber || ""))) return;
  diagnosticPicker.value = check;
  diagnosticPort.value = resolutionPort.value;
  diagnosticPicker.dispatchEvent(new Event("change"));
});

resolutionForm.addEventListener("submit", (event) => {
  event.preventDefault();
  void requestResolution();
});

resolutionClassification.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (resolutionBusy) return;
  const description = resolutionDescription.value.trim();
  if (description.length < 3) {
    setStatus(resolutionStatus, "Describe the symptom in a few words.", true);
    return;
  }
  hideResolutionClarification();
  setResolutionBusy(true);
  setStatus(resolutionStatus, "Matching the reported issue…");
  try {
    const result = await sendRequest("/resolution/classify", "application/json", JSON.stringify({ description }));
    await loadResolutionWorkflows();
    if (result.selection) {
      selectResolutionSuggestion(result.selection);
    } else {
      document.querySelector("#resolution-question").textContent = result.question;
      resolutionChoices.replaceChildren(...result.choices.map((choice) => {
        const button = document.createElement("button");
        button.type = "button";
        button.className = "secondary";
        button.textContent = choice.label;
        button.addEventListener("click", () => selectResolutionSuggestion(choice));
        return button;
      }));
      resolutionClarification.hidden = false;
      setStatus(resolutionStatus, "");
    }
  } catch (error) {
    setStatus(resolutionStatus, error.message, true);
  } finally {
    setResolutionBusy(false);
  }
});

function hideResolutionClarification() {
  resolutionClarification.hidden = true;
  resolutionChoices.replaceChildren();
}

function selectResolutionSuggestion(choice) {
  const value = choice.check === "connectivity" ? "network" :
    choice.check ? `check:${choice.check}` : choice.workflow;
  if (!Array.from(resolutionWorkflow.options).some((option) => option.value === value)) {
    setStatus(resolutionStatus, "This issue could not be selected. Reopen Resolution to reload your options.", true);
    return;
  }
  resolutionWorkflow.value = value;
  resolutionPort.value = choice.port ?? "";
  hideResolutionClarification();
  clearResolution();
  updateResolutionFields();
  resolutionSiteIssue.checked = choice.site_issue === true;
  updateAffectedSiteFields();
  if (choice.symptom) resolutionSymptom.value = choice.symptom;
  setResolutionBusy(false);
  setStatus(resolutionStatus, `Selected ${choice.label}. ${runResolution.disabled ? "Choose a symptom to continue." : "Run the check or get the troubleshooting steps below."}`);
  (runResolution.disabled ? resolutionSymptom : runResolution).focus();
}

resolutionRefine.addEventListener("submit", (event) => {
  event.preventDefault();
  if (!resolutionCase || !resolutionObservation.value || resolutionBusy) return;
  void requestResolution(null, resolutionObservation.value);
});

function selectedMeasurement() {
  const choice = resolutionWorkflow.value;
  if (choice === "network") return "connectivity";
  return choice.startsWith("check:") ? choice.slice(6) : null;
}

async function loadResolutionWorkflows() {
  if (resolutionWorkflows.size) return;
  if (resolutionCatalogRequest) return resolutionCatalogRequest;
  resolutionGuideRetry.hidden = true;
  setStatus(resolutionGuideStatus, "Loading guided issues…");
  resolutionCatalogRequest = (async () => {
    try {
      const response = await fetch("/resolution/workflows", { cache: "no-store" });
      if (!response.ok) throw new Error(`Resolution catalog returned ${response.status}`);
      const { workflows, checks } = await response.json();
      const group = document.querySelector("#resolution-checks");
      for (const check of checks) {
        const option = document.createElement("option");
        option.value = `check:${check.id}`;
        option.textContent = check.label;
        group.append(option);
      }
      const guides = document.querySelector("#resolution-guides");
      for (const workflow of workflows) {
        resolutionWorkflows.set(workflow.id, workflow);
        const option = document.createElement("option");
        option.value = workflow.id;
        option.textContent = workflow.label;
        guides.append(option);

        const button = document.createElement("button");
        button.type = "button";
        button.className = "secondary";
        button.textContent = workflow.label;
        button.addEventListener("click", () => selectResolutionSuggestion({ workflow: workflow.id, label: workflow.label }));
        resolutionGuideShortcuts.append(button);
      }
      guides.hidden = !workflows.length;
      setStatus(resolutionGuideStatus, workflows.length ? "" : "No guided issues are available.");
    } catch {
      setStatus(resolutionGuideStatus, "Couldn’t load guided issues. Check that the local app is running, then retry.", true);
      resolutionGuideRetry.hidden = false;
    }
  })();
  try {
    await resolutionCatalogRequest;
  } finally {
    resolutionCatalogRequest = null;
  }
}

function updateAffectedSiteFields() {
  document.querySelector("#resolution-hostname-field").hidden = !resolutionSiteIssue.checked;
  resolutionAffectedSite.disabled = resolutionBusy || !resolutionSiteIssue.checked;
}

resolutionSiteIssue.addEventListener("change", updateAffectedSiteFields);

function updateResolutionFields() {
  const check = selectedMeasurement();
  const probe = check === "connectivity" || check === "dns";
  document.querySelector("#resolution-probe-field").hidden = !probe;
  document.querySelector("#resolution-probe-label").textContent = check === "dns"
    ? "Look up example.com" : "Test DNS and HTTPS at example.com";
  document.querySelector("#resolution-port-field").hidden = check !== "ports";
  document.querySelector("#resolution-affected-site-fields").hidden = check !== "connectivity";
  document.querySelector("#resolution-symptom-field").hidden = Boolean(check);
  resolutionSymptom.replaceChildren();
  if (!check) {
    const initial = document.createElement("option");
    initial.value = "";
    initial.textContent = "Choose a symptom";
    resolutionSymptom.append(initial);
    for (const symptom of resolutionWorkflows.get(resolutionWorkflow.value).symptoms) {
      const option = document.createElement("option");
      option.value = symptom.id;
      option.textContent = symptom.label;
      resolutionSymptom.append(option);
    }
    resolutionSymptom.value = "";
  }
  runResolution.textContent = check === "connectivity" ? "Run network check" :
    check ? "Run check" : "Get troubleshooting steps";
  verifyResolution.textContent = check === "connectivity" ? "Verify connection" : "Verify measurements";
  resolutionSiteIssue.checked = false;
  resolutionAffectedSite.value = "";
  updateAffectedSiteFields();
  setResolutionBusy(false);
}

function clearResolution() {
  resolutionProbe.checked = false;
  resolutionSnapshot = null;
  resolutionCase = null;
  resolutionExperience = null;
  resolutionResult.hidden = true;
  resolutionVerification.hidden = true;
  resolutionManual.hidden = true;
  verifyResolution.hidden = true;
  document.querySelector("#resolution-site-result-field").hidden = true;
}

resolutionWorkflow.addEventListener("change", () => {
  hideResolutionClarification();
  resolutionPort.value = "";
  clearResolution();
  updateResolutionFields();
  setStatus(resolutionStatus, "");
});

resolutionSymptom.addEventListener("change", () => {
  clearResolution();
  setResolutionBusy(false);
  setStatus(resolutionStatus, "");
});

resolutionPort.addEventListener("input", () => {
  clearResolution();
  setStatus(resolutionStatus, "");
});

function setResolutionBusy(busy) {
  resolutionBusy = busy;
  resolutionGuidePicker.disabled = busy;
  const check = selectedMeasurement();
  runResolution.disabled = busy || (!check && !resolutionSymptom.value);
  verifyResolution.disabled = busy;
  resolveDiagnostic.disabled = busy;
  resolutionWorkflow.disabled = busy;
  resolutionSymptom.disabled = busy || Boolean(check);
  resolutionProbe.disabled = busy || (check !== "connectivity" && check !== "dns");
  resolutionSiteIssue.disabled = busy || check !== "connectivity";
  resolutionSiteResult.disabled = busy || check !== "connectivity";
  updateAffectedSiteFields();
  resolutionPort.disabled = busy || check !== "ports";
  resolutionWorked.disabled = busy;
  resolutionStillFailing.disabled = busy;
  resolutionSaveOutcome.disabled = busy;
  resolutionAttemptedStep.disabled = busy;
  resolutionDescription.disabled = busy;
  resolutionClassify.disabled = busy;
  resolutionObservation.disabled = busy;
  resolutionRefineButton.disabled = busy;
}

function renderResolution(result, issue) {
  const { assessment, escalation } = result;
  const presentation = issue ? null :
    checkPresentation(result.check, assessment.status, assessment.evidence, result.port, assessment.stage);
  const steps = presentation && !presentation.needsGuidance ? [] : result.steps;
  document.querySelector("#resolution-stage").textContent = assessment.stage;
  const state = document.querySelector("#resolution-state");
  state.textContent = presentation?.label ?? assessment.confidence;
  state.dataset.state = presentation?.state ?? assessment.status;
  document.querySelector("#resolution-summary").textContent = assessment.summary;
  const cause = document.querySelector("#resolution-cause");
  cause.hidden = !assessment.possible_cause;
  cause.textContent = assessment.possible_cause || "";
  const hasDiagnostic = result.check && result.check !== "slow-computer";
  resolutionEvidence.hidden = !hasDiagnostic && !Object.keys(assessment.evidence).length;
  resolutionEvidence.open = false;
  document.querySelector("#resolution-evidence-label").textContent = issue ? "Evidence" : "What was measured";
  renderDiagnosticDetails(document.querySelector("#resolution-evidence-details"), assessment.evidence);

  document.querySelector("#resolution-steps").replaceChildren(...steps.map((step) => {
    const item = document.createElement("li");
    const title = document.createElement("strong");
    title.textContent = step.title;
    const instructions = document.createElement("p");
    instructions.textContent = step.instruction;
    item.append(title, instructions);
    if (step.source) {
      const source = document.createElement("a");
      source.textContent = step.source.title;
      source.href = step.source.url;
      source.target = "_blank";
      source.rel = "noopener noreferrer";
      item.append(source);
    }
    return item;
  }));
  document.querySelector("#resolution-steps-title").textContent =
    state.dataset.state === "attention" ? "Steps to try" : "Next steps";
  document.querySelector("#resolution-steps-section").hidden = !steps.length;
  const escalationText = document.querySelector("#resolution-escalation");
  escalationText.hidden = Boolean(issue) || !escalation;
  escalationText.textContent = escalation || "";
  resolutionOpenDiagnostics.hidden = !hasDiagnostic;
  resolutionSnapshot = result.snapshot || null;
  resolutionCase = issue;
  resolutionManual.hidden = !issue;
  showResolutionExperience(result.experience);
  document.querySelector("#resolution-manual-instruction").textContent = result.verification || "";
  verifyResolution.hidden = !resolutionSnapshot;
  document.querySelector("#resolution-site-result-field").hidden = !result.site_issue;
  resolutionSiteResult.value = "";
  renderResolutionFollowUp(result.follow_up);
  resolutionResult.hidden = false;
}

function showResolutionExperience(related) {
  resolutionExperience = related || null;
  resolutionSaveOutcome.checked = false;
  resolutionAttemptedStepField.hidden = true;
  document.querySelector("#resolution-feedback-options").hidden = !related;
  const initial = document.createElement("option");
  initial.value = "";
  initial.textContent = "Choose the step you tried";
  const options = (related?.options || []).map((step) => {
    const option = document.createElement("option");
    option.value = step.id;
    option.textContent = step.title;
    return option;
  });
  resolutionAttemptedStep.replaceChildren(initial, ...options);
  const note = document.querySelector("#resolution-experience-note");
  note.hidden = !related?.similar;
  if (related?.similar) {
    const summary = related.matching === 1 ? "1 saved case matches this guide."
      : related.matching + " saved cases match this guide.";
    note.textContent = related.reranked ? summary + " Their reported outcomes changed the step order."
      : related.matching ? summary : "Saved outcomes exist for this symptom with different observations.";
  }
}

resolutionSaveOutcome.addEventListener("change", () => {
  resolutionAttemptedStepField.hidden = !resolutionSaveOutcome.checked;
});

async function refreshResolutionHistory() {
  const status = document.querySelector("#resolution-history-status");
  const list = document.querySelector("#resolution-history-list");
  try {
    const response = await fetch("/resolution/experience", { cache: "no-store" });
    if (!response.ok) throw new Error("Saved case history could not be loaded.");
    const { cases } = await response.json();
    list.replaceChildren(...cases.map((row) => {
      const item = document.createElement("li");
      item.textContent = [row.title, row.outcome === "worked" ? "Worked" : "Still failing",
        new Date(row.recorded_at).toLocaleDateString()].join(" · ");
      return item;
    }));
    setStatus(status, cases.length ? "" : "No outcomes saved yet.");
  } catch (error) {
    setStatus(status, error.message, true);
  }
}

resolutionHistory.addEventListener("toggle", () => {
  if (resolutionHistory.open) void refreshResolutionHistory();
});

function renderResolutionFollowUp(followUp) {
  resolutionRefine.hidden = !followUp;
  resolutionObservation.replaceChildren();
  if (!followUp) return;
  document.querySelector("#resolution-observation-label").textContent = followUp.question;
  const empty = document.createElement("option");
  empty.value = "";
  empty.textContent = "Choose what you observed";
  resolutionObservation.append(empty);
  for (const choice of followUp.choices) {
    const option = document.createElement("option");
    option.value = choice.id;
    option.textContent = choice.label;
    resolutionObservation.append(option);
  }
  resolutionObservation.value = followUp.selected || "";
}

async function requestResolution(snapshot, observation) {
  if (runResolution.disabled) return;
  const check = selectedMeasurement();
  const issue = check ? null : { workflow: resolutionWorkflow.value, symptom: resolutionSymptom.value };
  if (!snapshot && check === "dns" && !resolutionProbe.checked) {
    setStatus(resolutionStatus, "Select Look up example.com to run this check.", true);
    resolutionProbe.focus();
    return;
  }
  const body = snapshot ? { snapshot } : issue ? { ...issue, observation } :
    { check, probe_internet: resolutionProbe.checked };
  if (!snapshot && check === "connectivity" && resolutionSiteIssue.checked) {
    body.site_issue = true;
    const site = resolutionAffectedSite.value.trim();
    if (site) body.affected_site = site;
  }
  if (!snapshot && check === "ports" && resolutionPort.value !== "") body.port = resolutionPort.valueAsNumber;
  if (observation) resolutionVerification.hidden = true;
  else clearResolution();
  setResolutionBusy(true);
  setStatus(resolutionStatus, snapshot || issue ? "Preparing troubleshooting steps…" : "Collecting measurements…");
  try {
    const path = check ? "/resolution/plan" : "/resolution/guide";
    const result = await sendRequest(path, "application/json", JSON.stringify(body));
    renderResolution(result, issue);
    setStatus(resolutionStatus, "");
  } catch (error) {
    setStatus(resolutionStatus, error.message, true);
  } finally {
    setResolutionBusy(false);
  }
}

resolutionWorked.addEventListener("click", () => reportResolutionOutcome("worked"));
resolutionStillFailing.addEventListener("click", () => reportResolutionOutcome("still-failing"));

async function reportResolutionOutcome(outcome) {
  if (!resolutionCase || resolutionBusy) return;
  const body = { ...resolutionCase, outcome };
  if (resolutionSaveOutcome.checked && resolutionExperience) {
    if (!resolutionAttemptedStep.value) {
      setStatus(resolutionStatus, "Choose the step you tried before saving the outcome.", true);
      resolutionAttemptedStep.focus();
      return;
    }
    body.save = true;
    body.case_token = resolutionExperience.token;
    body.step = resolutionAttemptedStep.value;
  }
  setResolutionBusy(true);
  setStatus(resolutionStatus, "Checking the reported result…");
  resolutionVerification.hidden = true;
  try {
    const result = await sendRequest(
      "/resolution/outcome", "application/json", JSON.stringify(body),
    );
    const title = document.querySelector("#resolution-verification-title");
    title.dataset.state = result.state;
    title.textContent = result.state === "reported_resolved" ? "Reported resolved" : "Still needs attention";
    document.querySelector("#resolution-verification-message").textContent =
      result.message + (result.saved ? " Outcome saved locally." : "");
    const escalation = result.escalation;
    resolutionDifferences.hidden = true;
    renderDiagnosticDetails(document.querySelector("#resolution-comparison"), escalation ? {
      "Issue": escalation.issue,
      "Symptom": escalation.symptom,
      "Outcome": escalation.outcome,
      "Next step": escalation.next_step,
    } : {});
    resolutionVerification.hidden = false;
    if (result.saved) {
      resolutionSaveOutcome.checked = false;
      resolutionAttemptedStepField.hidden = true;
      document.querySelector("#resolution-feedback-options").hidden = true;
      if (resolutionHistory.open) void refreshResolutionHistory();
    }
    setStatus(resolutionStatus, "");
  } catch (error) {
    setStatus(resolutionStatus, error.message, true);
  } finally {
    setResolutionBusy(false);
  }
}

verifyResolution.addEventListener("click", async () => {
  if (!resolutionSnapshot || verifyResolution.disabled) return;
  if (selectedMeasurement() === "dns" && !resolutionProbe.checked) {
    setStatus(resolutionStatus, "Select Look up example.com to repeat this check.", true);
    resolutionProbe.focus();
    return;
  }
  const body = { snapshot: resolutionSnapshot, probe_internet: resolutionProbe.checked };
  if (!document.querySelector("#resolution-site-result-field").hidden && resolutionSiteResult.value) {
    body.site_opened = resolutionSiteResult.value === "opened";
  }
  resolutionProbe.checked = false;
  setResolutionBusy(true);
  setStatus(resolutionStatus, "Collecting fresh measurements…");
  resolutionVerification.hidden = true;
  try {
    const result = await sendRequest("/resolution/verify", "application/json", JSON.stringify(body));
    renderResolution(result.latest, null);
    if (result.state === "reported_resolved") {
      resolutionSiteIssue.checked = false;
      resolutionAffectedSite.value = "";
      updateAffectedSiteFields();
    }
    const title = document.querySelector("#resolution-verification-title");
    title.dataset.state = result.state;
    title.textContent = {
      verified: "Internet probe verified",
      local_verified: "Local connection verified",
      needs_attention: "Still needs attention",
      inconclusive: "Verification incomplete",
      condition_cleared: "Previous condition cleared",
      checked_again: "Measurements repeated",
      reported_resolved: "Reported resolved",
    }[result.state];
    document.querySelector("#resolution-verification-message").textContent = result.message;
    renderDiagnosticDetails(document.querySelector("#resolution-comparison"), {
      "Before": result.before,
      "After": result.after,
    });
    renderMeasurementComparison(result.measurements);
    const escalation = document.querySelector("#resolution-escalation");
    escalation.hidden = result.state !== "needs_attention" && result.state !== "inconclusive";
    if (!escalation.hidden && !escalation.textContent) {
      escalation.textContent = "If the issue continues, contact IT support and share the check summary.";
    }
    resolutionVerification.hidden = false;
    setStatus(resolutionStatus, "");
  } catch (error) {
    setStatus(resolutionStatus, error.message, true);
  } finally {
    setResolutionBusy(false);
  }
});

function renderMeasurementComparison(measurements) {
  const rows = measurements.map(({ label, before, after }) => {
    const row = document.createElement("tr");
    row.dataset.changed = String(before !== after);
    const title = document.createElement("th");
    title.scope = "row";
    title.textContent = label;
    row.append(title, ...[before, after].map((value) => {
      const cell = document.createElement("td");
      cell.textContent = value === null ? "Unavailable" :
        typeof value === "boolean" ? (value ? "Yes" : "No") : String(value);
      return cell;
    }));
    return row;
  });
  document.querySelector("#resolution-differences-body").replaceChildren(...rows);
  resolutionDifferences.hidden = !rows.length;
}

async function checkConnection() {
  const connection = document.querySelector("#connection");
  try {
    const response = await fetch("/health", { cache: "no-store" });
    if (!response.ok) throw new Error();
    connection.textContent = "Backend connected";
    connection.dataset.state = "ready";
  } catch {
    connection.textContent = "Backend unavailable";
    connection.dataset.state = "";
  }
}

async function sendRequest(url, contentType, body, headers = {}) {
  const response = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": contentType, ...headers },
    body,
  });
  const result = await response.json();
  if (!response.ok) {
    throw new Error(typeof result.detail === "string" ? result.detail : "The request could not be completed.");
  }
  return result;
}

async function streamAnswer(body, conversation, signal) {
  const response = await fetch("/documents/ask/stream", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    signal,
  });
  if (!response.ok || !response.body) throw new Error("The request could not be completed.");
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let pending = "";
  let result;
  let draft;
  const previews = [];
  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      pending += value;
      const lines = pending.split("\n");
      pending = lines.pop();
      for (const line of lines) {
        if (!line) continue;
        const event = JSON.parse(line);
        if (event.error) throw new Error(event.error);
        if (conversation !== conversationRevision) continue;
        if (event.status) setStatus(chatStatus, event.status);
        if (event.part) previews.push(appendMessage("Assistant", event.part.reply, event.part.sources));
        if (event.delta) {
          if (!draft) {
            for (const preview of previews.splice(0)) preview.remove();
            draft = appendMessage("Assistant", "");
            previews.push(draft);
          }
          draft.querySelector("p").append(document.createTextNode(event.delta));
          messages.scrollTop = messages.scrollHeight;
        }
        if (event.result) result = event.result;
      }
    }
  } finally {
    for (const preview of previews) preview.remove();
    await reader.cancel();
  }
  if (conversation !== conversationRevision) return null;
  if (!result) throw new Error("IT Support did not return a verified response.");
  return result;
}

function renderSources(container, sources = []) {
  const list = document.createElement("ul");
  list.className = "citations";
  for (const { filename, page, section, url } of sources) {
    const item = document.createElement("li");
    const label = `${filename}, ${section || `page ${page}`}`;
    if (url?.startsWith("https://")) {
      const link = document.createElement("a");
      link.href = url;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      link.textContent = label;
      item.append(link);
    } else {
      item.textContent = label;
    }
    list.append(item);
  }
  if (sources.length) container.append(list);
}

function appendMessage(speaker, text, sources) {
  document.querySelector("#welcome").hidden = true;
  const message = document.createElement("div");
  message.className = "message";
  message.dataset.speaker = speaker;
  const name = document.createElement("strong");
  name.textContent = speaker;
  const content = document.createElement("p");
  content.textContent = text;
  message.append(name, content);
  renderSources(message, sources);
  messages.append(message);
  messages.scrollTop = messages.scrollHeight;
  return message;
}

let collectionMode = false;

function showDocument(payload) {
  const document = payload.document;
  collectionMode = Boolean(payload.collection);
  const firstSupportLoad = !supportProduct && payload.support_product;
  supportProduct = Boolean(payload.support_product);
  if (firstSupportLoad) {
    window.document.title = "IT Support";
    window.document.querySelector("#brand-name").textContent = "IT Support";
    window.document.querySelector("#chat-title").textContent = "What IT issue can I help with?";
    window.document.querySelector("#welcome-text").textContent = "Ask about VPN, Wi-Fi, passwords, printers, or software.";
  }
  diagnosticsMode.hidden = !supportProduct;
  resolutionMode.hidden = !supportProduct;
  dashboardMode.hidden = !supportProduct;
  historyMode.hidden = !supportProduct;
  refreshModels.hidden = !supportProduct;
  newConversation.hidden = !supportProduct;
  summaryButton.hidden = !supportProduct || Boolean(activePdf);
  pdfScopeControl.hidden = !supportProduct;
  window.document.querySelector("#knowledge-catalog").hidden = !supportProduct;
  window.document.querySelector("#knowledge").hidden = !supportProduct;
  window.document.querySelector("#ask-document-choice").hidden = supportProduct;
  window.document.querySelector("#ask-document-label").textContent = collectionMode ? "Ask IT Support guides" : "Ask this PDF";
  previousPdfQuestion = "";
  pdfRevision += 1;
  askPdf.disabled = !document;
  if (supportProduct || !document) askPdf.checked = Boolean(supportProduct && document);
  pdfFile.accept = collectionMode ? ".pdf,.docx,.txt,.md,.markdown" : ".pdf,application/pdf";
  uploadPdf.textContent = collectionMode ? "Add guide" : document ? "Replace PDF" : "Upload PDF";
  if (collectionMode) {
    setStatus(pdfStatus, `${payload.documents.length} indexed sources`);
    if (supportProduct) {
      showKnowledge(payload.documents);
      showPdfChoices(payload.documents);
    }
  } else {
    setStatus(pdfStatus, document ? `${document.filename} · ${document.pages} indexed pages` : "");
  }
}

const modelPreferenceKey = "it-support.model";

async function loadModels() {
  if (refreshModels.disabled) return;
  refreshModels.disabled = true;
  try {
    const response = await fetch("/models", { cache: "no-store" });
    if (!response.ok) throw new Error();
    const { models, default: preferred, backup } = await response.json();
    const available = new Set(models);
    const automatic = [preferred, backup].find((value) => available.has(value));
    const [automaticOption, ...choices] = modelPicker.options;
    for (const option of choices) {
      option.disabled = !available.has(option.value);
      option.text = option.text.replace(/ \(unavailable\)$/, "");
      if (option.disabled) option.text += " (unavailable)";
    }
    const activeChoice = choices.find((option) => option.value === automatic);
    automaticOption.text = activeChoice ? `Automatic (${activeChoice.text})` : "Automatic";
    let saved = modelPicker.value;
    try { saved = window.localStorage.getItem(modelPreferenceKey) ?? saved; } catch {}
    const savedChoice = choices.find((option) => option.value === saved);
    modelPicker.value = savedChoice && !savedChoice.disabled ? saved : "";
    if (!available.size) {
      setStatus(modelStatus, "Local Qwen models unavailable.", true);
    } else if (savedChoice?.disabled) {
      setStatus(modelStatus, "Saved model unavailable. Using Automatic.", true);
    } else {
      setStatus(modelStatus, "");
    }
  } catch {
    setStatus(modelStatus, "Model status unavailable.", true);
  } finally {
    refreshModels.disabled = false;
  }
}

modelPicker.addEventListener("change", () => {
  try {
    window.localStorage.setItem(modelPreferenceKey, modelPicker.value);
    setStatus(modelStatus, "Model choice saved for this browser.");
  } catch {
    setStatus(modelStatus, "Model selected for this tab.");
  }
});
refreshModels.addEventListener("click", loadModels);

function showPdfChoices(guides) {
  pdfPicker.replaceChildren();
  const all = document.createElement("option");
  all.value = "";
  all.textContent = "All guides";
  pdfPicker.append(all);

  const pdfs = guides.filter(({ filename }) => filename.toLowerCase().endsWith(".pdf"));
  for (const { filename } of pdfs) {
    const option = document.createElement("option");
    option.value = filename;
    option.textContent = filename;
    pdfPicker.append(option);
  }
  const missing = activePdf && !pdfs.some(({ filename }) => filename === activePdf);
  if (missing) {
    const option = document.createElement("option");
    option.value = activePdf;
    option.textContent = activePdf + " (unavailable)";
    option.disabled = true;
    pdfPicker.append(option);
  }
  pdfPicker.value = activePdf;
  setStatus(pdfScopeStatus, missing ? "Selected PDF unavailable." : "", Boolean(missing));
}

function showKnowledge(guides) {
  indexedGuides = guides;
  renderKnowledge();
}

function renderKnowledge() {
  const list = document.querySelector("#knowledge-list");
  list.replaceChildren();
  const query = knowledgeFilter.value.trim().toLowerCase();
  const guides = indexedGuides.filter(({ filename, url }) => `${filename} ${url || ""}`.toLowerCase().includes(query));
  setStatus(document.querySelector("#knowledge-filter-status"), !indexedGuides.length ? "No guides indexed yet." :
    !guides.length ? "No guides match this filter." : query ? `${guides.length} of ${indexedGuides.length} sources` : "");
  for (const guide of guides) {
    const row = document.createElement("li");
    const name = document.createElement("span");
    name.textContent = guide.filename;
    const actions = document.createElement("div");
    actions.className = "knowledge-actions";
    if (guide.filename.toLowerCase().endsWith(".pdf")) {
      const ask = document.createElement("button");
      ask.type = "button";
      ask.className = "secondary";
      ask.textContent = "Ask";
      ask.setAttribute("aria-label", `Ask only ${guide.filename}`);
      ask.addEventListener("click", async () => {
        if (pdfPicker.disabled) return;
        selectMode("chat");
        if (activePdf !== guide.filename) {
          pdfPicker.value = guide.filename;
          await selectPdfScope();
        }
        promptInput.focus();
      });
      actions.append(ask);
    }
    const update = document.createElement("button");
    update.className = "secondary";
    update.type = "button";
    update.textContent = "Update";
    update.setAttribute("aria-label", `Update ${guide.filename}`);
    update.addEventListener("click", () => {
      if (uploadPdf.disabled) return;
      const note = /^(?:Note|Website) - (.+)\.md$/.exec(guide.filename);
      if (note) {
        document.querySelector("#knowledge").open = true;
        document.querySelector("#knowledge-title").value = note[1];
        document.querySelector("#knowledge-url").value = guide.url || "";
        const text = document.querySelector("#knowledge-text");
        text.value = "";
        text.focus();
        setStatus(knowledgeStatus, "Enter the replacement content, then approve it to reindex this source.");
        return;
      }
      replacingGuide = guide.filename;
      pdfFile.click();
    });
    const remove = document.createElement("button");
    remove.className = "secondary";
    remove.type = "button";
    remove.textContent = "Remove";
    remove.setAttribute("aria-label", `Remove ${guide.filename}`);
    remove.addEventListener("click", async () => {
      if (!window.confirm(`Remove ${guide.filename} from the searchable index?`)) return;
      remove.disabled = true;
      try {
        const query = new URLSearchParams({ filename: guide.filename });
        const response = await fetch(`/documents?${query}`, { method: "DELETE" });
        const result = await response.json();
        if (!response.ok) throw new Error(result.detail);
        showDocument(result);
        setStatus(pdfStatus, `Removed ${guide.filename} from the index.`);
      } catch (error) {
        setStatus(pdfStatus, error.message, true);
        remove.disabled = false;
      }
    });
    actions.append(update, remove);
    row.append(name, actions);
    list.append(row);
  }
}

knowledgeFilter.addEventListener("input", renderKnowledge);

knowledgeForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const title = document.querySelector("#knowledge-title").value.trim();
  const text = document.querySelector("#knowledge-text").value.trim();
  const url = document.querySelector("#knowledge-url").value.trim();
  const save = knowledgeForm.querySelector("button");
  save.disabled = true;
  try {
    setStatus(knowledgeStatus, url && !text ? "Importing approved page…" : "Saving approved knowledge…");
    const result = await sendRequest("/documents/notes", "application/json",
      JSON.stringify({ title, text: text || null, url: url || null }), approvalHeaders);
    showDocument(result);
    knowledgeForm.reset();
    setStatus(knowledgeStatus, "Approved knowledge saved.");
  } catch (error) {
    setStatus(knowledgeStatus, error.message, true);
  } finally {
    save.disabled = false;
  }
});

function supportQuestion(prompt) {
  return {
    prompt,
    model: modelPicker.value || null,
    previous_question: activePdf ? null : supportTopics.join("\n") || null,
    pdf_filename: activePdf || null,
  };
}

function rememberTopic(prompt, result, revision, conversation) {
  if (!result.sources?.length || revision !== pdfRevision || conversation !== conversationRevision) return;
  const topic = prompt.replace(/\s+/g, " ").slice(0, 160);
  supportTopics = [topic, ...supportTopics.filter((item) => item !== topic)].slice(0, 3);
}

function closeSummary() {
  summaryPanel.hidden = true;
  summaryButton.setAttribute("aria-expanded", "false");
}

summaryButton.addEventListener("click", async () => {
  if (!summaryPanel.hidden) {
    closeSummary();
    return;
  }
  const revision = conversationRevision;
  summaryButton.disabled = true;
  try {
    const response = await fetch("/conversations/current/summary", { cache: "no-store" });
    if (!response.ok) throw new Error("Conversation summary is unavailable.");
    const result = await response.json();
    if (revision !== conversationRevision) return;
    summaryPanel.textContent = result.summary;
    summaryPanel.hidden = false;
    summaryButton.setAttribute("aria-expanded", "true");
  } catch (error) {
    setStatus(chatStatus, error.message, true);
  } finally {
    summaryButton.disabled = false;
  }
});

stopAnswer.addEventListener("click", () => activeAnswer?.abort());

function clearConversationView() {
  conversationRevision += 1;
  supportTopics = [];
  previousPdfQuestion = "";
  setStatus(chatStatus, "");
  setStatus(voiceStatus, "");
  messages.querySelectorAll(".message").forEach((message) => message.remove());
  document.querySelector("#welcome").hidden = false;
  closeSummary();
  voiceResult.hidden = true;
  playback.pause();
}

pdfPicker.addEventListener("change", selectPdfScope);

async function selectPdfScope() {
  activePdf = pdfPicker.value;
  summaryButton.hidden = Boolean(activePdf);
  setStatus(pdfScopeStatus, "");
  clearConversationView();
  pdfPicker.disabled = true;
  sendButton.disabled = true;
  try {
    await restoreConversation();
  } catch (error) {
    setStatus(chatStatus, error.message, true);
  } finally {
    pdfPicker.disabled = false;
    sendButton.disabled = false;
  }
}

newConversation.addEventListener("click", async () => {
  newConversation.disabled = true;
  try {
    activeAnswer?.abort();
    await sendRequest("/conversations/new", "application/json", "{}");
    clearConversationView();
    promptInput.value = "";
    voiceTranscript.value = "";
    if (recording) {
      recording.discard = true;
      stopRecording(recording);
    }
    voiceReview.hidden = true;
  } catch (error) {
    setStatus(chatStatus, error.message, true);
  } finally {
    newConversation.disabled = false;
  }
});

async function restoreConversation() {
  const revision = conversationRevision;
  const query = activePdf ? `?${new URLSearchParams({ pdf_filename: activePdf })}` : "";
  const response = await fetch(`/conversations/current${query}`, { cache: "no-store" });
  if (!response.ok) throw new Error("Saved conversation could not be loaded.");
  const { turns } = await response.json();
  if (revision !== conversationRevision) return;
  for (const turn of turns) {
    appendMessage("You", turn.prompt);
    appendMessage("Assistant", turn.reply, turn.sources);
    rememberTopic(turn.prompt, turn, pdfRevision, conversationRevision);
  }
}

uploadPdf.addEventListener("click", () => {
  replacingGuide = "";
  pdfFile.click();
});
pdfFile.addEventListener("cancel", () => { replacingGuide = ""; });
pdfFile.addEventListener("change", async () => {
  const file = pdfFile.files[0];
  const replacing = replacingGuide;
  replacingGuide = "";
  if (!file) return;
  const filename = replacing || file.name;
  if (replacing && !file.name.toLowerCase().endsWith(replacing.slice(replacing.lastIndexOf(".")).toLowerCase())) {
    setStatus(pdfStatus, "Choose a replacement in the same file format.", true);
    pdfFile.value = "";
    return;
  }
  const existing = indexedGuides.some((guide) => guide.filename === filename);
  const approval = existing ? `Replace ${filename} with this file in the searchable index?` :
    `Approve ${filename} for the searchable IT Support collection?`;
  if (supportProduct && !window.confirm(approval)) {
    pdfFile.value = "";
    return;
  }

  uploadPdf.disabled = true;
  setStatus(pdfStatus, collectionMode ? "Indexing guide…" : "Indexing PDF…");
  try {
    const query = new URLSearchParams({ filename });
    const result = await sendRequest(`/documents?${query}`, file.type || "application/octet-stream", file,
      supportProduct ? approvalHeaders : {});
    showDocument(result);
    if (existing) setStatus(pdfStatus, `Updated ${filename}.`);
    askPdf.checked = true;
  } catch (error) {
    setStatus(pdfStatus, error.message, true);
  } finally {
    pdfFile.value = "";
    uploadPdf.disabled = false;
  }
});

async function loadDocument() {
  try {
    const response = await fetch("/documents", { cache: "no-store" });
    if (!response.ok) throw new Error();
    showDocument(await response.json());
    if (supportProduct) await restoreConversation();
  } catch (error) {
    setStatus(pdfStatus, error.message || "Guide status unavailable.", true);
  } finally {
    uploadPdf.disabled = false;
    sendButton.disabled = false;
    pdfPicker.disabled = false;
  }
}

chatForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const prompt = promptInput.value.trim();
  if (!prompt || sendButton.disabled || (supportProduct && (pdfPicker.disabled || newConversation.disabled))) return;

  sendButton.disabled = true;
  pdfPicker.disabled = supportProduct;
  promptInput.value = "";
  appendMessage("You", prompt);
  setStatus(chatStatus, "Waiting for a reply…");
  const conversation = conversationRevision;
  try {
    const documentMode = askPdf.checked;
    const revision = pdfRevision;
    if (supportProduct) {
      activeAnswer = new AbortController();
      stopAnswer.hidden = false;
      closeSummary();
      const result = await streamAnswer(supportQuestion(prompt), conversation, activeAnswer.signal);
      if (conversation !== conversationRevision) return;
      rememberTopic(prompt, result, revision, conversation);
      appendMessage("Assistant", result.reply, result.sources);
      setStatus(chatStatus, "");
      return;
    }
    const endpoint = documentMode ? "/documents/ask" : "/chat";
    const body = documentMode
      ? { prompt, model: modelPicker.value || null, previous_question: previousPdfQuestion || null }
      : { prompt, model: modelPicker.value || null };
    const result = await sendRequest(endpoint, "application/json", JSON.stringify(body));
    if (documentMode && result.sources?.length && pdfRevision === revision) previousPdfQuestion = prompt;
    appendMessage("Assistant", result.reply, result.sources);
    setStatus(chatStatus, "");
  } catch (error) {
    if (conversation !== conversationRevision) return;
    if (!promptInput.value) promptInput.value = prompt;
    setStatus(chatStatus, error.name === "AbortError" ? "Response stopped." : error.message, error.name !== "AbortError");
  } finally {
    activeAnswer = undefined;
    stopAnswer.hidden = true;
    sendButton.disabled = false;
    pdfPicker.disabled = false;
  }
});

promptInput.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    chatForm.requestSubmit();
  }
});

function stopRecording(session) {
  clearTimeout(session.limit);
  if (session.recorder.state !== "inactive") session.recorder.stop();
  session.stream.getTracks().forEach((track) => track.stop());
  recordButton.disabled = true;
}

function resetRecordButton() {
  recordButton.disabled = false;
  recordButton.textContent = "Start recording";
  recordButton.dataset.state = "";
  sendTranscript.disabled = false;
}

function encodeWav(samples) {
  const data = new ArrayBuffer(44 + samples.length * 2);
  const view = new DataView(data);
  const writeText = (offset, value) => {
    for (let index = 0; index < value.length; index += 1) {
      view.setUint8(offset + index, value.charCodeAt(index));
    }
  };

  writeText(0, "RIFF");
  view.setUint32(4, data.byteLength - 8, true);
  writeText(8, "WAVE");
  writeText(12, "fmt ");
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true);
  view.setUint16(22, 1, true);
  view.setUint32(24, voiceSampleRate, true);
  view.setUint32(28, voiceSampleRate * 2, true);
  view.setUint16(32, 2, true);
  view.setUint16(34, 16, true);
  writeText(36, "data");
  view.setUint32(40, samples.length * 2, true);

  for (let index = 0; index < samples.length; index += 1) {
    const sample = Math.max(-1, Math.min(1, samples[index]));
    view.setInt16(44 + index * 2, sample * (sample < 0 ? 32768 : 32767), true);
  }
  return data;
}

async function convertRecording(blob) {
  const decoder = new AudioContext({ sampleRate: voiceSampleRate });
  try {
    const decoded = await decoder.decodeAudioData(await blob.arrayBuffer());
    const frames = Math.min(
      Math.ceil(decoded.duration * voiceSampleRate),
      maxRecordingSeconds * voiceSampleRate,
    );
    const resampler = new OfflineAudioContext(1, frames, voiceSampleRate);
    const source = resampler.createBufferSource();
    source.buffer = decoded;
    source.connect(resampler.destination);
    source.start();
    const mono = await resampler.startRendering();
    return encodeWav(mono.getChannelData(0));
  } finally {
    await decoder.close();
  }
}

async function finishRecording(session) {
  if (recording === session) recording = undefined;
  if (session.discard) {
    resetRecordButton();
    return;
  }

  recordButton.disabled = true;
  recordButton.textContent = "Processing…";
  recordButton.dataset.state = "";
  setStatus(voiceStatus, "Transcribing…");
  try {
    const clip = new Blob(session.chunks, { type: session.recorder.mimeType });
    if (!clip.size) throw new Error("No audio was recorded. Try again.");
    const wav = await convertRecording(clip);
    const result = await sendRequest("/voice/transcribe", "audio/wav", wav);
    voiceResult.hidden = true;
    voiceTranscript.value = result.transcript;
    voiceReview.hidden = false;
    if (!voicePanel.hidden) voiceTranscript.focus();
    setStatus(voiceStatus, "");
  } catch (error) {
    setStatus(voiceStatus, error.message, true);
  } finally {
    resetRecordButton();
  }
}

voiceReview.addEventListener("submit", async (event) => {
  event.preventDefault();
  const prompt = voiceTranscript.value.trim();
  if (!prompt || sendTranscript.disabled || (supportProduct && (pdfPicker.disabled || newConversation.disabled))) return;

  sendTranscript.disabled = true;
  pdfPicker.disabled = supportProduct;
  recordButton.disabled = true;
  setStatus(voiceStatus, "Preparing a spoken reply…");
  try {
    const revision = pdfRevision;
    const conversation = conversationRevision;
    const body = supportProduct ? supportQuestion(prompt) : { prompt, model: modelPicker.value || null };
    const result = await sendRequest("/voice/reply", "application/json", JSON.stringify(body));
    if (conversation !== conversationRevision) return;
    if (supportProduct) rememberTopic(prompt, result, revision, conversation);
    document.querySelector("#transcript").textContent = prompt;
    document.querySelector("#voice-reply").textContent = result.reply;
    const sources = document.querySelector("#voice-sources");
    sources.replaceChildren();
    renderSources(sources, result.sources);
    if (playbackUrl) URL.revokeObjectURL(playbackUrl);
    playback.hidden = !result.audio;
    if (result.audio) {
      const audioBytes = Uint8Array.from(atob(result.audio), (byte) => byte.charCodeAt(0));
      playbackUrl = URL.createObjectURL(new Blob([audioBytes], { type: "audio/wav" }));
      playback.src = playbackUrl;
    } else {
      playbackUrl = undefined;
      playback.removeAttribute("src");
    }
    voiceReview.hidden = true;
    voiceResult.hidden = false;
    setStatus(voiceStatus, result.audio_error || "", Boolean(result.audio_error));
    if (result.audio && !voicePanel.hidden) {
      playback.play().catch(() => setStatus(voiceStatus, "Press Play to hear the reply."));
    }
  } catch (error) {
    setStatus(voiceStatus, error.message, true);
  } finally {
    pdfPicker.disabled = false;
    resetRecordButton();
  }
});

recordButton.addEventListener("click", async () => {
  if (recording) {
    stopRecording(recording);
    return;
  }

  if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) {
    setStatus(voiceStatus, "Microphone recording is unavailable in this browser. Open the local page in a browser that supports recording.", true);
    return;
  }

  recordButton.disabled = true;
  sendTranscript.disabled = true;
  setStatus(voiceStatus, "Waiting for microphone access…");
  let stream;
  try {
    stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    if (voicePanel.hidden) {
      stream.getTracks().forEach((track) => track.stop());
      setStatus(voiceStatus, "");
      resetRecordButton();
      return;
    }

    playback.pause();
    const recorder = new MediaRecorder(stream);
    const session = { recorder, stream, chunks: [], discard: false };
    recorder.addEventListener("dataavailable", (event) => {
      if (event.data.size) session.chunks.push(event.data);
    });
    recorder.addEventListener("stop", () => {
      clearTimeout(session.limit);
      stream.getTracks().forEach((track) => track.stop());
      void finishRecording(session);
    }, { once: true });
    recorder.addEventListener("error", () => {
      session.discard = true;
      stopRecording(session);
      setStatus(voiceStatus, "The recording stopped unexpectedly. Try again.", true);
    }, { once: true });
    recorder.start();
    recording = session;
    session.limit = setTimeout(() => stopRecording(session), maxRecordingSeconds * 1000);
    recordButton.disabled = false;
    recordButton.textContent = "Stop recording";
    recordButton.dataset.state = "recording";
    setStatus(voiceStatus, "Recording. Stop when you’ve finished speaking.");
  } catch (error) {
    stream?.getTracks().forEach((track) => track.stop());
    setStatus(
      voiceStatus,
      error.name === "NotAllowedError" ? "Allow microphone access in your browser and try again." : error.message,
      true,
    );
    resetRecordButton();
  }
});

checkConnection();
loadModels();
loadDocument();
