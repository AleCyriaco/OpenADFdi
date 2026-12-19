"""OpenADFdi para LibreOffice Calc: menus, dialogos e planilha."""
import json
import os
import traceback

import uno
import unohelper
from com.sun.star.awt import FontWeight
from com.sun.star.awt.MessageBoxButtons import BUTTONS_OK, BUTTONS_YES_NO
from com.sun.star.awt.MessageBoxType import ERRORBOX, INFOBOX, QUERYBOX
from com.sun.star.task import XJobExecutor

import openadfdi_core as core
from openadfdi_core import t

ID = "org.openadfdi.Calc"
_session = {"client": None}  # senha/token so em memoria, ate fechar o LibreOffice
GREY, BLUE, RED, GREEN = 0xE7E9EC, 0xCFE2F3, 0xF9D6D5, 0xD9EAD3


class Cancelled(Exception):
    pass


class OpenADFdi(unohelper.Base, XJobExecutor):
    def __init__(self, ctx):
        self.ctx = ctx
        self.smgr = ctx.ServiceManager
        self.desktop = self.smgr.createInstanceWithContext("com.sun.star.frame.Desktop", ctx)

    def trigger(self, command):
        core.set_language(self.ui_language())
        self.doc = self.desktop.getCurrentComponent()
        try:
            if not (self.doc and self.doc.supportsService("com.sun.star.sheet.SpreadsheetDocument")):
                raise core.FusionError(t("Open a Calc spreadsheet first"))
            getattr(self, "do_" + command)()
        except Cancelled:
            pass
        except core.FusionError as e:
            self.box(str(e), ERRORBOX)
        except Exception:
            self.box(traceback.format_exc(), ERRORBOX)

    # ---------- comandos ----------

    def do_connect(self):
        prefs = self.prefs()
        v = self.form(t("Connect to Oracle Fusion"), [
            ("host", t("Environment URL"), prefs.get("host", "https://"), False),
            ("user", t("User"), prefs.get("user", ""), False),
            ("password", t("Password"), "", True),
            ("token", t("or access token (SSO environments)"), "", True)])
        client = core.Client(v["host"], v["user"].strip(), v["password"], v["token"].strip())
        _session["client"] = client
        self.prefs({"host": client.host, "user": v["user"].strip()})
        self.box(client.host + "\n\n" + t("Ready. Credentials are checked on the first download and are never saved."))

    def do_download(self):
        client = self.client()
        v = self.form(t("Download data"), [
            ("resource", t("REST resource") + " (suppliers)", "", False),
            ("q", t("Filter (q)") + " (Supplier LIKE 'A%')", "", False),
            ("columns", t("Columns, comma-separated (blank = all)"), "", False),
            ("limit", t("Maximum rows"), "500", False)])
        try:
            limit = max(1, int(v["limit"]))
        except ValueError:
            raise core.FusionError(t("Maximum rows must be a number"))
        meta = client.describe(v["resource"])
        meta["columns"] = core.pick_columns(meta["columns"], v["columns"])
        meta.update(host=client.host, q=v["q"].strip(), limit=limit)
        self.load(client, meta, None)

    def do_refresh(self):
        sheet, meta, snaps = self.current()
        client = self.client(meta)
        pending = core.plan(meta, self.read(sheet, meta), snaps)
        if pending and not self.ask(t("{0} row(s) with unsent changes will be lost. Continue?", len(pending))):
            return
        self.load(client, meta, sheet)

    def do_validate(self):
        sheet, meta, snaps = self.current()
        ops = core.plan(meta, self.read(sheet, meta), snaps)
        self.mark(sheet, ops)
        self.box(self.describe(core.summary(ops)))

    def do_upload(self):
        sheet, meta, snaps = self.current()
        client = self.client(meta)
        ops = core.plan(meta, self.read(sheet, meta), snaps)
        self.mark(sheet, ops)
        s = core.summary(ops)
        todo = s["create"] + s["update"] + s["delete"]
        if not todo:
            return self.box(self.describe(s))
        if not self.ask(t("Send \"{0}\" to {1}?", "%s / %s" % (self.doc.Title, sheet.Name), client.host) + "\n\n" + self.describe(s)):
            return
        bar = self.doc.CurrentController.StatusIndicator
        bar.start(t("Sending to Fusion..."), todo)
        done, fails = [0], [0]

        def report(op, ok, message, row):
            done[0] += 1
            bar.setValue(done[0])
            fails[0] += not ok
            if ok:
                if op["key"]:
                    snaps.pop(op["key"])
                if row:
                    snaps[row["key"]] = row["values"]
                self.after(sheet, meta, op, row)
            self.status(sheet, op["row"], message, GREEN if ok else RED)
            # grava a cada linha: se o LibreOffice cair, nada e enviado em dobro
            self.save_meta(sheet, meta, snaps)
        try:
            core.upload(client, meta, ops, snaps, report)
        finally:
            bar.end()
        self.box(t("{0} sent, {1} failed, {2} not sent due to validation errors. See the Status column.",
                   done[0] - fails[0], fails[0], s["errors"]))

    def do_about(self):
        self.box("OpenADFdi 0.1.2\n" + t("Spreadsheets connected to the Oracle Fusion REST API. Independent project, not affiliated with Oracle."))

    # ---------- planilha ----------

    def load(self, client, meta, sheet):
        bar = self.doc.CurrentController.StatusIndicator
        bar.start(t("Downloading from Fusion..."), meta["limit"])
        try:
            cols = meta["columns"]
            rows, more = client.fetch(meta["resource"], [c["name"] for c in cols], meta["q"], meta["limit"], bar.setValue)
            snaps = {r["key"]: r["values"] for r in rows}
            core.dump_meta(meta, snaps)  # falha antes de tocar na planilha
            if sheet is None:
                sheet = self.new_sheet(meta["resource"].split("/")[-1])
            self.doc.lockControllers()
            try:
                sheet.clearContents(1023)
                self.layout(sheet, cols, len(rows), core.text_columns(cols, rows))
                if rows:
                    data = tuple(("", "", r["key"]) + tuple(core.to_cell(c, v) for c, v in zip(cols, r["values"])) for r in rows)
                    sheet.getCellRangeByPosition(0, 1, len(cols) + 2, len(rows)).setDataArray(data)
                self.save_meta(sheet, meta, snaps)
            finally:
                self.doc.unlockControllers()
            ctl = self.doc.CurrentController
            ctl.setActiveSheet(sheet)
            ctl.freezeAtPosition(0, 1)
        finally:
            bar.end()
        self.box(t("{0} row(s) downloaded.", len(rows)) + ("\n" + t("There are more in Fusion: raise the maximum or use a filter.") if more else ""))

    def layout(self, sheet, cols, n, as_text):
        text = self.number_format("@")
        for i, c in enumerate(cols):
            if as_text[i]:  # preserva zeros a esquerda e datas ISO, inclusive em linhas novas
                sheet.Columns.getByIndex(i + 3).NumberFormat = text
        head = sheet.getCellRangeByPosition(0, 0, len(cols) + 2, 0)
        head.setDataArray((tuple(core.header(cols)),))
        head.CharWeight = FontWeight.BOLD
        for i, c in enumerate(cols):
            sheet.getCellByPosition(i + 3, 0).CellBackColor = GREY if c["mode"] == "ro" else BLUE
            if c["mode"] == "ro" and n:
                sheet.getCellRangeByPosition(i + 3, 1, i + 3, n).CellBackColor = GREY
            sheet.Columns.getByIndex(i + 3).Width = 4000
        sheet.Columns.getByIndex(1).Width = 6000
        sheet.Columns.getByIndex(2).IsVisible = False

    def new_sheet(self, base):
        sheets, base = self.doc.Sheets, base[:26]
        name, i = base, 2
        while sheets.hasByName(name) or sheets.hasByName("~" + name):
            name, i = "%s %d" % (base, i), i + 1
        sheets.insertNewByName(name, sheets.Count)
        return sheets.getByName(name)

    def save_meta(self, sheet, meta, snaps):
        name = "~" + sheet.Name
        if not self.doc.Sheets.hasByName(name):
            self.doc.Sheets.insertNewByName(name, self.doc.Sheets.Count)
        m = self.doc.Sheets.getByName(name)
        m.IsVisible = False
        grid = core.dump_meta(meta, snaps)
        m.clearContents(1023)
        m.getCellRangeByPosition(0, 0, 2, len(grid) - 1).setDataArray(tuple(grid))

    def current(self):
        sheet = self.doc.CurrentController.ActiveSheet
        if not self.doc.Sheets.hasByName("~" + sheet.Name):
            raise core.FusionError(t("This sheet was not downloaded by OpenADFdi (or was renamed)"))
        meta, snaps = core.load_meta(self.grid(self.doc.Sheets.getByName("~" + sheet.Name), 3))
        head = self.grid(sheet, len(meta["columns"]) + 3)[0]
        if not core.header_ok(head, meta["columns"]):
            raise core.FusionError(t("The header changed: do not move, delete or rename columns"))
        return sheet, meta, snaps

    def grid(self, sheet, width):
        cur = sheet.createCursor()
        cur.gotoEndOfUsedArea(False)
        return sheet.getCellRangeByPosition(0, 0, width - 1, cur.RangeAddress.EndRow).getDataArray()

    def read(self, sheet, meta):
        return [{"row": i, "action": r[0], "key": r[2], "cells": list(r[3:])}
                for i, r in enumerate(self.grid(sheet, len(meta["columns"]) + 3)) if i]

    def status(self, sheet, row, message, color):
        cell = sheet.getCellByPosition(1, row)
        cell.String = message
        cell.CellBackColor = color

    def mark(self, sheet, ops):
        cur = sheet.createCursor()
        cur.gotoEndOfUsedArea(False)
        if cur.RangeAddress.EndRow:
            col = sheet.getCellRangeByPosition(1, 1, 1, cur.RangeAddress.EndRow)
            col.clearContents(1023)
            col.CellBackColor = -1
        label = {"create": t("Will be created"), "update": t("Will be updated"), "delete": t("Will be deleted")}
        for o in ops:
            self.status(sheet, o["row"], "; ".join(o["errors"]) or label[o["kind"]], RED if o["errors"] else BLUE)

    def after(self, sheet, meta, op, row):
        """Reflete na planilha o que o Fusion gravou."""
        rng = sheet.getCellRangeByPosition(2, op["row"], len(meta["columns"]) + 2, op["row"])
        if row:
            rng.setDataArray(((row["key"],) + tuple(core.to_cell(c, v) for c, v in zip(meta["columns"], row["values"])),))
        else:
            rng.clearContents(1023)
            sheet.getCellByPosition(0, op["row"]).String = ""

    # ---------- apoio ----------

    def ui_language(self):
        node = uno.createUnoStruct("com.sun.star.beans.PropertyValue")
        node.Name, node.Value = "nodepath", "/org.openoffice.Setup/L10N"
        conf = self.smgr.createInstanceWithContext("com.sun.star.configuration.ConfigurationProvider", self.ctx)
        return conf.createInstanceWithArguments("com.sun.star.configuration.ConfigurationAccess", (node,)).ooLocale

    def client(self, meta=None):
        if not _session["client"]:
            self.do_connect()
        c = _session["client"]
        if meta and c.host != meta["host"]:
            raise core.FusionError(t("The sheet belongs to {0}, but you are connected to {1}", meta["host"], c.host))
        return c

    def describe(self, s):
        if not any(s.values()):
            return t("No changes.")
        return t("Create: {0} · Update: {1} · Delete: {2} · With errors (not sent): {3}",
                 s["create"], s["update"], s["delete"], s["errors"])

    def number_format(self, code):
        nf, loc = self.doc.NumberFormats, uno.createUnoStruct("com.sun.star.lang.Locale")
        k = nf.queryKey(code, loc, False)
        return k if k != -1 else nf.addNew(code, loc)

    def prefs(self, new=None):
        ps = self.smgr.createInstanceWithContext("com.sun.star.util.PathSubstitution", self.ctx)
        path = os.path.join(uno.fileUrlToSystemPath(ps.substituteVariables("$(user)", True)), "openadfdi.json")
        if new is not None:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(new, f)
            return new
        try:
            with open(path, encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return {}

    def box(self, text, kind=INFOBOX, buttons=BUTTONS_OK):
        win = self.desktop.getCurrentFrame().ContainerWindow
        return win.Toolkit.createMessageBox(win, kind, buttons, "OpenADFdi", text).execute()

    def ask(self, text):
        return self.box(text, QUERYBOX, BUTTONS_YES_NO) == 2  # MessageBoxResults.YES

    def form(self, title, fields):
        new = self.smgr.createInstanceWithContext
        m = new("com.sun.star.awt.UnoControlDialogModel", self.ctx)
        m.Title, m.Width, m.Height = title, 220, 24 * len(fields) + 26

        def add(kind, name, x, y, w, h, **props):
            c = m.createInstance("com.sun.star.awt.UnoControl%sModel" % kind)
            c.Name, c.PositionX, c.PositionY, c.Width, c.Height = name, x, y, w, h
            for k, v in props.items():
                setattr(c, k, v)
            m.insertByName(name, c)
        for i, (name, label, value, secret) in enumerate(fields):
            add("FixedText", "l_" + name, 6, 4 + 24 * i, 208, 9, Label=label)
            add("Edit", name, 6, 13 + 24 * i, 208, 13, Text=value, EchoChar=42 if secret else 0)
        y = 24 * len(fields) + 8
        add("Button", "ok", 110, y, 50, 14, Label="OK", PushButtonType=1, DefaultButton=True)
        add("Button", "cancel", 164, y, 50, 14, Label=t("Cancel"), PushButtonType=2)
        d = new("com.sun.star.awt.UnoControlDialog", self.ctx)
        d.setModel(m)
        d.createPeer(new("com.sun.star.awt.Toolkit", self.ctx), self.desktop.getCurrentFrame().ContainerWindow)
        try:
            if not d.execute():
                raise Cancelled()
            return {f[0]: d.getControl(f[0]).Text for f in fields}
        finally:
            d.dispose()


g_ImplementationHelper = unohelper.ImplementationHelper()
g_ImplementationHelper.addImplementation(OpenADFdi, ID, ("com.sun.star.task.Job",))
