# OpenADFdi

Spreadsheets connected to **Oracle Fusion Cloud** in **LibreOffice Calc** and **ONLYOFFICE**, for **macOS and Windows**.

![The OpenADFdi panel in ONLYOFFICE, with sample data](docs/onlyoffice.png)

## Purpose

Oracle ADF Desktop Integration (ADFdi) connects spreadsheets to Fusion, but only works in Microsoft Excel for Windows. OpenADFdi brings the same idea to open office suites, on the Mac too:

1. **download** Fusion data into a sheet;
2. **edit** many rows as in any spreadsheet;
3. **validate** before sending;
4. **upload** only what changed and see the result of each row.

This is an independent project, with its own code built on the public REST API. It is **not affiliated with Oracle**.

> **It does not open the `.xlsx` workbooks that Fusion generates for ADFdi.** Those use a proprietary protocol. Here, a sheet starts from a REST resource such as `suppliers`.

## Current status

Early version (0.1.2). Start with a test environment and a few rows.

| | macOS | Windows |
|---|---|---|
| **LibreOffice Calc** | Tested on 26.8.3 | Compatible by design, not tested yet |
| **ONLYOFFICE Desktop Editors** | Tested on 10.0 | Compatible by design, not tested yet |

Tests use a simulated Fusion server, included in this repository. Uploading has not been validated against a real Fusion environment yet. If you try it on Windows or with Fusion, please share the result in [Issues](https://github.com/AleCyriaco/OpenADFdi/issues), without including company data.

## Install

Download the file for your suite. Do not unzip it.

| Suite | File |
|---|---|
| LibreOffice | [OpenADFdi.oxt](https://github.com/AleCyriaco/OpenADFdi/releases/latest/download/OpenADFdi.oxt) |
| ONLYOFFICE | [OpenADFdi.plugin](https://github.com/AleCyriaco/OpenADFdi/releases/latest/download/OpenADFdi.plugin) |

### LibreOffice (macOS and Windows)

1. Open **Tools → Extensions**.
2. Click **Add** and choose `OpenADFdi.oxt`.
3. Quit LibreOffice completely and open it again.
4. Open a spreadsheet: the **OpenADFdi** menu appears in the menu bar.

On macOS, use this menu to install: on 26.8.3, the `unopkg` terminal command failed with Python extensions.

### ONLYOFFICE Desktop Editors (macOS and Windows)

1. Open or create a spreadsheet.
2. On the **Plugins** tab, open **Plugin Manager**.
3. Click **Install plugin manually**, at the bottom, and choose `OpenADFdi.plugin`.
4. Click **OpenADFdi** on the Plugins tab: the panel opens on the right.

If that button does not work, quit ONLYOFFICE, unzip the `.plugin` file (it is a zip) and copy its contents into a folder named `{DC486850-5D4B-4543-A186-94811AE03D1D}` inside:

- macOS: `~/Library/Application Support/asc.onlyoffice.ONLYOFFICE/data/sdkjs-plugins/`
- Windows: `%LOCALAPPDATA%\ONLYOFFICE\DesktopEditors\data\sdkjs-plugins\`

The plugin is for the desktop app. The web version has not been tested.

## Use

The commands are the same in both suites: in the **OpenADFdi** menu in LibreOffice, or in the ONLYOFFICE panel. The interface follows the suite language: Portuguese, or English for every other language.

### 1. Connect

Enter the environment URL (`https://your-environment.oraclecloud.com`), user and password. If the environment only accepts single sign-on (SSO), enter an access token instead of the password.

Your user needs permission to use the resource through the REST API. Credentials are checked on the first download.

### 2. Download

| Field | What to enter | Example |
|---|---|---|
| REST resource | Resource name, as in Oracle's REST documentation | `suppliers` |
| Filter (q) | Optional. Condition that limits the rows | `Supplier LIKE 'A%'` |
| Columns | Optional. Comma-separated names; blank brings all | `SupplierId,Supplier` |
| Maximum rows | Download limit | `500` |

For a child level, use the full path: `suppliers/<id>/child/sites`. The data goes into a new sheet.

### 3. Edit

| To | Do this |
|---|---|
| Update | Edit the cells in the row |
| Create | Fill in a new row below the data |
| Delete | Type `DELETE` in column A |

- **Gray** header: read-only. Header with `*`: required.
- You can sort and filter rows. Do **not** rename the sheet, or move, delete or rename columns.
- If you duplicate a row to create another one, clear column C (hidden) in the copy.

### 4. Validate

**Validate** checks types, lengths and required fields without sending anything. The **Status** column shows what will be created, updated or deleted, and any errors.

### 5. Upload

**Send to Fusion** shows a summary and asks for confirmation. Rows with errors are not sent. Afterwards, check the **Status** column:

| Status | Meaning |
|---|---|
| Created, Updated, Deleted | Confirmed by Fusion |
| Conflict | Someone changed the record after your download. Nothing was overwritten: download again |
| HTTP 400 and other errors | Rejected by Fusion. The reason is shown next to it |
| UNCERTAIN | The network failed during the upload. **Check in Fusion before sending again** |

**Refresh from Fusion** downloads the sheet again and warns you about unsent changes.

## Security

- The password and token are kept in memory only. The add-on remembers just the URL and the user.
- The file holds the downloaded data, with a copy of the original values in the hidden sheet `~name`. Treat it as confidential company data.
- Uploads only go to the environment the sheet came from.
- The add-on only communicates with the URL you enter.

## Common problems

| Message | What to check |
|---|---|
| User, password or token rejected | If the environment uses SSO, enter a token |
| No permission for this resource | Ask your Fusion administrator for access to the REST resource |
| Network or certificate failure | URL, VPN and company proxy |
| This sheet was not downloaded by OpenADFdi | The sheet was renamed, or is not the one you downloaded |
| The header changed | Undo the column change or download again |

## Limitations

No lists of values (LOV) and no interactive SSO login. It sends one request per row, and each sheet handles a single level (parent or child).

## Develop

You need Python 3 and, for the ONLYOFFICE tests, Node.js. There are no dependencies to install.

```bash
python3 build.py                 # builds dist/OpenADFdi.oxt and dist/OpenADFdi.plugin
python3 tests/test_core.py       # Python core
node --test tests/*.test.js      # JavaScript core and panel
./tests/lo_test.sh               # real LibreOffice, macOS only
python3 tests/mock_fusion.py     # simulated Fusion
```

The simulated Fusion runs at `http://127.0.0.1:8765`, with resource `suppliers`, user and password `demo`. Use it to experiment without touching a real environment.

- `libreoffice/`: Python/UNO extension. `onlyoffice/`: JavaScript plugin. Both cores follow the same rules; change both.
- Source strings are in English. The Portuguese translation is in `libreoffice/pythonpath/openadfdi_pt.json`.
- ONLYOFFICE 10.0 for macOS drops the `PATCH` body. The plugin therefore sends `POST` with `X-HTTP-Method-Override: PATCH`.

## License

[MIT](LICENSE): you may use, modify and redistribute it, keeping the copyright notice. No warranty.

## Trademarks

Oracle, Oracle Fusion and ADF are trademarks of Oracle. LibreOffice and ONLYOFFICE belong to their respective owners.
