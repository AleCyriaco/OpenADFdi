const { test, before, after } = require("node:test"), assert = require("node:assert"), { spawn } = require("node:child_process"), path = require("node:path");
require("../onlyoffice/core.js");
const C = globalThis.OpenADFdi, URL_ = "http://127.0.0.1:8766";
const tr = r => fetch(r.url, { ...r, redirect: "manual" }).then(async x => ({ status: x.status, text: await x.text() }), () => ({ status: 0 }));
let srv, cl, meta, names;
before(async () => {
  srv = spawn("python3", [path.join(__dirname, "mock_fusion.py"), "8766"]);
  await new Promise(r => srv.stdout.once("data", r));
  cl = new C.Client(tr, URL_, "demo", "demo"); meta = await cl.describe("suppliers"); meta.host = cl.host; names = meta.columns.map(c => c.name);
});
after(() => srv.kill());
test("downloads, validates and uploads keeping 18-digit IDs", async () => {
  const { rows } = await cl.fetch("suppliers", names, "", 5);
  const { meta: m, snaps } = C.loadMeta(C.dumpMeta(meta, new Map(rows.map(r => [r.key, r.values]))));
  const sheet = rows.map((r, i) => ({ row: i + 1, action: "", key: r.key, cells: m.columns.map((c, j) => C.toCell(c, r.values[j])) }));
  assert.strictEqual(sheet[0].cells[0], "300000003273000000");
  assert.deepStrictEqual(C.plan(m, sheet, snaps), []);
  sheet[0].cells[1] = "New name"; sheet[1].action = "EXCLUIR"; sheet[2].cells[4] = "25/12/2026"; sheet[3].cells[1] = "REJECT"; sheet[4].cells[0] = "1";
  sheet.push({ row: 6, action: "", key: "", cells: ["", "Created Co", "00077", "10,5", "", "sim", ""] });
  const ops = C.plan(m, sheet, snaps), out = [];
  assert.deepStrictEqual(C.summary(ops), { create: 1, update: 3, delete: 1, errors: 1 });
  await C.upload(cl, m, ops, snaps, (o, ok, t, r) => out.push([o.kind, ok, r]));
  assert.deepStrictEqual(out.map(x => x.slice(0, 2)), [["delete", true], ["update", true], ["update", true], ["update", false], ["create", true]]);
  assert.strictEqual(out[4][2].values[3], 10.5);
  await C.upload(cl, m, [{ row: 1, key: rows[0].key, kind: "update", body: { Supplier: "x" }, errors: [] }], snaps, (o, ok, t) => { assert(!ok); assert.match(t, /Conflict/); });
});
test("language", () => {
  globalThis.OpenADFdiPT = require("../libreoffice/pythonpath/openadfdi_pt.json");
  C.setLanguage("pt-BR"); assert.strictEqual(C.t("{0}: required", "X"), "X: obrigatório");
  const h = C.header(meta.columns); C.setLanguage("en-US");
  assert.strictEqual(C.header(meta.columns)[0], "Action"); assert(C.headerOk(h, meta.columns));
});
test("safeguards", async () => {
  const inert = { host: cl.host, request: async () => ({ SupplierId: "1", Supplier: "A", links: [{ rel: "self", href: "https://x/fscmRestApi/resources/11.13.18.05/suppliers/1" }] }) };
  const m2 = { ...meta, host: cl.host, columns: meta.columns.filter(c => c.name === "Supplier") };
  await C.upload(inert, m2, [{ row: 1, key: "suppliers/1", kind: "update", body: { Supplier: "B" }, errors: [] }], new Map([["suppliers/1", ["A"]]]),
    (o, ok, t) => { assert(!ok); assert.match(t, /did not change: Supplier/); });
  await assert.rejects(C.upload(cl, { ...meta, host: "https://other" }, [], new Map()), /sheet belongs/);
  await assert.rejects(new C.Client(tr, URL_, "demo", "x").describe("suppliers"), /rejected/);
  for (const u of ["http://x.com", "https://a@b.com", ""]) assert.throws(() => C.normalizeHost(u));
  assert.throws(() => C.checkKey("users/1", "suppliers"));
  assert.match(C.plan(meta, [{ row: 1, action: "", key: "", cells: [3.00000003273e17, "x", "", "", "", "", ""] }], new Map())[0].errors[0], /too long/);
  assert.deepStrictEqual(C.parse('{"a":"x:1234567890123456789","b":0.1234567890123456789}').a, "x:1234567890123456789");
});
