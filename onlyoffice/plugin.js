/* OpenADFdi UI for ONLYOFFICE: panel, native HTTP and sheet. */
(function () {
  "use strict";
  const C = window.OpenADFdi, t = C.t, $ = id => document.getElementById(id);
  let client = null; // password/token kept in memory only, while the panel is open

  // Fusion sends no CORS headers; the desktop app offers a native request without that restriction.
  function transport(r) {
    if (window.AscSimpleRequest) return new Promise(done => {
      // responseStatus is the HTTP status; statusCode is an app-internal error (on timeout it makes up a 404).
      const end = e => done({ status: Number((e && e.responseStatus) || 0), text: (e && e.responseText) || "" });
      // The app drops the PATCH body (seen on 10.0/macOS); Oracle documents POST with this header.
      const patch = r.method === "PATCH", headers = patch ? { ...r.headers, "X-HTTP-Method-Override": "PATCH" } : r.headers;
      const o = { url: r.url, method: patch ? "POST" : r.method, headers, timeout: 90000, complete: end, error: end };
      if (r.body !== undefined) o.body = r.body;
      window.AscSimpleRequest.createRequest(o);
    });
    return fetch(r.url, { method: r.method, headers: r.headers, body: r.body, redirect: "error" })
      .then(async x => ({ status: x.status, text: await x.text() }), () => ({ status: 0, text: "" }));
  }

  // fn runs inside the editor and only sees Asc.scope. It must return something: an exception in there arrives here as undefined.
  function sheetCall(scope, fn) {
    return new Promise((done, fail) => {
      Asc.scope = { a: scope };
      window.Asc.plugin.callCommand(fn, false, true, r =>
        r === undefined || r === null ? fail(new C.FusionError(t("The spreadsheet rejected the operation: check the sheet before continuing"))) : done(r));
    });
  }

  const readActive = () => sheetCall({}, function () {
    function grid(s) {
      var v = s.GetUsedRange().GetValue2();
      return Array.isArray(v) ? v : [[v]];
    }
    var s = Api.GetActiveSheet(), name = s.GetName(), m = Api.GetSheet("~" + name);
    return JSON.stringify({ name: name, data: grid(s), meta: m ? grid(m) : null });
  });

  async function current() {
    const r = JSON.parse(await readActive());
    if (!r.meta) throw new C.FusionError(t("This sheet was not downloaded by OpenADFdi (or was renamed)"));
    const { meta, snaps } = C.loadMeta(r.meta);
    if (!C.headerOk(r.data[0], meta.columns)) throw new C.FusionError(t("The header changed: do not move, delete or rename columns"));
    const rows = r.data.slice(1).map((x, i) => ({ row: i + 1, action: x[0], key: x[2], cells: meta.columns.map((_, j) => x[j + 3]) }));
    return { name: r.name, meta, snaps, rows };
  }

  async function load(meta, name) {
    const cols = meta.columns;
    const { rows, more } = await client.fetch(meta.resource, cols.map(c => c.name), meta.q, meta.limit, n => say(t("Downloading from Fusion...") + " " + n));
    const snaps = new Map(rows.map(r => [r.key, r.values]));
    const metaGrid = C.dumpMeta(meta, snaps); // fails before touching the sheet
    await sheetCall({
      name, base: meta.resource.split("/").pop().slice(0, 26), head: C.header(cols), meta: metaGrid,
      data: rows.map(r => ["", "", r.key].concat(cols.map((c, i) => C.toCell(c, r.values[i])))),
      text: cols.map((c, i) => C.isText(c) || rows.some(r => typeof r.values[i] === "string")), // includes long IDs
      ro: cols.map(c => c.mode === "ro")
    }, function () {
      var a = Asc.scope.a, name = a.name, i, s;
      function put(s, r0, grid) {
        if (!grid.length) return;
        s.GetRange(s.GetRangeByNumber(r0, 0), s.GetRangeByNumber(r0 + grid.length - 1, grid[0].length - 1)).SetValue(grid);
      }
      function col(s, c, r0, r1) { return s.GetRange(s.GetRangeByNumber(r0, c), s.GetRangeByNumber(r1, c)); }
      if (name) { s = Api.GetSheet(name); s.GetUsedRange().Clear(); } else {
        name = a.base;
        for (i = 2; Api.GetSheet(name) || Api.GetSheet("~" + name); i++) name = a.base + " " + i;
        // Helper sheet first: SetVisible does not redraw the tabs, but the next AddSheet does.
        Api.AddSheet("~" + name); Api.GetSheet("~" + name).SetVisible(false);
        Api.AddSheet(name); s = Api.GetSheet(name);
      }
      var last = Math.max(a.data.length + 1000, 2000), m = Api.GetSheet("~" + name);
      // Text format before the value: keeps leading zeros and stops "=..." from becoming a formula.
      col(s, 2, 0, last).SetNumberFormat("@");
      a.text.forEach(function (t, i) { if (t) col(s, i + 3, 0, last).SetNumberFormat("@"); });
      put(s, 0, [a.head]);
      put(s, 1, a.data);
      var grey = Api.CreateColorFromRGB(231, 233, 236), blue = Api.CreateColorFromRGB(207, 226, 243);
      a.head.forEach(function (_, i) { s.GetRangeByNumber(0, i).SetBold(true); });
      a.ro.forEach(function (ro, i) {
        s.GetRangeByNumber(0, i + 3).SetFillColor(ro ? grey : blue);
        if (ro && a.data.length) col(s, i + 3, 1, a.data.length).SetFillColor(grey);
        s.SetColumnWidth(i + 3, 21);
      });
      s.SetColumnWidth(1, 30);
      s.GetRange("C1").GetEntireColumn ? s.GetRange("C1").GetEntireColumn().SetHidden(true) : s.SetColumnWidth(2, 0);
      m.GetUsedRange().Clear();
      m.GetRange("A1:C" + a.meta.length).SetNumberFormat("@");
      put(m, 0, a.meta);
      s.SetActive();
      return name;
    });
    say(t("{0} row(s) downloaded.", rows.length) + (more ? " " + t("There are more in Fusion: raise the maximum or use a filter.") : ""));
  }

  const COLORS = { ok: [217, 234, 211], bad: [249, 214, 213], todo: [207, 226, 243] };
  const paint = (name, items, clear) => sheetCall({ name, items, clear }, function () {
    var a = Asc.scope.a, s = Api.GetSheet(a.name);
    if (a.clear) s.GetRange("B2:B" + Math.max(2, a.clear + 1)).Clear();
    a.items.forEach(function (x) {
      var c = s.GetRangeByNumber(x.row, 1);
      c.SetNumberFormat("@"); c.SetValue(x.text);
      c.SetFillColor(Api.CreateColorFromRGB(x.rgb[0], x.rgb[1], x.rgb[2]));
      if (x.cells) x.cells.forEach(function (v, i) { 
        var d = s.GetRangeByNumber(x.row, i + 2);
        if (typeof v === "string" && v) d.SetNumberFormat("@");
        d.SetValue(v);
      });
      if (x.gone) s.GetRangeByNumber(x.row, 0).SetValue("");
    });
    return true;
  });
  const saveMeta = (name, meta, snaps) => sheetCall({ name, grid: C.dumpMeta(meta, snaps) }, function () {
    var a = Asc.scope.a, m = Api.GetSheet("~" + a.name);
    m.GetUsedRange().Clear();
    var r = m.GetRange("A1:C" + a.grid.length);
    r.SetNumberFormat("@"); r.SetValue(a.grid);
    return true;
  });
  const LABEL = { create: "Will be created", update: "Will be updated", delete: "Will be deleted" };
  const mark = (cur, ops) => paint(cur.name, ops.map(o => ({
    row: o.row, text: o.errors.join("; ") || t(LABEL[o.kind]), rgb: o.errors.length ? COLORS.bad : COLORS.todo })), cur.rows.length);
  const describe = s => t("Create: {0} · Update: {1} · Delete: {2} · With errors (not sent): {3}", s.create, s.update, s.delete, s.errors);

  // ---------- panel ----------

  function say(text, bad) { $("msg").textContent = text; $("msg").className = bad ? "bad" : ""; }
  // window.confirm is not reliable inside the desktop app panel.
  function ask(text) {
    $("ask-text").textContent = text;
    $("ask").hidden = false;
    $("yes").focus();
    return new Promise(done => {
      $("yes").onclick = () => { $("ask").hidden = true; done(true); };
      $("no").onclick = () => { $("ask").hidden = true; done(false); };
    });
  }
  function needClient(meta) {
    if (!client) throw new C.FusionError(t("Connect first"));
    if (meta && meta.host !== client.host) throw new C.FusionError(t("The sheet belongs to {0}, but you are connected to {1}", meta.host, client.host));
  }

  const actions = {
    async connect() {
      client = new C.Client(transport, $("host").value, $("user").value.trim(), $("password").value, $("token").value.trim());
      $("password").value = $("token").value = "";
      try { localStorage.setItem("openadfdi", JSON.stringify({ host: client.host, user: $("user").value.trim() })); } catch (e) { /* optional */ }
      $("login").open = false;
      $("login-title").textContent = t("Connection: {0}", client.host.replace("https://", ""));
      say(t("Ready. Credentials are checked on the first download and are never saved."));
    },
    async download() {
      needClient();
      const limit = parseInt($("limit").value, 10);
      if (!(limit > 0)) throw new C.FusionError(t("Maximum rows must be a number"));
      const meta = await client.describe($("resource").value);
      meta.columns = C.pickColumns(meta.columns, $("columns").value);
      Object.assign(meta, { host: client.host, q: $("q").value.trim(), limit });
      await load(meta, null);
    },
    async refresh() {
      const cur = await current();
      needClient(cur.meta);
      const n = C.plan(cur.meta, cur.rows, cur.snaps).length;
      if (n && !await ask(t("{0} row(s) with unsent changes will be lost. Continue?", n))) return say(t("Cancelled."));
      await load(cur.meta, cur.name);
    },
    async validate() {
      const cur = await current(), ops = C.plan(cur.meta, cur.rows, cur.snaps);
      await mark(cur, ops);
      say(ops.length ? describe(C.summary(ops)) : t("No changes."));
    },
    async upload() {
      const cur = await current(), { meta, snaps } = cur;
      needClient(meta);
      const ops = C.plan(meta, cur.rows, snaps), s = C.summary(ops), total = s.create + s.update + s.delete;
      await mark(cur, ops);
      if (!total) return say(ops.length ? describe(s) : t("No changes."));
      if (!await ask(t("Send \"{0}\" to {1}?", cur.name, client.host) + " " + describe(s))) return say(t("Cancelled."));
      let done = 0, fails = 0;
      await C.upload(client, meta, ops, snaps, async (op, ok, text, row) => {
        done++; if (!ok) fails++;
        say(t("Sending to Fusion...") + " " + done + "/" + total);
        if (ok) {
          if (op.key) snaps.delete(op.key);
          if (row) snaps.set(row.key, row.values);
        }
        await paint(cur.name, [{ row: op.row, text, rgb: ok ? COLORS.ok : COLORS.bad, gone: ok && !row,
          cells: ok ? (row ? [row.key].concat(meta.columns.map((c, i) => C.toCell(c, row.values[i]))) : [""].concat(meta.columns.map(() => ""))) : null }]);
        if (ok) await saveMeta(cur.name, meta, snaps); // after every row: nothing is sent twice
      });
      say(t("{0} sent, {1} failed, {2} not sent due to validation errors. See the Status column.", done - fails, fails, s.errors), fails > 0);
    }
  };

  function setup() {
    const lang = (window.Asc.plugin.info && window.Asc.plugin.info.lang) || navigator.language;
    C.setLanguage(lang);
    document.documentElement.lang = /^pt/i.test(lang) ? "pt-BR" : "en";
    document.querySelectorAll("[data-t]").forEach(e => { e.textContent = t(e.textContent); });
    try { const p = JSON.parse(localStorage.getItem("openadfdi") || "{}"); $("host").value = p.host || ""; $("user").value = p.user || ""; } catch (e) { /* optional */ }
    const buttons = document.querySelectorAll("button[data-do]");
    buttons.forEach(b => b.onclick = async () => {
      buttons.forEach(x => x.disabled = true);
      say(t("Working..."));
      try { await actions[b.dataset.do](); } catch (e) { say(e.message || String(e), true); }
      buttons.forEach(x => x.disabled = false);
    });
  }
  let ready = false;
  window.Asc.plugin.init = function () { if (!ready) { ready = true; setup(); } };
  window.Asc.plugin.button = function () { this.executeCommand("close", ""); };
})();
