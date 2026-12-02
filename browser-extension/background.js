const localAppOrigin = "http://127.0.0.1:8000";
const maxRules = 100;
let queued = Promise.resolve();

function hostname(value) {
  if (typeof value !== "string" || value.length > 512) throw new Error("Enter a website hostname.");
  const input = value.trim();
  const url = new URL(/^[a-z]+:\/\//i.test(input) ? input : `https://${input}`);
  const host = url.hostname.toLowerCase();
  if (!["http:", "https:"].includes(url.protocol) || url.username || url.password || url.port ||
      url.hash || url.search || url.pathname !== "/" || host.length > 253 ||
      !/^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z](?:[a-z0-9-]{0,61}[a-z0-9])?$/i.test(host)) {
    throw new Error("Use a hostname such as example.org, without a port, path, or credentials.");
  }
  return host;
}

async function handle(message) {
  const rules = await chrome.declarativeNetRequest.getDynamicRules();
  const hosts = () => rules.map(rule => rule.condition.requestDomains[0]).sort();
  if (message.type === "list") return { hosts: hosts() };
  if (!["preview", "change"].includes(message.type)) throw new Error("Unsupported website block operation.");
  const host = hostname(message.host);
  const existing = rules.find(rule => rule.condition.requestDomains[0] === host);
  const blocked = Boolean(existing);
  if (message.type === "preview") return { host, blocked };
  if (typeof message.block !== "boolean" || message.block === blocked) {
    throw new Error("The rule has changed. Review it again.");
  }

  if (existing) {
    await chrome.declarativeNetRequest.updateDynamicRules({ removeRuleIds: [existing.id] });
  } else {
    if (rules.length >= maxRules) throw new Error("Remove a rule before adding another.");
    const used = new Set(rules.map(rule => rule.id));
    let id = 1;
    while (used.has(id)) id++;
    await chrome.declarativeNetRequest.updateDynamicRules({ addRules: [{
      id,
      action: { type: "block" },
      condition: {
        requestDomains: [host],
        regexFilter: `^https?://${host.replaceAll(".", "\\.")}(:[0-9]+)?/`,
        resourceTypes: ["main_frame"],
      },
    }] });
  }
  const updated = await chrome.declarativeNetRequest.getDynamicRules();
  if (updated.some(rule => rule.condition.requestDomains[0] === host) !== message.block) {
    throw new Error("Chrome did not verify the requested rule.");
  }
  return { host, blocked: message.block, hosts: updated.map(rule => rule.condition.requestDomains[0]).sort() };
}

chrome.runtime.onMessageExternal.addListener((message, sender, reply) => {
  if (sender.origin !== localAppOrigin || !message || typeof message !== "object") return false;
  queued = queued.then(async () => {
    try {
      reply(await handle(message));
    } catch (error) {
      reply({ error: error.message });
    }
  });
  return true;
});
