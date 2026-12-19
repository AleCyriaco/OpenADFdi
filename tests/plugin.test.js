// Full panel (plugin.js) with a minimal fake DOM and sheet. Does not replace testing in the real app.
const { test, after } = require("node:test"), assert = require("node:assert"), { spawn } = require("node:child_process"), fs = require("node:fs"), path = require("node:path"), vm = require("node:vm");
const root = path.join(__dirname, ".."), srv = spawn("python3", [path.join(__dirname, "mock_fusion.py"), "8767"]);
after(() => srv.kill());

const sheets = [];
let active = 0;
function sheet(name) {
  const g = {}, fmt = {}, s = { name, g, visible: true };
  const end = () => Object.keys(g).map(k => k.split(",").map(Number)).reduce((m, p) => [Math.max(m[0], p[0]), Math.max(m[1], p[1])], [0, 0]);
  const range = (r0, c0, r1, c1) => ({ r0, c0, r1, c1,
    SetValue(v) { for (let r = r0; r <= r1; r++) for (let c = c0; c <= c1; c++) { const x = Array.isArray(v) ? v[r - r0][c - c0] : v, k = r + "," + c; g[k] = fmt[k] !== "@" && typeof x === "string" && /^\d+$/.test(x) ? Number(x) : x; } },
    GetValue2() { const o = []; for (let r = r0; r <= r1; r++) { o.push([]); for (let c = c0; c <= c1; c++) o[r - r0].push(g[r + "," + c] ?? ""); } return o.length === 1 && o[0].length === 1 ? o[0][0] : o; },
    Clear() { for (let r = r0; r <= r1; r++) for (let c = c0; c <= c1; c++) delete g[r + "," + c]; },
    SetNumberFormat(f) { for (let r = r0; r <= r1; r++) for (let c = c0; c <= c1; c++) fmt[r + "," + c] = f; }, SetFillColor() {}, SetBold() {}, SetHidden() {}, GetEntireColumn() { return this; } });
  return Object.assign(s, { GetName: () => s.name, SetVisible: v => { s.visible = v; }, SetActive: () => { active = sheets.indexOf(s); }, SetColumnWidth() {},
    GetUsedRange: () => range(0, 0, ...end()), GetRangeByNumber: (r, c) => range(r, c, r, c),
    GetRange(a, b) { if (b) return range(a.r0, a.c0, b.r1, b.c1); const m = /^([A-C])(\d+)(?::([A-C])(\d+))?$/.exec(a), x = l => l.charCodeAt(0) - 65; return range(m[2] - 1, x(m[1]), (m[4] || m[2]) - 1, x(m[3] || m[1])); } });
}
const Api = { GetSheet: n => sheets.find(s => s.name === n) || null, AddSheet: n => { sheets.push(sheet(n)); }, GetActiveSheet: () => sheets[active], CreateColorFromRGB: () => 0 };
const els = {}, el = id => els[id] = els[id] || { value: "", textContent: "", dataset: {}, focus() {} };
const buttons = ["connect", "download", "refresh", "validate", "upload"].map(d => ({ dataset: { do: d } }));
// Behavior seen in ONLYOFFICE 10.0: responseStatus = HTTP, statusCode = internal error; the PATCH body is dropped
const AscSimpleRequest = { createRequest(o) {
  fetch(o.url, { method: o.method, headers: o.headers, body: o.method === "PATCH" ? undefined : o.body }).then(async r => ({ status: "success", responseStatus: r.status, statusCode: 0, responseText: await r.text() }))
    .then(o.complete, () => o.error({ status: "error", statusCode: 404 })); } };
const win = { AscSimpleRequest, Asc: { plugin: { info: { lang: "en-US" }, callCommand(fn, a, b, cb) {
  // as in the editor: the function is serialized and only sees Api and Asc.scope (JSON)
  let r; try { r = vm.runInNewContext("(" + fn + ")()", { Api, Asc: { scope: JSON.parse(JSON.stringify(ctx.Asc.scope)) } }); } catch (e) { console.error(e.message); } setImmediate(cb, r); } } } };
const ctx = vm.createContext({ window: win, Asc: win.Asc, URL, TextEncoder, btoa, console, navigator: {}, setImmediate, localStorage: { getItem: () => null, setItem() {} },
  fetch: (u, o) => fetch(u, o), document: { getElementById: el, documentElement: {}, querySelectorAll: q => q.startsWith("button") ? buttons : [] } });
for (const f of ["core.js", "plugin.js"]) vm.runInContext(fs.readFileSync(path.join(root, "onlyoffice", f), "utf8"), ctx);
const run = d => buttons.find(b => b.dataset.do === d).onclick();

test("connects, downloads, edits, validates, confirms and uploads", async () => {
  await new Promise(r => srv.stdout.once("data", r));
  win.Asc.plugin.init();
  Object.assign(el("host"), { value: "http://127.0.0.1:8767" }); el("user").value = "demo"; el("password").value = "demo";
  el("resource").value = "suppliers"; el("limit").value = "10";
  await run("connect"); assert.match(el("msg").textContent, /^Ready/); assert.strictEqual(el("password").value, "");
  await run("download"); assert.match(el("msg").textContent, /^10 row\(s\) downloaded/);
  const s = Api.GetSheet("suppliers"), m = Api.GetSheet("~suppliers");
  assert(s && m && !m.visible); assert.strictEqual(s.g["1,4"], "=Vendor 0"); assert.strictEqual(s.g["1,3"], "300000003273000000");
  assert(!JSON.stringify(m.g).includes("demo"), "credential leaked into the sheet");
  await run("validate"); assert.strictEqual(el("msg").textContent, "No changes.");
  const add = Api.AddSheet; Api.AddSheet = () => { throw new Error("deliberate failure"); };
  await run("download"); assert.match(el("msg").textContent, /rejected the operation/); Api.AddSheet = add;
  s.g["1,4"] = "New name"; s.g["2,0"] = "DELETE"; s.g["3,3"] = "1"; s.g["12,4"] = "Created Co";
  const up = run("upload");
  while (!el("yes").onclick) await new Promise(r => setTimeout(r, 5));
  assert.match(el("ask-text").textContent, /Create: 1 · Update: 1 · Delete: 1 · With errors \(not sent\): 1/);
  el("yes").onclick(); await up;
  assert.match(el("msg").textContent, /^3 sent, 0 failed, 1 not sent/);
  assert.deepStrictEqual([s.g["1,1"], s.g["2,1"], s.g["12,1"]], ["Updated", "Deleted", "Created"]);
  assert.strictEqual(s.g["1,4"], "New name", "PATCH arrived without a body");
  assert.match(s.g["3,1"], /read-only/); assert.match(s.g["12,2"], /^suppliers\/\d+$/);
  s.g["3,3"] = "300000003273000002"; await run("validate"); assert.strictEqual(el("msg").textContent, "No changes.");
});
