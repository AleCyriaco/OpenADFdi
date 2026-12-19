import os, sys, unittest
H = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [H, os.path.join(H, "..", "libreoffice", "pythonpath")]
import mock_fusion
import openadfdi_core as c


class T(unittest.TestCase):
    def setUp(self):
        self.s, self.url = mock_fusion.start()
        self.cl = c.Client(self.url, "demo", "demo")
        self.meta = self.cl.describe("suppliers"); self.meta["host"] = self.cl.host
        self.names = [x["name"] for x in self.meta["columns"]]
    def tearDown(self): self.s.shutdown(); self.s.server_close()

    def sheet(self, n=5):
        rows, _ = self.cl.fetch("suppliers", self.names, limit=n)
        self.snaps = {r["key"]: r["values"] for r in rows}
        return [{"row": i + 1, "action": "", "key": r["key"],
                 "cells": [c.to_cell(k, v) for k, v in zip(self.meta["columns"], r["values"])]} for i, r in enumerate(rows)]
    def run_up(self, rows):
        out = []
        ops = c.plan(self.meta, rows, self.snaps)
        c.upload(self.cl, self.meta, ops, self.snaps, lambda o, ok, m, r: out.append((o["kind"], ok, m, r)))
        return ops, out

    def test_paging_and_roundtrip(self):
        rows, more = self.cl.fetch("suppliers", self.names, limit=5000)
        self.assertEqual((len(rows), more), (1203, False))
        rows = self.sheet(); self.assertEqual(c.plan(self.meta, rows, self.snaps), [])
        meta, snaps = c.load_meta(c.dump_meta(self.meta, self.snaps))
        self.assertEqual((meta, snaps), (self.meta, self.snaps))

    def test_crud_survives_sort(self):
        rows = self.sheet()
        rows[0]["cells"][1] = "New name"; rows[1]["action"] = "excluir"; rows[2]["cells"][4] = "25/12/2026"
        rows.append({"row": 9, "action": "", "key": "", "cells": ["", "Created Co", "00077", 10.0, "", "sim", ""]})
        rows.reverse()
        _, out = self.run_up(rows)
        self.assertTrue(all(x[1] for x in out), out); self.assertEqual([x[0] for x in out], ["delete", "update", "update", "create"])
        db = list(self.s.db.values())
        self.assertEqual(db[0]["Supplier"], "New name"); self.assertEqual(db[1]["InactiveDate"], "2026-12-25")
        self.assertEqual((db[-1]["SupplierNumber"], db[-1]["OneTime"]), ("00077", True))

    def test_validation(self):
        rows = self.sheet()
        rows[0]["cells"][0] = "1"; rows[1]["cells"][2] = "x"; rows[2]["cells"][1] = "y" * 21
        rows[3]["cells"][3] = "abc"; rows[4]["cells"][1] = ""
        rows.append(dict(rows[0], row=8, cells=list(rows[0]["cells"])))
        ops = c.plan(self.meta, rows, self.snaps)
        self.assertEqual(c.summary(ops)["errors"], 6)
        with self.assertRaises(ValueError): c.parse_cell(self.meta["columns"][0], 3.00000003273e17)

    def test_conflict_error_and_partial(self):
        rows = self.sheet()
        for r in rows[:3]: r["cells"][1] = "Mine"
        rows[1]["cells"][1] = "REJECT"
        list(self.s.db.values())[0]["CreditLimit"] = 99
        _, out = self.run_up(rows)
        self.assertEqual([x[1] for x in out], [False, False, True])
        self.assertIn("Conflict", out[0][2]); self.assertIn("Supplier rejected", out[1][2])

    def test_language(self):
        import glob, re
        used = set()
        for f in glob.glob(os.path.join(H, "..", "libreoffice", "**", "*.py"), recursive=True) + glob.glob(os.path.join(H, "..", "onlyoffice", "*.js")):
            used |= set(re.findall(r'\bt\("((?:[^"\\]|\\.)*)"[,)]', open(f, encoding="utf-8").read()))
        html = open(os.path.join(H, "..", "onlyoffice", "index.html"), encoding="utf-8").read()
        used |= set(re.findall(r"data-t>([^<]+)<", html))
        used = {u.replace('\\"', '"') for u in used}
        self.assertGreater(len(used), 60); self.assertEqual(used - set(c._PT), set())
        cols = self.meta["columns"]; en = c.header(cols)
        c.set_language("pt-BR"); pt = c.header(cols); ok = c.header_ok(en, cols); c.set_language("de")
        self.assertEqual((en[0], pt[0], c.t("Key")), ("Action", "Ação", "Key"))
        self.assertTrue(ok and c.header_ok(pt, cols))

    def test_security(self):
        rows = self.sheet(); rows[0]["cells"][1] = "z"; rows[1]["cells"][1] = "z"
        ops = c.plan(self.meta, rows, self.snaps)
        with self.assertRaises(c.FusionError): c.upload(self.cl, dict(self.meta, host="https://other"), ops, self.snaps, None)
        bad = c.Client(self.url, "demo", "wrong"); self.s.log.clear(); seen = []
        with self.assertRaises(c.FusionError): c.upload(bad, self.meta, ops, self.snaps, lambda *a: seen.append(a))
        self.assertEqual((len(self.s.log), len(seen)), (1, 1))
        with self.assertRaises(c.FusionError): self.cl.request("GET", "redirect")
        self.assertNotIn("/stolen", [x[1] for x in self.s.log])
        for u in ("http://x.com", "https://a@b.com", ""):
            with self.assertRaises(c.FusionError): c.normalize_host(u)
        for k in ("users/1", "suppliers/1/child/x", "suppliers/../x"):
            with self.assertRaises(c.FusionError): c.check_key(k, "suppliers")


if __name__ == "__main__": unittest.main()
