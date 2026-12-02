const websiteBlockExtensionId = "iknfmclkkojjiaidjpmooldfjpjkbaic";
const websiteBlockForm = document.querySelector("#website-block-form");
const websiteBlockHost = document.querySelector("#website-block-host");
const websiteBlockPreview = document.querySelector("#website-block-preview");
const websiteBlockApply = document.querySelector("#website-block-apply");
const websiteBlockStatus = document.querySelector("#website-block-status");
const websiteBlockList = document.querySelector("#website-block-rules");
let websiteRule;

function websiteBlockRequest(message) {
  return new Promise((resolve, reject) => {
    const runtime = globalThis.chrome?.runtime;
    const install = "Load the browser-extension folder in chrome://extensions, then refresh this page.";
    if (!runtime?.sendMessage) {
      reject(new Error(install));
      return;
    }
    runtime.sendMessage(websiteBlockExtensionId, message, (result) => {
      if (runtime.lastError || !result) reject(new Error(install));
      else if (result.error) reject(new Error(result.error));
      else resolve(result);
    });
  });
}

function clearWebsiteReview() {
  websiteRule = null;
  websiteBlockPreview.hidden = true;
}

function renderWebsiteRules(hosts) {
  websiteBlockList.replaceChildren(...hosts.map((host) => {
    const item = document.createElement("li");
    item.textContent = `${host} · Blocked by your local rule`;
    return item;
  }));
}

async function refreshWebsiteRules() {
  clearWebsiteReview();
  try {
    const { hosts } = await websiteBlockRequest({ type: "list" });
    renderWebsiteRules(hosts);
    setStatus(websiteBlockStatus, hosts.length ? "" : "No websites are blocked by this extension.");
  } catch (error) {
    websiteBlockList.replaceChildren();
    setStatus(websiteBlockStatus, error.message, true);
  }
}

websiteBlockHost.addEventListener("input", clearWebsiteReview);
document.querySelector("#website-block-cancel").addEventListener("click", clearWebsiteReview);
document.querySelector("#website-block-refresh").addEventListener("click", refreshWebsiteRules);
websiteBlockForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  clearWebsiteReview();
  const input = websiteBlockHost.value;
  try {
    const { host, blocked } = await websiteBlockRequest({ type: "preview", host: input });
    if (input !== websiteBlockHost.value) return;
    websiteRule = { type: "change", host, block: !blocked };
    websiteBlockApply.textContent = blocked ? "Approve unblock" : "Approve block";
    document.querySelector("#website-block-description").textContent = blocked
      ? `Remove the Chrome block for ${host}.`
      : `Block visits to ${host} in this Chrome profile. Subdomains have their own rules.`;
    setStatus(websiteBlockStatus, "");
    websiteBlockPreview.hidden = false;
    websiteBlockApply.focus();
  } catch (error) {
    setStatus(websiteBlockStatus, error.message, true);
  }
});

websiteBlockApply.addEventListener("click", async () => {
  if (!websiteRule) return;
  const rule = websiteRule;
  clearWebsiteReview();
  try {
    const { host, blocked, hosts } = await websiteBlockRequest(rule);
    renderWebsiteRules(hosts);
    setStatus(websiteBlockStatus, blocked ? `Chrome rule verified for ${host}.` : `Chrome rule removed for ${host}.`);
  } catch (error) {
    setStatus(websiteBlockStatus, error.message, true);
  }
});

document.querySelector("#website-block-open-settings").addEventListener("click", async () => {
  const status = document.querySelector("#website-block-settings-status");
  try {
    await sendRequest("/settings/open-macos", "application/json", "{}");
    setStatus(status, "System Settings opened. Choose Screen Time to review website restrictions.");
  } catch (error) {
    setStatus(status, error.message, true);
  }
});
