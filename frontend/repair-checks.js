const repairCoverageFields = document.querySelector("#repair-coverage-fields");
const repairCoverageFeedback = document.querySelector("#repair-coverage-feedback");
const coverageLabels = { live: "Live check and guidance", setting: "Approved settings repair", guided: "Guided troubleshooting", diagnostic: "Diagnostic guidance" };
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
        link.textContent = field.level === "setting" ? "Open setting" : "Open live check";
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

const liveCheckTemplate = document.querySelector("#repair-live-check-template");
const liveCheckContainer = document.querySelector("#repair-live-checks");

for (const [check, label, description] of [
  ["ports", "TCP port usage", "Enter the port your app needs to see whether a process is already listening."],
  ["python", "Python dependencies", "Compare the environment running IT Support with its declared requirements."],
  ["database", "SQLite knowledge index", "Check whether the active index opens and passes a read-only integrity check."],
]) {
  const card = liveCheckTemplate.content.firstElementChild.cloneNode(true);
  card.id = `${check}-live-check`;
  card.querySelector("h2").textContent = label;
  card.querySelector(".live-check-description").textContent = description;
  liveCheckContainer.append(card);

  const form = card.querySelector("form");
  const port = card.querySelector(".live-check-port");
  const status = card.querySelector(".status");
  const indicator = card.querySelector(".repair-indicator");
  const details = card.querySelector("dl");
  const run = form.querySelector('button[type="submit"]');
  const guide = form.querySelector(".live-check-guidance");
  const alternative = form.querySelector(".live-check-alternative");
  const versions = card.querySelector(".live-check-versions");
  let snapshot;
  let suggestedPort;

  function resetReading() {
    snapshot = null;
    suggestedPort = null;
    guide.hidden = alternative.hidden = versions.hidden = true;
    details.replaceChildren();
  }

  function renderVersions(reading) {
    const rows = Object.keys(reading).filter(key => key.startsWith("Required · ")).map((key) => {
      const name = key.slice("Required · ".length);
      const row = document.createElement("tr");
      for (const value of [name, reading[key], reading[`Installed · ${name}`]]) {
        const cell = document.createElement("td");
        cell.textContent = value;
        row.append(cell);
      }
      return row;
    });
    versions.querySelector("tbody").replaceChildren(...rows);
    versions.hidden = rows.length === 0;
  }

  card.querySelector(".live-check-port-field").hidden = check !== "ports";
  port.disabled = check !== "ports";
  port.required = check === "ports";
  port.addEventListener("input", () => {
    resetReading();
    setRepairIndicator(indicator, "Check needed", "neutral");
    setStatus(status, "");
  });

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (run.disabled) return;
    run.disabled = true;
    if (check === "ports") port.disabled = true;
    resetReading();
    setStatus(status, "Checking the current system…");
    setRepairIndicator(indicator, "Checking…", "neutral");
    const body = { check };
    if (check === "ports") body.port = port.valueAsNumber;
    try {
      const result = await sendRequest("/diagnostics/run", "application/json", JSON.stringify(body));
      const reading = result.finding;
      const view = checkPresentation(check, reading.status, reading.details, body.port);
      setRepairIndicator(indicator, view.label,
        view.state === "ok" ? "good" : view.needsGuidance ? "attention" : "neutral");
      setStatus(status, reading.summary);
      renderDiagnosticDetails(details, check === "python" ? Object.fromEntries(
        Object.entries(reading.details).filter(([key]) => !/^(Required|Installed) · /.test(key)),
      ) : reading.details);
      if (check === "python") renderVersions(reading.details);
      suggestedPort = reading.details["Suggested IPv4 loopback port"];
      if (Number.isInteger(suggestedPort)) {
        alternative.textContent = `Recheck port ${suggestedPort}`;
        alternative.hidden = false;
      }
      snapshot = result.snapshot;
      guide.hidden = !view.needsGuidance || !snapshot;
    } catch (error) {
      setRepairIndicator(indicator, "Unavailable", "attention");
      setStatus(status, error.message, true);
    } finally {
      run.disabled = false;
      if (check === "ports") port.disabled = false;
    }
  });

  alternative.addEventListener("click", () => {
    if (!Number.isInteger(suggestedPort) || run.disabled) return;
    port.value = String(suggestedPort);
    form.requestSubmit();
  });

  guide.addEventListener("click", async () => {
    if (!snapshot) return;
    const measured = snapshot;
    guide.disabled = true;
    try {
      await loadResolutionWorkflows();
      if (measured !== snapshot) return;
      selectResolutionView("guided");
      selectResolutionSuggestion({ check, label, port: check === "ports" ? port.valueAsNumber : undefined });
      if (selectedMeasurement() === check) await requestResolution(measured);
    } finally {
      guide.disabled = false;
    }
  });
}
