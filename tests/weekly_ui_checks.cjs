// Exercise the app's actual event handlers with a small DOM stub and the isolated FastAPI server.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");

const [baseURL, scenario, model] = process.argv.slice(2);
const app = fs.readFileSync("frontend/app.js", "utf8");
const page = fs.readFileSync("frontend/index.html", "utf8");
const modelSelect = page.match(/<select id="model"[^>]*>([\s\S]*?)<\/select>/)[1];
const options = [...modelSelect.matchAll(/<option value="([^"]*)">([^<]*)<\/option>/g)]
  .map(([, value, text]) => ({ value, text }));
class Element {
  constructor() {
    this.value = "";
    this.dataset = {};
    this.handlers = {};
    this.children = [];
    this.selectors = new Map();
  }
  addEventListener(type, callback) { this.handlers[type] = callback; }
  click() { return this.handlers.click?.(); }
  setAttribute() {}
  append(...children) {
    for (const child of children) if (child instanceof Element) child.parent = this;
    this.children.push(...children);
  }
  querySelector(selector) { return this.selectors.get(selector) || this.children[1]; }
  querySelectorAll(selector) { return this.selectors.get(selector) || []; }
  pause() {}
  focus() { this.focused = true; }
  remove() {
    if (this.parent) this.parent.children = this.parent.children.filter((child) => child !== this);
  }
  replaceChildren(...children) { this.children = children; }
}

const elements = new Map();
const documentHandlers = {};
const document = {
  hidden: false,
  addEventListener(type, callback) { documentHandlers[type] = callback; },
  querySelector(id) {
    if (!elements.has(id)) elements.set(id, new Element());
    return elements.get(id);
  },
  createElement: () => new Element(),
  createTextNode: (value) => value,
};
const select = (id) => document.querySelector(id);
select("#model").options = options;
let approve = false;
let confirmations = 0;
const calls = [];
const pending = [];
let sessionCookie = "";
let modelCatalog;
const preferences = new Map();
const tabStorage = new Map();
const storage = (values) => ({ getItem: (key) => values.get(key), setItem: (key, value) => values.set(key, value) });
let polling;
let approvalObserver;
function request(url, options) {
  const body = typeof options?.body === "string" ? JSON.parse(options.body) : null;
  calls.push({ url, method: options?.method, body });
  if (url === "/models" && modelCatalog) return Promise.resolve(Response.json(modelCatalog));
  const headers = new Headers(options?.headers);
  if (sessionCookie) headers.set("Cookie", sessionCookie);
  const promise = fetch(baseURL + url, { ...options, headers }).then((response) => {
    const cookie = response.headers.get("set-cookie");
    if (cookie) sessionCookie = cookie.split(";")[0];
    return response;
  });
  pending.push(promise);
  return promise;
}
const context = vm.createContext({
  document,
  window: { document, confirm: () => { confirmations += 1; return approve; }, localStorage: storage(preferences),
    sessionStorage: storage(tabStorage) },
  fetch: request,
  TextDecoderStream,
  AbortController,
  URLSearchParams,
  setInterval(callback, delay) { polling = { callback, delay }; return 1; },
  clearInterval() { polling = undefined; },
  MutationObserver: class { constructor(callback) { approvalObserver = callback; } observe() {} },
});
vm.runInContext(app, context);

if (scenario === "workspace") {
  const card = new Element();
  card.dataset.healthCheck = "cpu";
  card.selectors.set(".health-value", new Element());
  card.selectors.set(".health-detail", new Element());
  select("#dashboard").selectors.set("[data-health-check]", [card]);
  vm.runInContext(fs.readFileSync("frontend/repair-policy.js", "utf8"), context);
  vm.runInContext(fs.readFileSync("frontend/workspace.js", "utf8"), context);
  select("#history-filter").value = "diagnostic";
}

async function waitUntil(condition, message) {
  for (let attempt = 0; attempt < 200; attempt += 1) {
    if (condition()) return;
    await new Promise((resolve) => setTimeout(resolve, 25));
  }
  throw new Error(message);
}

async function main() {
  await Promise.all(pending);
  for (let attempt = 0; attempt < 30 && select("#send").disabled !== false; attempt += 1) {
    await new Promise((resolve) => setTimeout(resolve, 10));
  }
  assert.equal(select("#new-conversation").hidden, false, "IT Support mode did not load");

  if (scenario === "switch") {
    const prompts = [
      "What is the FableDesk VPN gateway hostname?",
      "Which operating systems does it support?",
      "What is the FableDesk VPN gateway hostname?",
    ];
    const sequence = ["qwen3:1.7b", "qwen3:4b", "qwen3:1.7b"];
    for (const [index, prompt] of prompts.entries()) {
      select("#model").value = sequence[index];
      select("#prompt").value = prompt;
      await select("#chat-form").handlers.submit({ preventDefault() {} });
      assert.notEqual(select("#chat-status").dataset.state, "error", select("#chat-status").textContent);
    }
    const chat = calls.filter((call) => call.url === "/documents/ask/stream");
    assert.deepEqual(chat.map((call) => call.body.model), sequence);
    assert.match(chat[1].body.previous_question, /FableDesk VPN gateway/);
    const replies = select("#messages").children.filter((message) => message.dataset.speaker === "Assistant");
    assert.equal(replies.length, 3, "Earlier messages did not remain in the current tab");
    assert.match(replies[0].children[1].textContent, /vpn\.fabledesk\.invalid/i);
    assert.match(replies[1].children[1].textContent, /macOS.*Windows|Windows.*macOS/i);
    assert.match(replies[2].children[1].textContent, /vpn\.fabledesk\.invalid/i);
  } else if (scenario === "permission") {
    const file = new Blob(["The test workstation inventory code is BIRCH-402."], { type: "text/plain" });
    file.name = "weekly-approval.txt";
    select("#pdf-file").files = [file];
    await select("#pdf-file").handlers.change();
    assert.equal(confirmations, 1, "Add guide did not request confirmation");
    assert.equal(calls.filter((call) => call.method === "POST").length, 0, "Declining sent an upload");
    approve = true;
    await select("#pdf-file").handlers.change();
    assert.equal(confirmations, 2);
    assert.equal(calls.filter((call) => call.method === "POST").length, 1);
    const catalog = await fetch(baseURL + "/documents").then((response) => response.json());
    assert.ok(catalog.documents.some((guide) => guide.filename === file.name), select("#pdf-status").textContent);
  } else if (scenario === "workspace") {
    assert.equal(select("#dashboard-mode").hidden, false);
    assert.equal(select("#history-mode").hidden, false);
    select("#dashboard-mode").click();
    await waitUntil(() => /Updated at|Checked at/.test(select("#dashboard-status").textContent), "Dashboard did not load");
    assert.match(select("#dashboard").querySelectorAll("[data-health-check]")[0]
      .querySelector(".health-value").textContent, /^\d+(\.\d+)?%$|^Unavailable$/);
    select("#dashboard-live").checked = true;
    select("#dashboard-live").handlers.change();
    assert.equal(polling.delay, 15000);
    document.hidden = true;
    documentHandlers.visibilitychange();
    assert.equal(polling, undefined);
    document.hidden = false;
    documentHandlers.visibilitychange();
    assert.equal(polling.delay, 15000);
    select("#history-mode").click();
    assert.equal(polling, undefined);
    vm.runInContext('recordDiagnosticHistory("CPU", "ok", "2026-11-30T11:00:00Z")', context);
    select("#history-filter").handlers.change();
    assert.equal(select("#history-entries").children[0].children[0].children[0].textContent, "CPU");
    assert.deepEqual(Object.keys(JSON.parse(tabStorage.get("it-support.recent-checks"))[0]),
      ["type", "title", "summary", "time"]);
    const approval = new Element();
    const title = Object.assign(new Element(), { textContent: "SQLite backup restore" });
    const heading = new Element();
    approval.closest = () => ({ querySelector: () => title });
    approval.selectors.set("h3", heading);
    select("#resolution-repairs").selectors.set(".repair-approval:not([hidden])", [approval]);
    approvalObserver();
    assert.match(select("#approval-overview-status").textContent, /1 repair needs/);
    select("#approval-overview-actions").children[0].click();
    assert.equal(heading.focused, true);
    assert.equal(calls.some((call) => call.url.endsWith("/execute")), false);
    select("#resolution-repairs").selectors.set(".repair-approval:not([hidden])", []);
    approvalObserver();
    assert.equal(select("#approval-overview-actions").children.length, 0);

    select("#knowledge-filter").value = "week-eight";
    select("#knowledge-filter").handlers.input();
    const [guide] = select("#knowledge-list").children;
    assert.equal(select("#knowledge-list").children.length, 1);
    assert.equal(guide.children[0].textContent, "week-eight-original.txt");
    const update = guide.children[1].children.find((button) => button.textContent === "Update");
    const replacement = new Blob(["Week eight verification code is MAPLE-592."], { type: "text/plain" });
    replacement.name = "revision.txt";
    select("#pdf-file").files = [replacement];
    update.click();
    await select("#pdf-file").handlers.change();
    assert.equal(confirmations, 1);
    assert.equal(calls.some((call) => call.method === "POST" && call.url.includes("filename=")), false);
    approve = true;
    update.click();
    await select("#pdf-file").handlers.change();
    assert.equal(confirmations, 2);
    assert.ok(calls.some((call) => call.url === "/documents?filename=week-eight-original.txt"));
    assert.equal(select("#pdf-status").textContent, "Updated week-eight-original.txt.");

    modelCatalog = { default: "qwen3:4b", backup: "qwen3:1.7b", models: ["qwen3:1.7b", "qwen3:4b"] };
    await select("#refresh-models").click();
    select("#model").value = "qwen3:4b";
    select("#model").handlers.change();
    assert.equal(preferences.get("it-support.model"), "qwen3:4b");
    modelCatalog.models = ["qwen3:1.7b"];
    await select("#refresh-models").click();
    assert.equal(select("#model").value, "");
    assert.match(options[0].text, /Automatic \(Qwen3 1\.7B\)/);
    assert.match(select("#model-status").textContent, /Saved model unavailable/);
    modelCatalog.models.push("qwen3:4b");
    await select("#refresh-models").click();
    assert.equal(select("#model").value, "qwen3:4b");
    assert.equal(select("#model-status").textContent, "");
  } else {
    throw new Error("Unknown scenario " + scenario);
  }
}

main().catch((error) => {
  console.error(error.message);
  process.exitCode = 1;
});
