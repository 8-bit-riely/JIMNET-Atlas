"""Compare this edition's worksheets and database with the public JSON records."""

from collections import Counter, defaultdict
from contextlib import closing
from datetime import date, timedelta
import posixpath
import sqlite3
from urllib.parse import urlsplit
import xml.etree.ElementTree as ET
from zipfile import BadZipFile, ZipFile


def _require(ok, message):
    if not ok:
        raise ValueError(message)


# Each table starts in B7. Field order follows the workbook, not the JSON.
_SHEETS = {
    "Dimensions": (
        "classes", "id name country length_m width_m width_basis surface_t submerged_t other_displacement sources",
        "Class ID|Class or variant|Country|Length (m)|Width (m)|Width basis|Surfaced (t)|Submerged (t)|Other displacement|Source IDs"),
    "Profiles": (
        "classes", "id name country navy scope builder generation crew sources",
        "Class ID|Class or variant|Country|Navy|Scope|Builder|Design or series|Crew|Source IDs"),
    "Systems": (
        "classes", "id name country propulsion construction performance equipment lighting sources",
        "Class ID|Class or variant|Country|Propulsion|Construction|Performance|Equipment|Lighting|Source IDs"),
    "Facts": (
        "facts", "id name field status value unit qualifier original source url locator country date trail",
        "Class ID|Class or variant|Field|Status|Value|Unit|Qualifier|Source term or wording|Source ID|Source link|Locator|Country|Published|Source trail"),
    "Sources": (
        "sources", "source publisher title url language date accessed method parent trail sha256",
        "Source ID|Publisher|Publication|Source link|Language|Published|Accessed|Method|Parent source|Source trail|SHA-256 digest"),
    "Review": (
        "review", "id issue observations treatment sources",
        "Record ID|Issue|Source observations|Treatment in the atlas|Source IDs"),
}
_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_RID = "{%s}id" % _REL
_NS = {"": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}


def _xml(book, path):
    return ET.fromstring(book.read(path).decode("utf-8-sig"))


def _relationships(book, path):
    folder, name = posixpath.split(path)
    links = _xml(book, posixpath.join(folder, "_rels", name + ".rels"))
    targets = {}
    for link in links:
        key, target = link.attrib["Id"], link.attrib["Target"]
        _require(key not in targets, f"{path}: duplicate relationship {key}")
        kind = link.attrib["Type"]
        if link.get("TargetMode") == "External":
            _require(kind == _REL + "/hyperlink", f"{path}: unexpected external relationship")
        else:
            _require(kind != _REL + "/hyperlink", f"{path}: expected an external hyperlink")
            target = posixpath.normpath(posixpath.join(folder, target)).lstrip("/")
        targets[key] = (kind, target)
    return targets


def _cell(cell, date_styles, where):
    # This workbook stores text in t="str" cells. Keep strings such as "1.400"
    # distinct from numeric 1.4, even when a spreadsheet importer would coerce them.
    kind = cell.get("t", "n")
    value = cell.findtext("v", namespaces=_NS)
    if kind == "str":
        return value or ""
    _require(kind == "n", f"{where}: unexpected cell type {kind}")
    if value is None:
        return None
    if cell.get("s") in date_styles:
        # Excel's 1900 system, for the post-February 1900 dates in this file.
        return (date(1899, 12, 30) + timedelta(days=int(value))).isoformat()
    return float(value)


def _sheet(book, path, name, records, fields, headers, date_styles):
    xml = _xml(book, path)
    rels = _relationships(book, path)
    last = len(records) + 7
    columns = "BCDEFGHIJKLMNOPQRSTUVWXYZ"[:len(fields)]
    area = f"B7:{columns[-1]}{last}"
    parts = xml.findall("tableParts/tablePart", _NS)
    _require(len(parts) == 1, f"{name}: expected a single table")
    kind, target = rels[parts[0].attrib[_RID]]
    _require(kind == _REL + "/table", f"{name}: invalid table relationship")
    table = _xml(book, target)
    labels = [column.get("name") for column in table.findall("tableColumns/tableColumn", _NS)]
    _require(table.get("ref") == area and labels == headers, f"{name}: incorrect table range or headers")

    links = {}
    for link in xml.findall("hyperlinks/hyperlink", _NS):
        ref = link.attrib["ref"]
        kind, url = rels[link.attrib[_RID]]
        _require(kind == _REL + "/hyperlink" and ref not in links and not link.get("location"),
                 f"{name}!{ref}: invalid hyperlink")
        links[ref] = url

    cells = {}
    for row in xml.findall("sheetData/row", _NS):
        number = int(row.attrib["r"])
        for cell in row.findall("c", _NS):
            ref = cell.attrib["r"]
            where = f"{name}!{ref}"
            _require(ref not in cells and ref[1:] == str(number), f"{where}: invalid reference")
            formula = cell.find("f", _NS)
            if ref == "B5":
                _require(formula is not None and formula.text == f"SUBTOTAL(103,B8:B{last})",
                         f"{where}: wrong subtotal formula")
            else:
                _require(formula is None, f"{where}: unexpected formula")
            cells[ref] = _cell(cell, date_styles, where)
            if number >= 8:
                _require(number <= last and ref[0] in columns, f"{where}: outside the table")

    _require(cells.get("B5") == len(records), f"{name}!B5: wrong cached row count")
    for col, field, label in zip(columns, fields, headers):
        _require(cells.get(col + "7") == label, f"{name}!{col}7: expected {label}")
        for number, record in enumerate(records, 8):
            ref = col + str(number)
            expected = record[field]
            if field in ("url", "parent") and expected:
                _require(links.pop(ref, None) == expected, f"{name}!{ref}: {field} hyperlink mismatch")
                expected = urlsplit(expected).hostname
                if expected.startswith("www."):
                    expected = expected[4:]
            if expected == "":
                expected = None
            _require(ref in cells and cells[ref] == expected, f"{name}!{ref}: {field} mismatch")
    _require(not links, f"{name}: unexpected hyperlinks at {', '.join(links)}")


def _workbook(book, data):
    _require(book.testzip() is None, "Workbook ZIP checksum failed")
    _require(len(set(book.namelist())) == len(book.namelist()), "Duplicate workbook part")
    theme = _xml(book, "xl/theme/theme1.xml")
    _require([node.get("name") for node in theme.iter() if "name" in node.attrib] == ["JIMNET"] * 4,
             "Workbook theme names changed")
    _require(not any(p.startswith("docProps/") for p in book.namelist()), "Unexpected workbook properties")
    workbook = _xml(book, "xl/workbook.xml")
    props = workbook.find("workbookPr", _NS)
    _require(props is None or props.get("date1904", "0") in ("0", "false"), "Unexpected date system")
    styles = _xml(book, "xl/styles.xml")
    formats = {f.get("numFmtId") for f in styles.findall("numFmts/numFmt", _NS)
               if f.get("formatCode") == "yyyy-mm-dd"}
    date_styles = {str(i) for i, fmt in enumerate(styles.findall("cellXfs/xf", _NS))
                   if fmt.get("numFmtId") in formats}
    rels = _relationships(book, "xl/workbook.xml")
    sheets = workbook.findall("sheets/sheet", _NS)
    _require([s.get("name") for s in sheets] == list(_SHEETS), "Workbook sheet list changed")
    for sheet in sheets:
        name = sheet.attrib["name"]
        kind, path = rels[sheet.attrib[_RID]]
        _require(kind == _REL + "/worksheet", f"{name}: invalid worksheet relationship")
        key, fields, labels = _SHEETS[name]
        _sheet(book, path, name, data[key], fields.split(), labels.split("|"), date_styles)


def _allow_read(action, arg1, arg2, schema, context):
    if action in (sqlite3.SQLITE_READ, sqlite3.SQLITE_SELECT):
        return sqlite3.SQLITE_OK
    if action == sqlite3.SQLITE_FUNCTION and arg2 in ("count", "like", "lower"):
        return sqlite3.SQLITE_OK
    return sqlite3.SQLITE_DENY


def _result(cursor, label, fields, expected):
    columns = fields.split()
    _require([item[0] for item in cursor.description] == columns, f"{label}: columns changed")
    # Ties in ORDER BY do not have a defined order. Preserve multiplicity.
    wanted = Counter(tuple(row[k] for k in columns) for row in expected)
    _require(Counter(cursor) == wanted, f"{label}: result rows differ from the JSON records")


def _queries(db, sql, data, evidence, receipts):
    statements, pending = [], ""
    for line in sql.splitlines(keepends=True):
        pending += line
        if sqlite3.complete_statement(pending):
            statements.append(pending)
            pending = ""
    _require(len(statements) == 5 and not pending.strip(), "Queries.sql: expected five complete queries")

    def check(number, fields, expected):
        _result(db.execute(statements[number - 1]), f"Queries.sql #{number}", fields, expected)

    check(1, "country name length_m width_m scope",
          (p for p in data["classes"] if p["width_basis"] == "Beam / breadth" and p["length_m"] is not None))
    check(2, "id name field value unit qualifier original publisher date locator url",
          (r for r in evidence if "displacement" in r["field"].lower() and r["status"] == "Documented"))
    lighting = {"Fixture count", "Interior lighting", "Interior lighting power"}
    check(3, "id field value unit qualifier source locator url",
          (r for r in evidence if r["field"] in lighting and r["id"] in {"AU1", "US4", "GB3"}))
    selected = data["facts"][795]
    _require(tuple(selected[k] for k in ("source", "id", "field", "value", "unit")) ==
             ("USJ", "US1", "Length", "360", "feet"), "F0796: unexpected claim")
    check(4, "rowid id source value unit locator payload_sha256",
          [dict(selected, rowid=796, payload_sha256=receipts["USJ"]["payload_sha256"])])
    missing = defaultdict(set)
    for row in data["facts"]:
        if row["status"] == "Missing":
            missing[row["field"]].add(row["id"])
    check(5, "field profiles_missing",
          ({"field": field, "profiles_missing": len(ids)} for field, ids in missing.items()))


def _database(db, data, receipts, sql):
    db.execute("PRAGMA query_only=ON")
    db.execute("PRAGMA trusted_schema=OFF")
    _require(db.execute("PRAGMA integrity_check").fetchall() == [("ok",)], "SQLite integrity check failed")
    _require(db.execute("PRAGMA foreign_key_check").fetchone() is None, "SQLite foreign key violation")
    db.set_authorizer(_allow_read)
    for name, key in (("profiles", "classes"), ("sources", "sources"), ("facts", "facts"), ("review", "review")):
        cursor = db.execute(f"SELECT rowid, * FROM {name} ORDER BY rowid")
        fields = [item[0] for item in cursor.description[1:]]
        rows = cursor.fetchall()
        _require(len(rows) == len(data[key]), f"SQLite {name}: row count mismatch")
        for number, (row, expected) in enumerate(zip(rows, data[key]), 1):
            _require(row[0] == number and dict(zip(fields, row[1:])) == expected,
                     f"SQLite {name}: mismatch at row {number}")
    _result(db.execute("SELECT * FROM retrievals"), "SQLite retrievals",
            "source status bytes_received payload_sha256 url", receipts.values())
    sources = {record["source"]: record for record in data["sources"]}
    extra = "publisher title language parent sha256 method"
    evidence = [dict(row, **{k: sources[row["source"]][k] for k in extra.split()}) for row in data["facts"]]
    _result(db.execute("SELECT * FROM evidence"), "SQLite evidence",
            "id country name field value unit qualifier original status source locator date url trail " + extra, evidence)
    _queries(db, sql, data, evidence, receipts)


def check_tables(root, data, receipts):
    """Raise ValueError on workbook, SQLite or query drift. No network requests."""
    try:
        with ZipFile(root / "Submarine-Atlas.xlsx") as book:
            _workbook(book, data)
    except (BadZipFile, ET.ParseError, KeyError, IndexError, OverflowError, OSError, ValueError) as exc:
        raise ValueError(f"Submarine-Atlas.xlsx: {exc}") from exc
    try:
        uri = (root / "Data/atlas.sqlite").resolve().as_uri() + "?mode=ro"
        sql = (root / "Queries.sql").read_text(encoding="utf-8-sig")
        with closing(sqlite3.connect(uri, uri=True)) as db:
            _database(db, data, receipts, sql)
    except (sqlite3.Error, OSError, KeyError, IndexError) as exc:
        raise ValueError(f"Atlas database or example queries: {exc}") from exc
