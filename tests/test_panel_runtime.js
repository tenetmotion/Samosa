"use strict";

const assert = require("assert");
const fs = require("fs");
const path = require("path");

const panelPath = path.join(__dirname, "..", "panel", "js", "panel.js");
const source = fs.readFileSync(panelPath, "utf8");

function extractFunction(name) {
  const sync = source.indexOf("  function " + name + "(");
  const start = sync >= 0 ? sync : source.indexOf("  async function " + name + "(");
  assert.notStrictEqual(start, -1, "Missing function " + name);
  let depth = 0;
  let opened = false;
  for (let index = start; index < source.length; index += 1) {
    if (source[index] === "{") {
      depth += 1;
      opened = true;
    } else if (source[index] === "}") {
      depth -= 1;
      if (opened && depth === 0) return source.slice(start + 2, index + 1);
    }
  }
  throw new Error("Unterminated function " + name);
}

const finiteNumberSource = extractFunction("finiteNumber");
const frameAtSourceTimeSource = extractFunction("frameAtSourceTime");
const frameAtSourceTime = new Function(
  finiteNumberSource + "\n" + frameAtSourceTimeSource + "\nreturn frameAtSourceTime;"
)();

assert.strictEqual(frameAtSourceTime(0, 24), 0);
assert.strictEqual(frameAtSourceTime(2 / 24, 24), 2);
assert.strictEqual(frameAtSourceTime(5 / 24 - 1e-10, 24), 5);
assert.strictEqual(frameAtSourceTime(2.49 / 24, 24), 2);
assert.strictEqual(frameAtSourceTime(2.51 / 24, 24), 2);

async function testMatAnyoneE() {
  const elements = new Map();
  const calls = [];
  function el(id) {
    if (!elements.has(id)) {
      elements.set(id, { classList: { toggle: function (_, hidden) { elements.get(id).hidden = hidden; } } });
    }
    return elements.get(id);
  }
  const createControls = new Function("el", "api", "monitorJob", "setStatus", `
    var matanyoneEStatus = null, matanyoneESettingUp = false, activeJob = null;
    function sam3JobActive(status) { return !!(status.job && status.job.status === "running"); }
    ${["matanyoneESelected", "matanyoneEReady", "updateMatAnyoneEControls", "refreshMatAnyoneEStatus", "installMatAnyoneE"].map(extractFunction).join("\n")}
    return {refresh: refreshMatAnyoneEStatus, install: installMatAnyoneE};
  `);
  let ready = false;
  const controls = createControls(el, async (verb, route, body) => {
    calls.push({ verb, route, body });
    if (verb === "GET") return { supported: true, available: ready };
    ready = true;
    return { id: "opt-in-install" };
  }, async (job) => assert.strictEqual(job.id, "opt-in-install"), () => {});
  el("mattingModel").value = "MatAnyone-E";
  await controls.refresh();
  assert.strictEqual(el("matanyoneEInstall").disabled, true);
  await controls.install();
  assert.strictEqual(calls.length, 1);
  el("matanyoneELicenseAccepted").checked = true;
  await controls.install();
  assert.deepStrictEqual(calls[1], { verb: "POST", route: "/api/matanyone-e/setup", body: { accept_license: true } });
  assert.strictEqual(el("matanyoneESetup").hidden, true);
}

testMatAnyoneE().then(() => process.stdout.write("panel timing and MatAnyone-E runtime tests passed\n")).catch((error) => {
  process.exitCode = 1;
  process.stderr.write(String(error.stack || error) + "\n");
});
