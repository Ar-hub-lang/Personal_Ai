const developerForm = document.querySelector("#developer-setup-form");
const developerChoice = document.querySelector("#developer-setup-tool");
const developerVersion = document.querySelector("#developer-setup-version");
const developerReview = document.querySelector("#developer-setup-review");
const developerPreview = document.querySelector("#developer-install-preview");
const developerApprove = document.querySelector("#developer-install-approve");
const developerStatus = document.querySelector("#developer-setup-status");
const developerResult = document.querySelector("#developer-install-result");
let setupApproval;
let developerManager;
let setupRunning = false;
let setupPoll;
let setupRequest;

function clearDeveloperPreview() {
  setupApproval = null;
  developerPreview.hidden = true;
}

function discardDeveloperPreview() {
  const approval = setupApproval;
  clearDeveloperPreview();
  if (approval) {
    void sendRequest("/repairs/developer/cancel", "application/json", JSON.stringify({ approval }))
      .catch(error => setStatus(developerStatus, error.message, true));
  }
}

function setDeveloperControls(busy) {
  developerChoice.disabled = developerReview.disabled = busy || !developerManager;
  developerVersion.disabled = busy || developerManager !== "WinGet";
  developerApprove.disabled = busy;
}

function showInstalledTool(result) {
  const details = { Tool: result.tool, "Installed version": result.installed };
  for (const executable of result.executables || []) {
    details[executable.name] = executable.version ? `${executable.version} · ${executable.path}` : "Version check failed";
  }
  if (result.bin) details["Executable folder"] = result.bin;
  if (result.usage) details["Using the tool"] = result.usage;
  renderDiagnosticDetails(developerResult, details);
}

async function loadDeveloperSetup() {
  if (setupRequest) return setupRequest;
  setupRequest = (async () => {
    try {
      const response = await fetch("/repairs/developer/status", { cache: "no-store" });
      if (!response.ok) throw new Error("Developer setup is available from the local app.");
      const data = await response.json();
      developerManager = data.manager;
      const previous = developerChoice.value;
      const placeholder = document.createElement("option");
      placeholder.value = "";
      placeholder.textContent = "Choose a tool";
      placeholder.disabled = true;
      developerChoice.replaceChildren(placeholder, ...data.tools.map((tool) => {
        const option = document.createElement("option");
        option.value = tool.id;
        option.textContent = tool.label;
        return option;
      }));
      developerChoice.value = data.tools.some(tool => tool.id === previous) ? previous : "";
      document.querySelector("#developer-version-field").hidden = data.manager !== "WinGet";
      setupRunning = data.job.state === "running";
      setDeveloperControls(setupRunning);
      if (!developerManager) {
        const prerequisite = { Darwin: "Homebrew", Windows: "WinGet" }[data.system];
        setStatus(developerStatus, prerequisite ? `Developer setup requires ${prerequisite} on this computer.` :
          "Developer setup is available on macOS and Windows.", true);
      } else if (setupRunning) {
        setStatus(developerStatus, `${data.manager} is installing ${data.job.tool}…`);
        clearTimeout(setupPoll);
        setupPoll = setTimeout(loadDeveloperSetup, 1500);
      } else if (["installed", "verification_incomplete"].includes(data.job.state)) {
        showInstalledTool(data.job);
        setStatus(developerStatus, data.job.state === "installed" ?
          `${data.job.tool} was confirmed by ${data.manager}.` : "Package installed. Some executable checks need attention.",
        data.job.state !== "installed");
      } else {
        setStatus(developerStatus, data.job.message || `Package manager ready · ${data.manager}`, Boolean(data.job.message));
      }
    } catch (error) {
      developerManager = null;
      setDeveloperControls(true);
      setStatus(developerStatus, error.message, true);
    }
  })();
  try {
    await setupRequest;
  } finally {
    setupRequest = null;
  }
}

developerChoice.addEventListener("change", () => {
  developerVersion.value = "";
  developerForm.requestSubmit();
});
developerVersion.addEventListener("input", discardDeveloperPreview);
document.querySelector("#developer-install-cancel").addEventListener("click", discardDeveloperPreview);
developerForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (developerReview.disabled) return;
  discardDeveloperPreview();
  developerResult.replaceChildren();
  setDeveloperControls(true);
  setStatus(developerStatus, "Checking the selected package…");
  try {
    const body = { tool: developerChoice.value };
    if (developerManager === "WinGet" && developerVersion.value.trim()) body.version = developerVersion.value.trim();
    const result = await sendRequest("/repairs/developer/preview", "application/json", JSON.stringify(body));
    if (result.installed) {
      showInstalledTool(result);
      const differs = body.version && body.version !== result.installed;
      setStatus(developerStatus, differs ? "A different version is installed. Review the current version before changing it." :
        "The selected package is already installed.", Boolean(differs));
    } else {
      setupApproval = result.approval;
      renderDiagnosticDetails(document.querySelector("#developer-preview-details"), {
        Tool: result.tool, Package: result.package, "Package manager": result.manager,
        Version: result.version, "Expires in": `${result.expires_in} seconds`,
        Impact: result.manager === "WinGet" ?
          "Downloads the package, accepts WinGet source and package terms, and opens the native installer if it needs input." :
          "Downloads this formula and any required dependencies through Homebrew.",
      });
      developerPreview.hidden = false;
      setStatus(developerStatus, "The selected package is missing. Review the installation below.");
    }
  } catch (error) {
    setStatus(developerStatus, error.message, true);
  } finally {
    setDeveloperControls(setupRunning);
    if (setupApproval) developerApprove.focus();
  }
});

developerApprove.addEventListener("click", async () => {
  if (!setupApproval || developerApprove.disabled) return;
  const approval = setupApproval;
  clearDeveloperPreview();
  setDeveloperControls(true);
  setStatus(developerStatus, "Starting the approved installation…");
  try {
    await sendRequest("/repairs/developer/execute", "application/json", JSON.stringify({ approval, approved: true }));
    await loadDeveloperSetup();
  } catch (error) {
    setStatus(developerStatus, error.message, true);
    setDeveloperControls(setupRunning);
  }
});
