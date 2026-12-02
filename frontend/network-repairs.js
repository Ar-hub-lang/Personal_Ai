const networkRepairTemplate = document.querySelector("#network-repair-template");
const networkRepairContainer = document.querySelector("#network-repairs");
const additionalNetworkRepairs = document.querySelector("#additional-network-repairs");
const proxyWatch = ["https-proxy", "http-proxy"];
const proxyAlert = document.querySelector("#proxy-change-alert");
let proxyCheckInProgress = false;

async function checkForProxyChanges() {
  if (document.hidden || proxyCheckInProgress) return;
  proxyCheckInProgress = true;
  try {
    const results = await Promise.allSettled(proxyWatch.map(async (kind) => {
      const response = await fetch(`/repairs/network/${kind}/status`, { cache: "no-store" });
      return response.ok ? (await response.json()).can_repair : false;
    }));
    const changed = results.flatMap((result, index) =>
      result.status === "fulfilled" && result.value ? [proxyWatch[index].split("-")[0].toUpperCase()] : []);
    proxyAlert.hidden = !changed.length;
    setStatus(proxyAlert, changed.length ?
      `Wi-Fi ${changed.join(" and ")} proxy settings differ from your saved baseline. Open Resolution → Automatic repairs to review.` : "",
    changed.length > 0);
  } finally {
    proxyCheckInProgress = false;
  }
}

for (const [kind, title, description, notice] of [
  ["wifi", "Wi-Fi power", "Turn Wi-Fi on when macOS reports it is off.", "Undo turns Wi-Fi off again."],
  ["dns", "Wi-Fi DNS settings", "Restore automatic DNS on the current Wi-Fi service when manual servers are configured.",
    "Changing DNS can affect access to private or work resources. Check the saved servers before approving."],
  ["https-proxy", "Wi-Fi HTTPS proxy", "Check the secure web proxy, save a known-good baseline, or test an HTTPS request through it.",
    "This changes the manual HTTPS proxy on the reviewed Wi-Fi service."],
  ["http-proxy", "Wi-Fi HTTP proxy", "Check the manual web proxy and save a known-good baseline.",
    "This changes the manual HTTP proxy on the reviewed Wi-Fi service."],
]) {
  const card = networkRepairTemplate.content.firstElementChild.cloneNode(true);
  card.id = `network-${kind}-repair`;
  card.querySelector("h2").textContent = title;
  card.querySelector(".network-repair-description").textContent = description;
  const container = proxyWatch.includes(kind) ? additionalNetworkRepairs : networkRepairContainer;
  container.append(card);

  const action = (name) => card.querySelector(`[data-action="${name}"]`);
  const approval = card.querySelector(".repair-approval");
  const status = card.querySelector(".status");
  const lookupResult = card.querySelector(".dns-lookup-result");
  const dnsSettings = card.querySelector(".dns-settings-details");
  const lookupDetails = card.querySelector(".dns-lookup-details");
  action("lookup").hidden = kind !== "dns";
  const isProxy = proxyWatch.includes(kind);
  const path = `/repairs/network/${kind}`;
  const buttons = ["check", "lookup", "save", "probe", "review", "undo", "verify-site", "approve", "cancel"].map(action);
  let reading;
  let pending;

  function post(name, body) {
    return sendRequest(`${path}/${name}`, "application/json", JSON.stringify(body));
  }

  function closeReview() {
    pending = null;
    approval.hidden = true;
  }

  function clearLookup() {
    lookupResult.hidden = lookupDetails.hidden = true;
    lookupDetails.replaceChildren();
  }

  function formatAddresses(addresses, empty) {
    if (!Array.isArray(addresses)) return "Unavailable";
    return addresses.length ? addresses.join(", ") : empty;
  }

  async function read() {
    const response = await fetch(`${path}/status`, { cache: "no-store" });
    const result = await response.json();
    if (!response.ok) {
      reading = null;
      dnsSettings.hidden = true;
      action("review").hidden = action("undo").hidden = action("save").hidden = action("probe").hidden = true;
      throw new Error(typeof result.detail === "string" ? result.detail : "The network setting could not be read.");
    }
    reading = result;
    card.querySelector(".repair-state").textContent = result.target;
    const tone = kind === "dns" || (isProxy && !result.baseline) ? "neutral" : result.can_repair ? "attention" : "good";
    const value = isProxy ? (result.can_repair ? "Changed" : result.baseline ? "Matches baseline" : "No baseline for this service") :
      kind === "dns" && result.can_repair ? "Manual DNS" : result.value;
    setRepairIndicator(card.querySelector(".repair-indicator"), value, tone);
    if (kind === "dns") {
      renderDiagnosticDetails(dnsSettings, {
        "Manual DNS servers": formatAddresses(result.dns?.manual_servers, "None (automatic)"),
        "Wi-Fi resolver servers": formatAddresses(result.dns?.wifi_servers, "None reported for this interface"),
        "macOS default resolver servers": formatAddresses(result.dns?.default_servers, "None reported"),
      });
      dnsSettings.hidden = false;
    }
    if (isProxy) {
      renderDiagnosticDetails(dnsSettings, { "Current setting": result.value, "Saved baseline": result.baseline ?? "None for this service" });
      dnsSettings.hidden = false;
      action("save").hidden = !result.can_save;
      action("probe").hidden = kind !== "https-proxy" || !result.proxy_on;
      action("review").textContent = "Review baseline restore";
      void checkForProxyChanges();
    }
    action("review").hidden = !result.can_repair;
    action("undo").hidden = !result.rollback_id;
  }

  async function task(work) {
    if (action("check").disabled) return;
    for (const button of buttons) button.disabled = true;
    try {
      await work();
    } catch (error) {
      setStatus(status, error.message, true);
    } finally {
      for (const button of buttons) button.disabled = false;
    }
  }

  function review(name, body, target, before, after, expiry) {
    pending = { name, body };
    approval.querySelector("h3").textContent = name === "rollback" ? `Restore the previous ${title} value` : `Approve ${title} change`;
    renderDiagnosticDetails(approval.querySelector("dl"), {
      "Target": target, "Current": before, "Proposed": after, "Impact": notice,
      ...(expiry && { "Approval expires": `${expiry} seconds after review` }),
    });
    action("approve").textContent = name === "rollback" ? "Approve undo" : "Approve change";
    approval.hidden = false;
    setStatus(status, "");
  }

  action("check").addEventListener("click", () => task(async () => {
    closeReview();
    clearLookup();
    action("verify-site").hidden = true;
    setStatus(status, "Reading the macOS network setting…");
    await read();
    setStatus(status, "");
  }));
  if (isProxy) {
    action("save").addEventListener("click", () => task(async () => {
      if (!reading?.can_save) return;
      closeReview();
      await post("baseline", { target: reading.target, value: reading.value });
      await read();
      setStatus(status, "Proxy baseline saved locally.");
    }));
    action("probe").addEventListener("click", () => task(async () => {
      if (kind !== "https-proxy" || !reading?.proxy_on) return;
      closeReview();
      setStatus(status, "Testing HTTPS through the manual proxy…");
      const { reachable, hostname } = await post("probe", {});
      setStatus(status, reachable ? `${hostname} responded through the manual HTTPS proxy.` :
        `The manual HTTPS proxy did not open ${hostname}.`, !reachable);
    }));
  }
  if (kind === "dns") {
    action("lookup").addEventListener("click", () => task(async () => {
      clearLookup();
      lookupResult.hidden = false;
      setStatus(lookupResult, "Testing the system resolver for example.com…");
      try {
        const { hostname, ipv4, ipv6 } = await post("lookup", {});
        const count = ipv4.length + ipv6.length;
        const addresses = count === 0 ? "no addresses" : count === 1 ? "1 address" : `${count} addresses`;
        renderDiagnosticDetails(lookupDetails, {
          "IPv4 answers": formatAddresses(ipv4, "None returned"),
          "IPv6 answers": formatAddresses(ipv6, "None returned"),
        });
        lookupDetails.hidden = false;
        setStatus(lookupResult, `The system resolver returned ${addresses} for ${hostname}.`, count === 0);
      } catch (error) {
        setStatus(lookupResult, error.message, true);
      }
    }));
  }
  action("review").addEventListener("click", async () => {
    await task(async () => {
      closeReview();
      setStatus(status, "Preparing the repair preview…");
      const preview = await post("preview", {});
      review("execute", { approval: preview.approval }, preview.target, preview.before, preview.expected, preview.expires_in);
    });
    if (pending) action("approve").focus();
  });
  action("undo").addEventListener("click", () => {
    if (!reading?.rollback_id) return;
    review("rollback", { repair_id: reading.rollback_id }, reading.target, reading.value, reading.restore);
    action("approve").focus();
  });
  action("approve").addEventListener("click", () => task(async () => {
    if (!pending) return;
    const { name, body } = pending;
    closeReview();
    clearLookup();
    action("verify-site").hidden = true;
    setStatus(status, "Applying and checking the approved network setting…");
    const result = await post(name, { ...body, approved: true });
    await read();
    action("verify-site").hidden = !result.verified;
    const message = result.verified ? `Setting verified as ${result.after}. Retry the affected site to confirm recovery.` :
      "The change could not be verified. Check System Settings or whether macOS requires administrator approval.";
    setStatus(status, [message, result.audit_warning].filter(Boolean).join(" "), !result.verified || Boolean(result.audit_warning));
  }));
  action("verify-site").addEventListener("click", async () => {
    selectResolutionView("guided");
    await loadResolutionWorkflows();
    selectResolutionSuggestion({ check: "connectivity", label: "Wi-Fi & Internet", site_issue: true });
    setStatus(resolutionStatus, "Run the network check, retry the original site in your browser, then report the result.");
  });
  action("cancel").addEventListener("click", () => task(async () => {
    const token = pending?.body.approval;
    closeReview();
    if (token) await post("cancel", { approval: token });
    setStatus(status, "Change canceled.");
  }));
}

const repairDecisionCheck = document.querySelector("#repair-decision-check");
const repairDecisionNext = document.querySelector("#repair-decision-next");
const repairDecisionStatus = document.querySelector("#repair-decision-status");

async function readRepairCandidate(assessment) {
  if (assessment.status !== "attention") return null;
  const evidence = assessment.evidence;
  const failedWifiDns = assessment.stage === "DNS" && evidence["DNS lookup"] === "No addresses returned" &&
    evidence["Wi-Fi link"] === "Connected" && evidence["Ethernet link"] !== "Connected";
  const kind = assessment.stage === "Network link" ? "wifi" : failedWifiDns ? "dns" : null;
  if (!kind) return null;

  const response = await fetch(`/repairs/network/${kind}/status`, { cache: "no-store" });
  if (!response.ok) return null;
  const setting = await response.json();
  if (!setting.can_repair) return null;
  return kind;
}

function showDecisionAction(label, callback) {
  repairDecisionNext.textContent = label;
  repairDecisionNext.onclick = callback;
  repairDecisionNext.hidden = false;
}

repairDecisionCheck.addEventListener("click", async () => {
  repairDecisionCheck.disabled = true;
  repairDecisionNext.hidden = true;
  repairDecisionNext.onclick = null;
  setStatus(repairDecisionStatus, "Checking the active connection…");
  try {
    const plan = await sendRequest("/resolution/plan", "application/json",
      JSON.stringify({ check: "connectivity", probe_internet: true }));
    const reading = plan.assessment;
    if (reading.status === "ok") {
      setStatus(repairDecisionStatus, `${reading.summary} No network setting change recommended.`);
      return;
    }

    const candidate = await readRepairCandidate(reading).catch(() => null);
    if (candidate) {
      const wifi = candidate === "wifi";
      const label = wifi ? "Review turning Wi-Fi on" : "Review restoring automatic DNS";
      const message = wifi ? "Wi-Fi power is off." :
        "The DNS lookup returned no addresses while Wi-Fi has manual DNS. Review automatic DNS if those servers are no longer needed.";
      setStatus(repairDecisionStatus, `${reading.summary} ${message}`);
      showDecisionAction(label, () => {
        const card = document.querySelector(`#network-${candidate}-repair`);
        card.scrollIntoView({ block: "nearest" });
        card.querySelector('[data-action="review"]').click();
      });
      return;
    }

    setStatus(repairDecisionStatus, `${reading.summary} Open troubleshooting for the next measured step.`);
    showDecisionAction("Open troubleshooting", async () => {
      selectResolutionView("guided");
      await loadResolutionWorkflows();
      if (resolutionGuided.hidden) return;
      selectResolutionSuggestion({ check: "connectivity", label: "Wi-Fi & Internet" });
      resolutionProbe.checked = true;
      renderResolution(plan, null);
      setStatus(resolutionStatus, "");
    });
  } catch (error) {
    setStatus(repairDecisionStatus, error.message, true);
  } finally {
    repairDecisionCheck.disabled = false;
  }
});

if (/Mac/.test(navigator.platform)) {
  void checkForProxyChanges();
  window.setInterval(checkForProxyChanges, 20000);
}
