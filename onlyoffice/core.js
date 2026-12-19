/* OpenADFdi core in JavaScript. Mirrors libreoffice/pythonpath/openadfdi_core.py. */
(function (root) {
  "use strict";
  const BASE = "/fscmRestApi/resources/11.13.18.05/"; // DELETE/EXCLUIR accepted in any language
  const DELETE = ["DELETE", "EXCLUIR"];
  let pt = false;
  const setLanguage = code => { pt = /^pt/i.test(code || ""); }; // other languages: English
  const t = (text, ...a) => (pt && root.OpenADFdiPT && root.OpenADFdiPT[text] || text).replace(/\{(\d)\}/g, (_, i) => a[i]);
  const PAGE = 500, CELL_LIMIT = 32000;

  class FusionError extends Error { constructor(m, status) { super(m); this.status = status || 0; } }

  // Fusion IDs have 18 digits and do not fit in a Number: they are kept as text.
  const TOKEN = /"(?:[^"\\]|\\.)*"|-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?/g;
  const parse = s => JSON.parse(s.replace(TOKEN, t => /^-?\d{16,}$/.test(t) ? '"' + t + '"' : t));
  // ...and become numbers again in the request body.
  function bodyJson(body, columns) {
    const ints = new Set(columns.filter(c => !isText(c)).map(c => c.name));
    return "{" + Object.entries(body).map(([k, v]) => JSON.stringify(k) + ":" +
      (ints.has(k) && typeof v === "string" ? v : JSON.stringify(v))).join(",") + "}";
  }

  function normalizeHost(url) {
    url = url.trim();
    if (!url.includes("://")) url = "https://" + url;
    let u;
    try { u = new URL(url); } catch (e) { u = {}; }
    const local = u.hostname === "localhost" || u.hostname === "127.0.0.1";
    if (!u.hostname || u.username || !(u.protocol === "https:" || (u.protocol === "http:" && local)))
      throw new FusionError(t("Invalid URL: use https://your-environment.oraclecloud.com"));
    return u.origin;
  }
  function cleanResource(r) {
    const s = r.trim().replace(/^\/+|\/+$/g, "");
    if (!/^[A-Za-z0-9_.\-]+(\/[A-Za-z0-9_.,;=%\-]+)*$/.test(s) || s.includes(".."))
      throw new FusionError(t("Invalid resource: {0}. Example: suppliers", r));
    return s;
  }
  function checkKey(key, resource) {
    const rest = key.slice(resource.length + 1);
    if (!key.startsWith(resource + "/") || !rest || /[\/?#]|\.\./.test(rest))
      throw new FusionError(t("The row key does not belong to resource {0}", resource));
  }
  function keyFromHref(href, resource) {
    const path = href.replace(/^https?:\/\/[^\/]+/, "").split(/[?#]/)[0];
    const key = path.split("/resources/").slice(1).join("/resources/").split("/").slice(1).join("/");
    checkKey(key, resource);
    return key;
  }
  function errorText(raw) {
    let text = raw || "";
    try {
      const d = JSON.parse(raw);
      text = (d["o:errorDetails"] || []).map(x => x.detail || "").join("; ") || d.detail || d.title || raw;
    } catch (e) { /* plain text */ }
    return text.replace(/<[^>]+>/g, " ").replace(/\s+/g, " ").trim().slice(0, 400);
  }
  const base64 = s => btoa(String.fromCharCode(...new TextEncoder().encode(s)));

  class Client {
    /* transport({method,url,headers,body}) -> Promise<{status, text}> */
    constructor(transport, host, user, password, token) {
      this.transport = transport;
      this.host = normalizeHost(host);
      this.auth = token ? "Bearer " + token : "Basic " + base64((user || "") + ":" + (password || ""));
    }
    async request(method, path, params, body) {
      let url = this.host + BASE + path;
      if (params) url += "?" + Object.entries(params).map(p => p.map(encodeURIComponent).join("=")).join("&");
      const headers = { Authorization: this.auth, Accept: "application/json", "REST-Framework-Version": "2" };
      if (body !== undefined) headers["Content-Type"] = "application/vnd.oracle.adf.resourceitem+json";
      const r = await this.transport({ method, url, headers, body });
      if (!r.status) throw new FusionError(t("Network or certificate failure reaching {0}", this.host));
      if (r.status >= 300) {
        const text = errorText(r.text);
        const hint = { 401: t("User, password or token rejected"), 403: t("No permission for this resource"), 404: t("Resource or row not found") };
        throw new FusionError((hint[r.status] || "HTTP " + r.status) + (text ? ": " + text : ""), r.status < 400 ? 401 : r.status);
      }
      if (!r.text) return {};
      try { return parse(r.text); } catch (e) { throw new FusionError(t("Response is not JSON (login page?)"), 401); }
    }
    async describe(resource) {
      resource = cleanResource(resource);
      return parseDescribe(await this.request("GET", resource + "/describe"), resource);
    }
    async fetch(resource, names, q, limit, progress) {
      const rows = [];
      let more = true;
      while (more && rows.length < limit) {
        const p = { limit: Math.min(PAGE, limit - rows.length), offset: rows.length, fields: names.join(","), links: "self" };
        if (q) p.q = q;
        const page = await this.request("GET", resource, p), items = page.items || [];
        items.forEach(i => rows.push(toRow(i, names, resource)));
        more = !!page.hasMore && items.length > 0;
        if (progress) progress(rows.length);
      }
      return { rows, more };
    }
  }

  function toRow(item, names, resource) {
    const link = (item.links || []).find(l => l.rel === "self");
    if (!link) throw new FusionError(t("The resource did not return the row keys (self link)"));
    return { key: keyFromHref(link.href, resource), values: names.map(n => item[n] === undefined ? null : item[n]) };
  }
  function parseDescribe(doc, resource) {
    const res = doc.Resources || {}, all = Object.values(res);
    const node = res[resource.split("/").pop()] || (all.length === 1 ? all[0] : null);
    if (!node) throw new FusionError(t("Describe does not contain resource {0}", resource));
    const has = (part, m) => ((node[part] || {}).actions || []).some(a => a.method === m);
    return {
      resource,
      columns: (node.attributes || []).map(a => {
        const ch = a.allowChanges || "always";
        return { name: a.name, title: a.title || a.name, type: a.type || "string",
          mode: a.updatable === false || ch === "never" ? "ro" : ch === "inCreate" ? "create" : "rw",
          required: !!a.inputRequired, max: parseInt(a.maxLength || 0, 10) };
      }),
      can: { create: has("collection", "POST"), update: has("item", "PATCH"), delete: has("item", "DELETE") }
    };
  }
  function pickColumns(columns, wanted) {
    const names = [...new Set(wanted.split(",").map(s => s.trim()).filter(Boolean))];
    if (!names.length) return columns;
    const missing = names.filter(n => !columns.some(c => c.name === n));
    if (missing.length) throw new FusionError(t("Unknown columns: {0}", missing.join(", ")));
    return names.map(n => columns.find(c => c.name === n));
  }

  const isText = c => c.type !== "number" && c.type !== "integer";
  function toCell(c, v) {
    if (v === null || v === undefined) return "";
    if (typeof v === "object") return JSON.stringify(v);
    if (!isText(c) && typeof v === "number" && Math.abs(v) < 1e15) return v;
    return String(v);
  }
  function isoDate(y, m, d) {
    const x = new Date(Date.UTC(y, m - 1, d));
    return x.getUTCFullYear() === +y && x.getUTCMonth() === m - 1 && x.getUTCDate() === +d ? x.toISOString().slice(0, 10) : null;
  }
  function parseCell(c, cell) {
    if (cell === null || cell === undefined || cell === "") return null;
    const s = String(cell).trim();
    if (!isText(c)) {
      if (typeof cell === "number" && Math.abs(cell) >= 1e15) // the spreadsheet has already lost the last digits
        throw new Error(t("number too long for a numeric cell: format it as text and type it again"));
      const n = /^-?\d+,\d+$/.test(s) ? s.replace(",", ".") : s;
      if (!/^-?\d+(\.\d+)?([eE][+-]?\d+)?$/.test(n)) throw new Error(t("invalid number: {0}", cell));
      if (/^-?\d{16,}$/.test(n)) return n.replace(/^(-?)0+(?=\d)/, "$1");
      if (c.type === "integer" && !Number.isInteger(Number(n))) throw new Error(t("must be an integer: {0}", cell));
      return Number(n);
    }
    if (c.type === "boolean") {
      const b = s.toLowerCase();
      if (["true", "sim", "1", "verdadeiro"].includes(b)) return true;
      if (["false", "não", "nao", "0", "falso"].includes(b)) return false;
      throw new Error(t("use true or false: {0}", cell));
    }
    if (c.type === "date") {
      let m, d = null;
      if (/^\d+(\.\d+)?$/.test(s)) d = new Date(Date.UTC(1899, 11, 30) + Math.floor(+s) * 864e5).toISOString().slice(0, 10);
      else if ((m = /^(\d{4})-(\d\d?)-(\d\d?)$/.exec(s))) d = isoDate(m[1], m[2], m[3]);
      else if ((m = /^(\d\d?)\/(\d\d?)\/(\d{4})$/.exec(s))) d = isoDate(m[3], m[2], m[1]);
      if (!d) throw new Error(t("invalid date (YYYY-MM-DD or DD/MM/YYYY): {0}", cell));
      return d;
    }
    if (c.type === "datetime" && !/^\d{4}-\d\d-\d\dT\d\d:\d\d/.test(s))
      throw new Error(t("invalid date/time (YYYY-MM-DDTHH:MM:SS+00:00): {0}", cell));
    if (c.max && [...String(cell)].length > c.max) throw new Error(t("maximum of {0} characters", c.max));
    return String(cell);
  }
  function baseValue(c, v) { try { return parseCell({ ...c, max: 0 }, toCell(c, v)); } catch (e) { return v; } }

  function plan(meta, rows, snaps) {
    const ops = [], seen = new Set();
    for (const r of rows) {
      const key = String(r.key || "").trim(), action = String(r.action || "").trim().toUpperCase();
      if (!key && !action && r.cells.every(c => c === "" || c === null || c === undefined)) continue;
      const op = { row: r.row, key, kind: "", body: {}, errors: [] }, err = m => op.errors.push(m);
      if (action && !DELETE.includes(action)) err(t("Unknown action: {0} (use DELETE or leave blank)", action));
      if (key) {
        try { checkKey(key, meta.resource); } catch (e) { err(e.message); }
        if (seen.has(key)) err(t("duplicated row: clear column C of the copy to create a new record"));
        else if (!snaps.has(key)) err(t("unknown row: download the data again"));
        seen.add(key);
      }
      if (DELETE.includes(action)) {
        op.kind = "delete";
        if (!key) err(t("nothing to delete: the row does not exist in Fusion yet"));
      } else {
        op.kind = key ? "update" : "create";
        const old = snaps.get(key) || [];
        meta.columns.forEach((c, i) => {
          let v;
          if (key && String(toCell(c, old[i])) === String(r.cells[i] === null || r.cells[i] === undefined ? "" : r.cells[i])) return;
          try { v = parseCell(c, r.cells[i]); } catch (e) { return err(c.name + ": " + e.message); }
          if (v === (key ? baseValue(c, old[i]) : null)) return;
          if (c.mode === "ro") err(t("{0}: read-only", c.name));
          else if (c.mode === "create" && key) err(t("{0}: can only be set on creation", c.name));
          else if (v === null && c.required) err(t("{0}: required", c.name));
          else op.body[c.name] = v;
        });
        if (key && !Object.keys(op.body).length && !op.errors.length) continue;
      }
      if (!meta.can[op.kind]) err(t("the resource does not allow " + op.kind));
      ops.push(op);
    }
    return ops;
  }
  function summary(ops) {
    const n = k => ops.filter(o => o.kind === k && !o.errors.length).length;
    return { create: n("create"), update: n("update"), delete: n("delete"), errors: ops.filter(o => o.errors.length).length };
  }

  async function send(client, meta, op, snaps) {
    const names = meta.columns.map(c => c.name), body = () => bodyJson(op.body, meta.columns);
    if (op.key) {
      const now = await client.request("GET", op.key, { fields: names.join(","), links: "self" });
      const old = snaps.get(op.key);
      const changed = names.filter((n, i) => JSON.stringify(now[n] === undefined ? null : now[n]) !== JSON.stringify(old[i]));
      if (changed.length) throw new FusionError(t("Conflict: changed in Fusion since the download ({0}). Download again.", changed.join(", ")), 412);
    }
    if (op.kind === "delete") { await client.request("DELETE", op.key); return null; }
    const item = op.kind === "update" ? await client.request("PATCH", op.key, null, body())
                                      : await client.request("POST", meta.resource, null, body());
    if (op.kind === "update") { // HTTP success is not enough: getting the old value back means nothing was saved
      const old = snaps.get(op.key), kept = names.filter((n, i) => n in op.body && item[n] !== undefined && JSON.stringify(item[n]) === JSON.stringify(old[i]));
      if (kept.length) throw new FusionError(t("Fusion accepted the request but did not change: {0}", kept.join(", ")), 409);
    }
    return toRow(item, names, meta.resource);
  }
  async function upload(client, meta, ops, snaps, report) {
    if (client.host !== meta.host) throw new FusionError(t("The sheet belongs to {0}, but you are connected to {1}", meta.host, client.host));
    const order = { delete: 0, update: 1, create: 2 };
    for (const op of ops.filter(o => !o.errors.length).sort((a, b) => order[a.kind] - order[b.kind])) {
      let row;
      try { row = await send(client, meta, op, snaps); } catch (e) {
        if (!(e instanceof FusionError)) throw e;
        const msg = e.status ? e.message : t("UNCERTAIN: {0}. Check in Fusion before sending again.", e.message);
        await report(op, false, msg, null);
        if (!e.status || e.status === 401) throw new FusionError(t("Upload interrupted. {0}", msg), e.status);
        continue;
      }
      await report(op, true, t({ create: "Created", update: "Updated", delete: "Deleted" }[op.kind]), row);
    }
  }

  function dumpMeta(meta, snaps) {
    const { columns, ...conf } = meta;
    const left = [conf, ...columns].map(x => JSON.stringify(x)), right = [...snaps].map(([k, v]) => [k, JSON.stringify(v)]);
    if (right.some(r => r[1].length > CELL_LIMIT)) throw new FusionError(t("Row too large: choose fewer columns"));
    return Array.from({ length: Math.max(left.length, right.length) }, (_, i) => [left[i] || "", ...(right[i] || ["", ""])]);
  }
  function loadMeta(grid) {
    const meta = JSON.parse(grid[0][0]);
    meta.columns = grid.slice(1).filter(r => r[0]).map(r => JSON.parse(r[0]));
    return { meta, snaps: new Map(grid.filter(r => r[1]).map(r => [r[1], parse(r[2])])) };
  }
  const header = cols => [t("Action"), "Status", t("Key")].concat(cols.map(c => c.name + (c.required ? " *" : "")));
  // Columns A-C may be in another language: sheets are shared between users.
  const headerOk = (head, cols) => ["Action", "Ação"].includes(head[0]) && ["Key", "Chave"].includes(head[2]) &&
    header(cols).every((h, i) => i < 3 || h === head[i]);

  root.OpenADFdi = { Client, FusionError, pickColumns, plan, summary, upload, dumpMeta, loadMeta, toCell, isText, header, headerOk, t, setLanguage, normalizeHost, checkKey, parse };
})(typeof window === "undefined" ? globalThis : window);
