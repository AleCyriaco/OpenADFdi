"""Test in the real Calc. Runs as a macro inside LibreOffice (see lo_test.sh): on macOS the
bundled Python can only be started by LibreOffice itself. Installing the .oxt is not covered:
on 26.8.3 for macOS, unopkg does not register Python extensions."""
import os, sys, time, traceback
ROOT, TMP = os.environ["OADFDI_ROOT"], os.environ["OADFDI_TMP"]
sys.path[:0] = [ROOT + "/tests", ROOT + "/libreoffice", ROOT + "/libreoffice/pythonpath"]
import uno
from com.sun.star.beans import PropertyValue


def print(*a):
    with open(TMP + "/log", "a", encoding="utf-8") as f:
        f.write(" ".join(map(str, a)) + "\n")


def run(*_):
    try:
        main(uno.getComponentContext())
        print("ALL OK")
    except BaseException:
        print(traceback.format_exc())
    print("END")


def main(ctx):
    import mock_fusion, openadfdi, openadfdi_core as core
    print("SSL CAs:", core._ssl_context().cert_store_stats())

    srv, url = mock_fusion.start()
    msgs, forms = [], []
    class App(openadfdi.OpenADFdi):  # only the dialogs are replaced
        def box(self, text, kind=None, buttons=None): msgs.append(text); return 2
        def form(self, title, fields): return dict({f[0]: f[2] for f in fields}, **forms.pop(0))
    app = App(ctx)
    print("language:", app.ui_language())
    desk = app.desktop
    hid = PropertyValue("Hidden", 0, False, 0)
    doc = desk.loadComponentFromURL("private:factory/scalc", "_blank", 0, (hid,))
    desk.getCurrentComponent()
    type(app).desktop = property(lambda s: type("D", (), {"getCurrentComponent": lambda _: doc, "getCurrentFrame": lambda _: doc.CurrentController.Frame})(), lambda s, v: None)
    def go(cmd, **f):
        if f: forms.append(f)
        app.trigger(cmd); print("%-9s %s" % (cmd, msgs[-1].replace("\n", " ")[:300])); return msgs[-1]
    go("connect", host=url, user="demo", password="demo")
    assert "1203" in go("download", resource="suppliers", limit="5000")
    s, m = doc.Sheets.getByName("suppliers"), doc.Sheets.getByName("~suppliers")
    cell = lambda c, r: s.getCellByPosition(c, r)
    assert not m.IsVisible and not s.Columns.getByIndex(2).IsVisible
    assert (cell(3, 1).String, cell(4, 1).String, cell(5, 2).String) == ("300000003273000000", "=Vendor 0", "00001")
    assert go("validate") in ("No changes.", "Nenhuma alteração.")
    cell(4, 1).String = "New name"; cell(0, 2).String = "DELETE"; cell(3, 3).String = "1"; cell(7, 4).String = "25/12/2026"; cell(6, 5).Value = 77.25
    n = 1204; cell(4, n).String = "Created Co"; cell(5, n).String = "00077"
    t = time.time(); out = go("upload"); print("upload time: %.1fs" % (time.time() - t))
    assert out.startswith(("5 sent, 0 failed, 1", "5 enviada")), out
    db = list(srv.db.values())
    assert (db[0]["Supplier"], db[2]["InactiveDate"], db[3]["CreditLimit"], db[-1]["SupplierNumber"]) == ("New name", "2026-12-25", 77.25, "00077"), db[:4]
    cell(3, 3).String = "300000003273000002"
    assert go("validate") in ("No changes.", "Nenhuma alteração.")
    path = "file://" + TMP
    for ext, flt in (("ods", "calc8"), ("xlsx", "Calc MS Excel 2007 XML")):  # save, reopen and continue
        doc.storeToURL(path + "/t." + ext, (PropertyValue("FilterName", 0, flt, 0),))
        old, doc = doc, desk.loadComponentFromURL(path + "/t." + ext, "_blank", 0, (hid,))
        s = doc.Sheets.getByName("suppliers"); doc.CurrentController.setActiveSheet(s)
        assert go("validate") in ("No changes.", "Nenhuma alteração."), ext
        old.close(True)
    go("refresh"); go("about")
    doc.close(True)
