"""Simulated Fusion (ADF REST) for tests. python3 tests/mock_fusion.py [port]"""
import base64, json, sys, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

ROOT = "/fscmRestApi/resources/11.13.18.05/"
A = lambda n, t, ch="always", **k: dict(name=n, type=t, updatable=ch != "never", allowChanges=ch, **k)
ATTRS = [A("SupplierId", "integer", "never"), A("Supplier", "string", inputRequired=True, maxLength="20", title="Supplier"),
         A("SupplierNumber", "string", "inCreate"), A("CreditLimit", "number"), A("InactiveDate", "date"),
         A("OneTime", "boolean"), A("Status", "string", "never")]


def make(port=0, n=1203, verbose=False):
    db, log = {}, []
    for i in range(n):
        k = 300000003273000000 + i  # 18 digits: exceeds the precision of a double
        db[str(k)] = dict(SupplierId=k, Supplier="=Vendor %d" % i, SupplierNumber="%05d" % i, CreditLimit=i + .5,
                          InactiveDate="2026-12-31", OneTime=False, Status="ACTIVE")

    class H(BaseHTTPRequestHandler):
        # "demo" with no password exists because UI automation cannot type into password fields
        ok = ["Basic " + base64.b64encode(x).decode() for x in (b"demo:demo", b"demo:")] + ["Bearer tok"]

        def log_message(self, *a): pass

        def out(self, code, obj=None, etag=None, **h):
            b = b"" if obj is None else (obj if isinstance(obj, str) else json.dumps(obj)).encode()
            self.send_response(code)
            for k, v in h.items(): self.send_header(k, v)
            if etag: self.send_header("ETag", etag)
            self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)

        def handle_any(self):
            u = urlsplit(self.path); qs = {k: v[0] for k, v in parse_qs(u.query).items()}
            size = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(size)
            m = self.headers.get("X-HTTP-Method-Override") or self.command
            log.append((m, u.path, raw.decode()))
            if verbose: print(self.command + ("" if m == self.command else ">" + m), u.path[len(ROOT):], raw.decode(), flush=True)
            if u.path == "/stolen": return self.out(200, {})
            if self.headers.get("Authorization") not in self.ok:
                return self.out(401, "<html>no</html>")
            p = u.path[len(ROOT):]
            if p == "redirect": return self.out(302, None, Location="/stolen")
            if p == "suppliers/describe":
                act = lambda *ms: [{"name": x.lower(), "method": x} for x in ms]
                return self.out(200, {"Resources": {"suppliers": {"attributes": ATTRS, "collection": {"actions": act("GET", "POST")},
                                                                 "item": {"actions": act("GET", "PATCH", "DELETE")}}}})
            names = qs.get("fields", "").split(",") if qs.get("fields") else None
            def item(k):
                d = {a: v for a, v in db[k].items() if not names or a in names}
                d["links"] = [{"rel": "self", "href": "https://x:443" + ROOT + "suppliers/" + k}]
                return d
            if p == "suppliers" and m == "GET":
                ks = list(db); o, l = int(qs.get("offset", 0)), int(qs.get("limit", 25))
                return self.out(200, {"items": [item(k) for k in ks[o:o + l]], "hasMore": o + l < len(ks)})
            body = json.loads(raw) if raw else {}
            if body.get("Supplier") == "REJECT":
                return self.out(400, {"title": "Bad Request", "o:errorDetails": [{"detail": "Supplier rejected"}]})
            if p == "suppliers" and m == "POST":
                k = str(max(map(int, db), default=0) + 1)
                db[k] = dict({a["name"]: None for a in ATTRS}, **body, SupplierId=int(k), Status="ACTIVE")
                return self.out(201, item(k))
            k = p.split("/")[-1]
            if k not in db: return self.out(404, "not found")
            etag = '"%d"' % (hash(json.dumps(db[k])) & 0xffffffff)
            if m != "GET" and self.headers.get("If-Match", etag) != etag: return self.out(412, "changed")
            if m == "PATCH": db[k].update(body)
            if m == "DELETE": del db[k]; return self.out(204)
            return self.out(200, item(k), etag)
        do_GET = do_POST = do_PATCH = do_DELETE = handle_any

    s = ThreadingHTTPServer(("127.0.0.1", port), H)
    s.db, s.log = db, log
    return s


def start():
    s = make(); threading.Thread(target=s.serve_forever, daemon=True).start()
    return s, "http://127.0.0.1:%d" % s.server_port


if __name__ == "__main__":
    s = make(int(sys.argv[1]) if len(sys.argv) > 1 else 8765, 30, True)
    print("Simulated Fusion at http://127.0.0.1:%d  user demo / password demo  resource suppliers" % s.server_port, flush=True)
    s.serve_forever()
