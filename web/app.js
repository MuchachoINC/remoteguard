"use strict";

const PYODIDE = "https://cdn.jsdelivr.net/pyodide/v314.0.8/full/";
const RULES = "https://github.com/MuchachoINC/remoteguard/blob/main/docs/rules.md#";
const MAX_FILES = 2000;
const MAX_BYTES = 1024 * 1024;
const SEVERITY = ["critical", "high", "medium", "low"];

const $ = (id) => document.getElementById(id);
const source = $("source");
const statusLine = $("status");
const results = $("results");
const summary = $("summary");
let runCheck = null;

function setStatus(text, error = false) {
  statusLine.textContent = text;
  statusLine.classList.toggle("error", error);
}

function element(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

// Hints mark code with backticks; show those parts as code without using innerHTML.
function hintNode(hint) {
  const p = element("p", "hint");
  hint.split("`").forEach((part, index) => {
    p.append(index % 2 ? element("code", "", part) : document.createTextNode(part));
  });
  return p;
}

function findingNode(finding) {
  const box = element("article", "finding");
  box.dataset.severity = finding.severity;
  const meta = element("div", "meta");
  meta.append(element("span", "sev", finding.severity));
  const rule = element("a", "", finding.rule);
  rule.href = RULES + finding.rule.toLowerCase();
  rule.rel = "noopener";
  meta.append(rule, element("span", "", "line " + finding.line), element("span", "", finding.remote));
  box.append(meta, element("p", "message", finding.message));
  if (finding.snippet) box.append(element("pre", "snippet", finding.snippet));
  if (finding.hint) box.append(hintNode(finding.hint));
  return box;
}

function render(data) {
  results.replaceChildren();
  const count = data.findings.length;
  summary.textContent =
    `${count} finding${count === 1 ? "" : "s"} in ${data.handlers} remote handler` +
    `${data.handlers === 1 ? "" : "s"}, ${data.files_scanned} file${data.files_scanned === 1 ? "" : "s"}`;
  if (data.warnings.length) {
    const list = element("ul", "warnings");
    data.warnings.forEach((warning) => list.append(element("li", "", warning)));
    results.append(list);
  }
  if (!count) {
    results.append(
      element(
        "p",
        data.handlers ? "clean" : "empty",
        data.handlers
          ? "No findings. Every remote handler here passed the checks."
          : "No remote handlers found. RemoteGuard looks for OnServerEvent, OnServerInvoke and Knit client methods in server scripts."
      )
    );
    return;
  }
  const rank = (finding) => SEVERITY.indexOf(finding.severity);
  const byFile = new Map();
  for (const finding of data.findings) {
    if (!byFile.has(finding.path)) byFile.set(finding.path, []);
    byFile.get(finding.path).push(finding);
  }
  for (const [path, findings] of byFile) {
    results.append(element("h3", "file", path));
    findings.sort((a, b) => rank(a) - rank(b) || a.line - b.line);
    findings.forEach((finding) => results.append(findingNode(finding)));
  }
}

function check(files, label) {
  if (!runCheck) return;
  try {
    const started = performance.now();
    const data = JSON.parse(runCheck(files));
    render(data);
    setStatus(`Checked ${label} in ${Math.max(1, Math.round(performance.now() - started))} ms.`);
  } catch (error) {
    setStatus("The check failed: " + String(error.message || error).split("\n").pop(), true);
  }
}

$("check").addEventListener("click", () => {
  if (!source.value.trim()) {
    setStatus("Paste a server script first, or load the example game.");
    return;
  }
  check({ "Script.server.luau": source.value }, "the script");
});

$("example").addEventListener("click", async () => {
  try {
    const response = await fetch("example.json");
    if (!response.ok) throw new Error("example not found");
    const files = await response.json();
    source.value = Object.entries(files)
      .map(([name, text]) => `-- ${name}\n${text}`)
      .join("\n");
    check(files, "the example game");
  } catch (error) {
    setStatus("Could not load the example game.", true);
  }
});

$("folder").addEventListener("change", async (event) => {
  const picked = [...event.target.files].filter((file) => /\.luau?$/i.test(file.name));
  event.target.value = "";
  if (!picked.length) {
    setStatus("That folder has no .lua or .luau files.");
    return;
  }
  const files = {};
  let skipped = 0;
  for (const file of picked.slice(0, MAX_FILES)) {
    if (file.size > MAX_BYTES) {
      skipped += 1;
      continue;
    }
    const path = (file.webkitRelativePath || file.name).split("/").slice(1).join("/") || file.name;
    files[path] = await file.text();
  }
  skipped += Math.max(0, picked.length - MAX_FILES);
  source.value = "";
  check(files, `${Object.keys(files).length} files` + (skipped ? ` (${skipped} skipped as too large or over the limit)` : ""));
});

async function start() {
  try {
    const pyodide = await loadPyodide({ indexURL: PYODIDE });
    const [wheel, glue] = await Promise.all([
      fetch("remoteguard.whl").then((r) => (r.ok ? r.arrayBuffer() : Promise.reject(new Error("wheel")))),
      fetch("glue.py").then((r) => (r.ok ? r.text() : Promise.reject(new Error("glue")))),
    ]);
    pyodide.unpackArchive(wheel, "wheel");
    pyodide.runPython(glue);
    const pyCheck = pyodide.globals.get("check");
    runCheck = (files) => pyCheck(pyodide.toPy(files));
    $("version").textContent = pyodide.runPython("__version__");
    for (const id of ["check", "example", "folder"]) $(id).disabled = false;
    $("folder-label").removeAttribute("aria-disabled");
    setStatus("Ready.");
  } catch (error) {
    setStatus("The checker could not load. Check your connection and reload the page.", true);
  }
}

start();
