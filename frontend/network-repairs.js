const networkRepairTemplate = document.querySelector("#network-repair-template");
const networkRepairContainer = document.querySelector("#network-repairs");

for (const [kind, title, description, notice] of [
  ["wifi", "Wi-Fi power", "Turn Wi-Fi on when macOS reports it is off.", "Undo turns Wi-Fi off again."],
  ["dns", "Wi-Fi DNS settings", "Restore automatic DNS on the current Wi-Fi service when manual servers are configured.",
    "Changing DNS can affect access to private or work resources. Check the saved servers before approving."],
]) {
  const card = networkRepairTemplate.content.firstElementChild.cloneNode(true);
  card.id = `network-${kind}-repair`;
  card.querySelector("h2").textContent = title;
  card.querySelector(".network-repair-description").textContent = description;
  networkRepairContainer.append(card);

  const action = (name) => card.querySelector(`[data-action="${name}"]`);
  const approval = card.querySelector(".repair-approval");
  const status = card.querySelector(".status");
  const lookupResult = card.querySelector(".dns-lookup-result");
  const dnsSettings = card.querySelector(".dns-settings-details");
  const lookupDetails = card.querySelector(".dns-lookup-details");
  action("lookup").hidden = kind !== "dns";
  const path = `/repairs/network/${kind}`;
  const buttons = ["check", "lookup", "review", "undo", "approve", "cancel"].map(action);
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
      action("review").hidden = action("undo").hidden = true;
      throw new Error(typeof result.detail === "string" ? result.detail : "The network setting could not be read.");
    }
    reading = result;
    card.querySelector(".repair-state").textContent = result.target;
    const tone = kind === "dns" ? "neutral" : result.can_repair ? "attention" : "good";
    const value = kind === "dns" && result.can_repair ? "Manual DNS" : result.value;
    setRepairIndicator(card.querySelector(".repair-indicator"), value, tone);
    if (kind === "dns") {
      renderDiagnosticDetails(dnsSettings, {
        "Manual DNS servers": formatAddresses(result.dns?.manual_servers, "None (automatic)"),
        "Wi-Fi resolver servers": formatAddresses(result.dns?.wifi_servers, "None reported for this interface"),
        "macOS default resolver servers": formatAddresses(result.dns?.default_servers, "None reported"),
      });
      dnsSettings.hidden = false;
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
    setStatus(status, "Reading the macOS network setting…");
    await read();
    setStatus(status, "");
  }));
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
    setStatus(status, "Applying and checking the approved network setting…");
    const result = await post(name, { ...body, approved: true });
    await read();
    const nextCheck = kind === "dns" ? "Run Test DNS lookup to check name resolution." : "Run Wi-Fi & Internet in Diagnostics to check connectivity.";
    const message = result.verified ? `Confirmed the setting changed to ${result.after}. ${nextCheck}` :
      "The change could not be verified. Check System Settings or whether macOS requires administrator approval.";
    setStatus(status, [message, result.audit_warning].filter(Boolean).join(" "), !result.verified || Boolean(result.audit_warning));
  }));
  action("cancel").addEventListener("click", () => task(async () => {
    const token = pending?.body.approval;
    closeReview();
    if (token) await post("cancel", { approval: token });
    setStatus(status, "Change canceled.");
  }));
}
