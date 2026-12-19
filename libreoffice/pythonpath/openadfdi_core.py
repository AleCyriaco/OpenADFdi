"""Nucleo do OpenADFdi (sem UNO): REST do Fusion, validacao e envio. So stdlib."""
import base64
import datetime as dt
import json
import os
import re
import ssl
import urllib.error
import urllib.parse
import urllib.request

BASE = "/fscmRestApi/resources/11.13.18.05/"
DELETE = ("DELETE", "EXCLUIR")  # aceitos em qualquer idioma
PAGE = 500
CELL_LIMIT = 32000


with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "openadfdi_pt.json"), encoding="utf-8") as _f:
    _PT = json.load(_f)
_lang = {"pt": False}


def set_language(code):
    """pt* usa portugues; qualquer outro idioma usa ingles."""
    _lang["pt"] = (code or "").lower().startswith("pt")


def t(text, *args):
    return (_PT.get(text, text) if _lang["pt"] else text).format(*args)


def header(cols):
    return [t("Action"), "Status", t("Key")] + [c["name"] + (" *" if c["required"] else "") for c in cols]


def header_ok(head, cols):
    """Colunas A-C podem estar em outro idioma: a planilha circula entre usuarios."""
    return list(head[3:]) == header(cols)[3:] and head[0] in ("Action", "Ação") and head[2] in ("Key", "Chave")


class FusionError(Exception):
    def __init__(self, message, status=0):
        super().__init__(message)
        self.status = status


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    # Seguir o redirect mandaria o cabecalho Authorization para outro host.
    def redirect_request(self, *a, **k):
        return None


def normalize_host(url):
    url = url.strip()
    if "://" not in url:
        url = "https://" + url
    p = urllib.parse.urlsplit(url)
    local = p.hostname in ("localhost", "127.0.0.1")
    if not p.hostname or p.username or not (p.scheme == "https" or (p.scheme == "http" and local)):
        raise FusionError(t("Invalid URL: use https://your-environment.oraclecloud.com"))
    port = "" if p.port in (None, 443) else ":%d" % p.port
    return "%s://%s%s" % (p.scheme, p.hostname.lower(), port)


def clean_resource(resource):
    r = resource.strip().strip("/")
    if not re.fullmatch(r"[A-Za-z0-9_.\-]+(/[A-Za-z0-9_.,;=%\-]+)*", r) or ".." in r:
        raise FusionError(t("Invalid resource: {0}. Example: suppliers", resource))
    return r


def key_from_href(href, resource):
    """Chave = caminho do link self relativo a BASE; recusa link de outro recurso."""
    path = urllib.parse.urlsplit(href).path
    key = path.split("/resources/", 1)[-1].split("/", 1)[-1]
    check_key(key, resource)
    return key


def check_key(key, resource):
    rest = key[len(resource) + 1:]
    if not key.startswith(resource + "/") or not rest or "/" in rest or "?" in rest or "#" in rest or ".." in rest:
        raise FusionError(t("The row key does not belong to resource {0}", resource))


def _ssl_context():
    ctx = ssl.create_default_context()
    # O Python embutido do LibreOffice no macOS pode vir sem as CAs do sistema.
    if not ctx.cert_store_stats()["x509_ca"] and os.path.exists("/etc/ssl/cert.pem"):
        ctx.load_verify_locations("/etc/ssl/cert.pem")
    return ctx


def error_text(raw):
    try:
        data = json.loads(raw)
        details = data.get("o:errorDetails") or []
        text = "; ".join(d.get("detail", "") for d in details) or data.get("detail") or data.get("title") or raw
    except (ValueError, AttributeError):
        text = raw
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", text)).strip()[:400]


class Client:
    def __init__(self, host, user="", password="", token="", timeout=90):
        self.host = normalize_host(host)
        if token:
            self.auth = "Bearer " + token
        else:
            self.auth = "Basic " + base64.b64encode(("%s:%s" % (user, password)).encode()).decode()
        self.timeout = timeout
        self._open = urllib.request.build_opener(
            _NoRedirect, urllib.request.HTTPSHandler(context=_ssl_context())).open

    def request(self, method, path, params=None, body=None, headers=None):
        url = self.host + BASE + path
        if params:
            url += "?" + urllib.parse.urlencode(params)
        h = {"Authorization": self.auth, "Accept": "application/json", "REST-Framework-Version": "2"}
        h.update(headers or {})
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            h["Content-Type"] = "application/vnd.oracle.adf.resourceitem+json"
        req = urllib.request.Request(url, data=data, headers=h, method=method)
        try:
            with self._open(req, timeout=self.timeout) as r:
                raw = r.read().decode("utf-8")
                etag = r.headers.get("ETag")
        except urllib.error.HTTPError as e:
            if 300 <= e.code < 400:
                raise FusionError(t("Fusion redirected to a login page (SSO). Use an access token."), 401)
            text = error_text(e.read().decode("utf-8", "replace"))
            hint = {401: t("User, password or token rejected"), 403: t("No permission for this resource"),
                    404: t("Resource or row not found")}.get(e.code, "HTTP %d" % e.code)
            raise FusionError(hint + (": " + text if text else ""), e.code)
        except (urllib.error.URLError, OSError) as e:
            raise FusionError(t("Network failure: {0}", getattr(e, "reason", e)))
        if not raw:
            return {}, etag
        try:
            return json.loads(raw), etag
        except ValueError:
            raise FusionError(t("Response is not JSON (login page?)"), 401)

    def describe(self, resource):
        resource = clean_resource(resource)
        return parse_describe(self.request("GET", resource + "/describe")[0], resource)

    def fetch(self, resource, names, q="", limit=500, progress=None):
        """Devolve (linhas, ha_mais). Cada linha: {"key", "values"}."""
        out, more = [], True
        while more and len(out) < limit:
            params = {"limit": min(PAGE, limit - len(out)), "offset": len(out),
                      "fields": ",".join(names), "links": "self"}
            if q:
                params["q"] = q
            page = self.request("GET", resource, params)[0]
            items = page.get("items", [])
            out += [to_row(i, names, resource) for i in items]
            more = bool(page.get("hasMore")) and bool(items)
            if progress:
                progress(len(out))
        return out, more


def to_row(item, names, resource):
    href = next((l["href"] for l in item.get("links", []) if l.get("rel") == "self"), None)
    if not href:
        raise FusionError(t("The resource did not return the row keys (self link)"))
    return {"key": key_from_href(href, resource), "values": [item.get(n) for n in names]}


def parse_describe(doc, resource):
    res = doc.get("Resources", {})
    node = res.get(resource.split("/")[-1]) or (next(iter(res.values())) if len(res) == 1 else None)
    if not node:
        raise FusionError(t("Describe does not contain resource {0}", resource))
    methods = lambda part: {a.get("method") for a in node.get(part, {}).get("actions", [])}
    coll, item = methods("collection"), methods("item")
    cols = []
    for a in node.get("attributes", []):
        ch = a.get("allowChanges", "always")
        mode = "ro" if not a.get("updatable", True) or ch == "never" else "create" if ch == "inCreate" else "rw"
        cols.append({"name": a["name"], "title": a.get("title") or a["name"], "type": a.get("type", "string"),
                     "mode": mode, "required": bool(a.get("inputRequired")),
                     "max": int(a.get("maxLength") or 0)})
    return {"resource": resource, "columns": cols,
            "can": {"create": "POST" in coll, "update": "PATCH" in item, "delete": "DELETE" in item}}


def pick_columns(columns, wanted):
    names = [w.strip() for w in wanted.split(",") if w.strip()]
    if not names:
        return columns
    by = {c["name"]: c for c in columns}
    missing = [n for n in names if n not in by]
    if missing:
        raise FusionError(t("Unknown columns: {0}", ", ".join(missing)))
    return [by[n] for n in dict.fromkeys(names)]


# ---------- celulas ----------

def is_text(col):
    return col["type"] not in ("number", "integer")


def text_columns(cols, rows):
    """Colunas gravadas como texto: as nao numericas e as que tem inteiros longos."""
    return [is_text(c) or any(isinstance(to_cell(c, r["values"][i]), str) and r["values"][i] is not None for r in rows)
            for i, c in enumerate(cols)]


def to_cell(col, v):
    if v is None:
        return ""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (dict, list)):
        return json.dumps(v, ensure_ascii=False)
    if not is_text(col) and isinstance(v, (int, float)) and abs(v) < 1e15:
        return float(v)
    return str(v)  # inteiros longos viram texto: a planilha so guarda 15 digitos


def parse_cell(col, cell):
    """Valor da celula -> valor JSON. ValueError com mensagem para o usuario."""
    if cell is None or cell == "":
        return None
    kind = col["type"]
    if kind in ("number", "integer"):
        if isinstance(cell, str):
            s = cell.strip()
            if re.fullmatch(r"-?\d+,\d+", s):
                s = s.replace(",", ".")
            if not re.fullmatch(r"-?\d+(\.\d+)?([eE][+-]?\d+)?", s):
                raise ValueError(t("invalid number: {0}", cell))
            n = int(s) if re.fullmatch(r"-?\d+", s) else float(s)
        else:
            n = cell
            if abs(n) >= 1e15:  # a planilha ja perdeu os ultimos digitos
                raise ValueError(t("number too long for a numeric cell: format it as text and type it again"))
        if isinstance(n, float) and n.is_integer():
            n = int(n)
        if kind == "integer" and not isinstance(n, int):
            raise ValueError(t("must be an integer: {0}", cell))
        return n
    if kind == "boolean":
        s = str(cell).strip().lower()
        if s in ("true", "sim", "1", "1.0", "verdadeiro"):
            return True
        if s in ("false", "não", "nao", "0", "0.0", "falso"):
            return False
        raise ValueError(t("use true or false: {0}", cell))
    if kind == "date":
        if isinstance(cell, (int, float)):
            return (dt.date(1899, 12, 30) + dt.timedelta(days=int(cell))).isoformat()
        s = str(cell).strip()
        for f in ("%Y-%m-%d", "%d/%m/%Y"):
            try:
                return dt.datetime.strptime(s, f).date().isoformat()
            except ValueError:
                pass
        raise ValueError(t("invalid date (YYYY-MM-DD or DD/MM/YYYY): {0}", cell))
    if isinstance(cell, float) and cell.is_integer():
        cell = int(cell)
    s = str(cell)
    if kind == "datetime" and not re.match(r"\d{4}-\d\d-\d\dT\d\d:\d\d", s):
        raise ValueError(t("invalid date/time (YYYY-MM-DDTHH:MM:SS+00:00): {0}", s))
    if col["max"] and len(s) > col["max"]:
        raise ValueError(t("maximum of {0} characters", col["max"]))
    return s


def _base(col, v):
    """Valor original normalizado do mesmo jeito que a celula."""
    try:
        return parse_cell(dict(col, max=0), to_cell(col, v))
    except ValueError:
        return v


# ---------- plano e envio ----------

def plan(meta, rows, snaps):
    """rows: [{"row","action","key","cells"}]. Devolve so linhas com algo a fazer ou com erro."""
    ops, seen = [], set()
    cols, can = meta["columns"], meta["can"]
    for r in rows:
        key, action = str(r["key"]).strip(), str(r["action"]).strip().upper()
        if not key and not action and all(c in ("", None) for c in r["cells"]):
            continue
        op = {"row": r["row"], "key": key, "kind": "", "body": {}, "errors": []}
        err = op["errors"].append
        if action and action not in DELETE:
            err(t("Unknown action: {0} (use DELETE or leave blank)", action))
        if key:
            try:
                check_key(key, meta["resource"])
            except FusionError as e:
                err(str(e))
            if key in seen:
                err(t("duplicated row: clear column C of the copy to create a new record"))
            elif key not in snaps:
                err(t("unknown row: download the data again"))
            seen.add(key)
        if action in DELETE:
            op["kind"] = "delete"
            if not key:
                err(t("nothing to delete: the row does not exist in Fusion yet"))
        else:
            op["kind"] = "update" if key else "create"
            old = snaps.get(key) or [None] * len(cols)
            for c, cell, before in zip(cols, r["cells"], old):
                if key and to_cell(c, before) == cell:
                    continue
                try:
                    v = parse_cell(c, cell)
                except ValueError as e:
                    err("%s: %s" % (c["name"], e))
                    continue
                if v == (_base(c, before) if key else None):
                    continue
                if c["mode"] == "ro":
                    err(t("{0}: read-only", c["name"]))
                elif c["mode"] == "create" and key:
                    err(t("{0}: can only be set on creation", c["name"]))
                elif v is None and c["required"]:
                    err(t("{0}: required", c["name"]))
                else:
                    op["body"][c["name"]] = v
            if key and not op["body"] and not op["errors"]:
                continue
        if not can.get(op["kind"]):
            err(t("the resource does not allow " + op["kind"]))
        ops.append(op)
    return ops


def summary(ops):
    n = lambda k: sum(1 for o in ops if o["kind"] == k and not o["errors"])
    return {"create": n("create"), "update": n("update"), "delete": n("delete"),
            "errors": sum(1 for o in ops if o["errors"])}


def send(client, meta, op, snaps):
    """Executa uma operacao. Devolve a linha nova ({"key","values"}) ou None se excluida."""
    names = [c["name"] for c in meta["columns"]]
    res, headers = meta["resource"], {}
    if op["key"]:
        now, etag = client.request("GET", op["key"], {"fields": ",".join(names), "links": "self"})
        changed = [n for n, v, old in zip(names, (now.get(n) for n in names), snaps[op["key"]]) if v != old]
        if changed:
            raise FusionError(t("Conflict: changed in Fusion since the download ({0}). Download again.", ", ".join(changed)), 412)
        if etag:
            headers["If-Match"] = etag
    if op["kind"] == "delete":
        client.request("DELETE", op["key"], headers=headers)
        return None
    if op["kind"] == "update":
        item = client.request("PATCH", op["key"], body=op["body"], headers=headers)[0]
        # sucesso HTTP nao basta: o valor antigo de volta significa que nada foi gravado
        kept = [n for n, old in zip(names, snaps[op["key"]]) if n in op["body"] and n in item and item[n] == old]
        if kept:
            raise FusionError(t("Fusion accepted the request but did not change: {0}", ", ".join(kept)), 409)
    else:
        item = client.request("POST", res, body=op["body"])[0]
    return to_row(item, names, res)


def upload(client, meta, ops, snaps, report):
    """report(op, ok, mensagem, linha). Para no primeiro 401 para nao bloquear o usuario."""
    if client.host != meta["host"]:
        raise FusionError(t("The sheet belongs to {0}, but you are connected to {1}", meta["host"], client.host))
    order = {"delete": 0, "update": 1, "create": 2}
    for op in sorted((o for o in ops if not o["errors"]), key=lambda o: order[o["kind"]]):
        try:
            row = send(client, meta, op, snaps)
        except FusionError as e:
            msg = str(e)
            if e.status == 0:
                msg = t("UNCERTAIN: {0}. Check in Fusion before sending again.", msg)
            report(op, False, msg, None)
            if e.status in (0, 401):
                raise FusionError(t("Upload interrupted. {0}", msg), e.status)
        else:
            report(op, True, t({"create": "Created", "update": "Updated", "delete": "Deleted"}[op["kind"]]), row)


def dump_meta(meta, snaps):
    """Celulas da folha oculta: coluna A = config + colunas; B/C = chave e original."""
    left = [json.dumps({k: v for k, v in meta.items() if k != "columns"})] + [json.dumps(c) for c in meta["columns"]]
    right = [(k, json.dumps(v)) for k, v in snaps.items()]
    if any(len(v) > CELL_LIMIT for _, v in right):
        raise FusionError(t("Row too large: choose fewer columns"))
    n = max(len(left), len(right))
    left += [""] * (n - len(left))
    right += [("", "")] * (n - len(right))
    return [(a, b, c) for a, (b, c) in zip(left, right)]


def load_meta(grid):
    meta = json.loads(grid[0][0])
    meta["columns"] = [json.loads(r[0]) for r in grid[1:] if r[0]]
    return meta, {r[1]: json.loads(r[2]) for r in grid if r[1]}
