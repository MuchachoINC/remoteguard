"use strict";

const PYODIDE = "https://cdn.jsdelivr.net/pyodide/v314.0.8/full/";
const RULES = "https://github.com/MuchachoINC/remoteguard/blob/main/docs/rules.md#";
const MAX_FILES = 5000;
const SIZE_LIMIT = 5000000; // the CLI skips files of this size or more
const SKIP_DIRS = new Set([".git", "node_modules", "packages", "devpackages", "_index"]);
const SEVERITY = ["critical", "high", "medium", "low"];

const $ = (id) => document.getElementById(id);
const source = $("source");
const statusLine = $("status");
const results = $("results");
const summary = $("summary");
let runCheck = null;
let latest = 0; // only the newest check may show its result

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
  if (data.error) {
    summary.textContent = "";
    results.append(element("p", "message error", data.error));
    return;
  }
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
    const clean = data.handlers && !data.warnings.length;
    results.append(
      element(
        "p",
        clean ? "clean" : "empty",
        clean
          ? "No findings. Every remote handler here passed the checks."
          : data.handlers
            ? "No findings in the files that were checked. Some files were skipped; see the list above."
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

function showError(text) {
  results.replaceChildren(element("p", "empty", "No results. Fix the problem above and check again."));
  summary.textContent = "";
  setStatus(text, true);
}

function check(files, label, skipped = [], run = ++latest) {
  if (!runCheck || run !== latest) return;
  try {
    const started = performance.now();
    const data = JSON.parse(runCheck(files, skipped));
    render(data);
    setStatus(
      data.error
        ? "The folder's remoteguard.toml could not be used."
        : `Checked ${label} in ${Math.max(1, Math.round(performance.now() - started))} ms.`,
      Boolean(data.error)
    );
  } catch (error) {
    const lines = String((error && error.message) || error).trim().split("\n");
    showError("The check failed: " + (lines.pop() || "unknown error"));
  }
}

const encoder = new TextEncoder();

$("check").addEventListener("click", () => {
  if (!source.value.trim()) {
    setStatus("Paste a server script first, or load the example game.");
    return;
  }
  check({ "Script.server.luau": encoder.encode(source.value) }, "the script");
});

$("example").addEventListener("click", async () => {
  const run = ++latest;
  try {
    const response = await fetch("example.json");
    if (!response.ok) throw new Error("example not found");
    const files = await response.json();
    if (run !== latest) return; // a newer check started while the example loaded
    source.value = Object.entries(files)
      .map(([name, text]) => `-- ${name}\n${text}`)
      .join("\n");
    const bytes = {};
    for (const [name, text] of Object.entries(files)) bytes[name] = encoder.encode(text);
    check(bytes, "the example game", [], run);
  } catch (error) {
    if (run === latest) showError("Could not load the example game.");
  }
});

$("folder").addEventListener("change", async (event) => {
  const run = ++latest;
  const chosen = [...event.target.files];
  event.target.value = "";
  const skipped = [];
  const wanted = [];
  let config = null;
  for (const file of chosen) {
    const path = (file.webkitRelativePath || file.name).split("/").slice(1).join("/") || file.name;
    const parts = path.split("/");
    if (path === "remoteguard.toml") {
      config = file; // read first, so the file limit can never drop the settings
    } else if (/\.luau?$/i.test(file.name) && !parts.slice(0, -1).some((part) => SKIP_DIRS.has(part.toLowerCase()))) {
      wanted.push([path, file]);
    }
  }
  if (!wanted.length) {
    showError("That folder has no .lua or .luau files outside Packages and similar folders.");
    return;
  }
  setStatus(`Reading ${wanted.length} files…`);
  const files = {};
  try {
    if (config) files["remoteguard.toml"] = new Uint8Array(await config.arrayBuffer());
    if (run !== latest) return;
    for (const [index, [path, file]] of wanted.entries()) {
      if (index >= MAX_FILES) {
        skipped.push(`${wanted.length - MAX_FILES} more files: skipped because the page reads at most ${MAX_FILES.toLocaleString()} files; use the command line for the rest`);
        break;
      }
      if (file.size >= SIZE_LIMIT) {
        skipped.push(`${path}: skipped because its size meets or exceeds ${SIZE_LIMIT.toLocaleString()} bytes`);
        continue;
      }
      files[path] = new Uint8Array(await file.arrayBuffer());
      if (run !== latest) return; // a newer check started while this folder was loading
    }
  } catch (error) {
    if (run === latest) showError("Some files in that folder could not be read. Pick it again.");
    return;
  }
  source.value = "";
  const count = Object.keys(files).filter((path) => path !== "remoteguard.toml").length;
  check(files, `the folder (${count} file${count === 1 ? "" : "s"} read)`, skipped, run);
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
    runCheck = (files, skipped) => {
      const pyFiles = pyodide.toPy(files);
      const pySkipped = pyodide.toPy(skipped);
      try {
        return pyCheck(pyFiles, pySkipped);
      } finally {
        pyFiles.destroy();
        pySkipped.destroy();
      }
    };
    $("version").textContent = pyodide.runPython("__version__");
    for (const id of ["check", "example", "folder"]) $(id).disabled = false;
    $("folder-label").removeAttribute("aria-disabled");
    setStatus("Ready.");
  } catch (error) {
    setStatus("The checker could not load. Check your connection and reload the page.", true);
  }
}

start();
