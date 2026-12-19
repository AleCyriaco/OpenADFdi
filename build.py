"""Builds dist/OpenADFdi.oxt and dist/OpenADFdi.plugin. Usage: python3 build.py"""
import json, pathlib, zipfile
root = pathlib.Path(__file__).resolve().parent
PT = json.loads((root / "libreoffice/pythonpath/openadfdi_pt.json").read_text("utf-8"))
items = [("connect", "Connect..."), ("download", "Download data..."), ("refresh", "Refresh from Fusion"),
         ("validate", "Validate"), ("upload", "Send to Fusion..."), ("about", "About")]
node = lambda i, c, t: f'''<node oor:name="m{i}" oor:op="replace">
<prop oor:name="URL" oor:type="xs:string"><value>service:org.openadfdi.Calc?{c}</value></prop>
<prop oor:name="Title" oor:type="xs:string"><value xml:lang="en">{t}</value><value xml:lang="pt">{PT[t]}</value><value xml:lang="pt-BR">{PT[t]}</value></prop>
<prop oor:name="Target" oor:type="xs:string"><value>_self</value></prop>
<prop oor:name="Context" oor:type="xs:string"><value>com.sun.star.sheet.SpreadsheetDocument</value></prop></node>'''
xcu = f'''<?xml version="1.0" encoding="UTF-8"?>
<oor:component-data xmlns:oor="http://openoffice.org/2001/registry" xmlns:xs="http://www.w3.org/2001/XMLSchema" oor:name="Addons" oor:package="org.openoffice.Office"><node oor:name="AddonUI"><node oor:name="OfficeMenuBar">
<node oor:name="org.openadfdi.menu" oor:op="replace">
<prop oor:name="Title" oor:type="xs:string"><value>OpenADFdi</value></prop>
<prop oor:name="Context" oor:type="xs:string"><value>com.sun.star.sheet.SpreadsheetDocument</value></prop>
<node oor:name="Submenu">{"".join(node(i, c, t) for i, (c, t) in enumerate(items))}</node></node></node></node></oor:component-data>'''
(root / "dist").mkdir(exist_ok=True)
for src, out in (("libreoffice", "OpenADFdi.oxt"), ("onlyoffice", "OpenADFdi.plugin")):
    with zipfile.ZipFile(root / "dist" / out, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted((root / src).rglob("*")):
            if f.is_file() and "__pycache__" not in f.parts and f.name != ".DS_Store":
                z.write(f, f.relative_to(root / src).as_posix())
        if src == "libreoffice":
            z.writestr("Addons.xcu", xcu)
        else:
            z.writestr("pt.js", "window.OpenADFdiPT = " + json.dumps(PT, ensure_ascii=False) + ";")
    print("dist/" + out)
