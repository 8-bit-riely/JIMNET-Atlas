"""Negative controls on temporary release copies. Invoked by verify.py --self-test."""
from contextlib import closing
from hashlib import sha256
from pathlib import Path
import shutil
import sqlite3
from tempfile import TemporaryDirectory
from zipfile import ZipFile


def _replace(path, old, new):
    before = path.read_bytes()
    after = before.replace(old.encode("utf-8"), new.encode("utf-8"), 1)
    if after == before:
        raise RuntimeError("Could not prepare control for " + path.name)
    path.write_bytes(after)


def _workbook(path):
    with ZipFile(path) as source:
        parts = [(info, source.read(info)) for info in source.infolist()]
    with ZipFile(path, "w") as target:
        for info, payload in parts:
            if info.filename == "xl/worksheets/sheet4.xml":
                marker = b"<x:v>1.400</x:v>"
                if marker not in payload:
                    raise RuntimeError("Missing workbook test value")
                payload = payload.replace(marker, b"<x:v>1.4</x:v>", 1)
            target.writestr(info, payload)


def _database(path):
    with closing(sqlite3.connect(str(path))) as db:
        with db:
            db.execute("UPDATE facts SET value=? WHERE rowid=?", ("361", 796))


def _refresh(base, files):
    lines = []
    for name in sorted(files):
        digest = sha256((base / name).read_bytes()).hexdigest()
        lines.append(f"{digest}  {name}\n")
    (base / "SHA256SUMS").write_bytes("".join(lines).encode("utf-8"))


def run(root, verify, required):
    """A stale manifest must fail first. A rebuilt manifest must expose semantic drift."""
    checks = []
    def reject(label, expected):
        try:
            verify(base, verbose=False)
        except ValueError as exc:
            if expected not in str(exc):
                raise RuntimeError(f"{label} failed for an unexpected reason: {exc}") from exc
        else:
            raise RuntimeError(f"Missed negative control: {label}")
        checks.append(label)

    with TemporaryDirectory(prefix="atlas-check-") as folder:
        base = Path(folder).resolve() / "Atlas #1"
        for name in sorted(required | {"SHA256SUMS"}):
            dest = base / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(root / name, dest)
        verify(base, verbose=False)
        manifest = base / "SHA256SUMS"
        original = manifest.read_bytes()
        lines = original.splitlines(keepends=True)
        for name, payload, error in [
            ("missing digest", b"".join(lines[1:]), "Incomplete SHA256SUMS"),
            ("duplicate digest", original + lines[0], "duplicate entry"),
            ("invalid path", b"0" * 64 + b"  ../README.md\n" + original, "Unexpected or duplicate entry")
        ]:
            manifest.write_bytes(payload)
            reject(name, error)
        manifest.write_bytes(original)
        extra = base / "unlisted.txt"
        extra.write_bytes(b"unlisted")
        reject("extra release file", "Missing or extra")
        extra.unlink()

        tests = [
            ("APPA byte count", "Evidence/APPA/connection-receipts.json", ("1390874", "1390875"), "APPA retrieval CSV USJ"),
            ("provenance slide length", "04-Provenance.html", ("360 feet", "361 feet"), "Slide 4 reading"),
            ("OCR visual reading", "Evidence/TextIt/beam-rows.json",
             ('"visual_reading": "6,2 m"', '"visual_reading": "6,3 m"'), "Viewer TextIt rows"),
            ("Atlas search index", "Atlas.html", ("109.73", "109.74"), "Atlas US1 search index"),
            ("Atlas visible length", "Atlas.html", (">109.73</td>", ">109.74</td>"), "Atlas US1 summary"),
            ("Atlas field detail", "Atlas.html", (">109.73 m</b>", ">109.74 m</b>"), "Atlas F0788 cells"),
            ("receipt shown on slide", "04-Provenance.html", ("1390874", "1390875"), "Slide 4 receipt"),
            ("digest shown on slide", "04-Provenance.html", ("48152f0a", "48152f0b"), "Slide 4 full hash"),
            ("overview length", "01-Atlas.html", ("109.73 m", "109.74 m"), "Slide 1 lengths"),
            ("Tupi displacement", "02-Tupi.html", ("1.400 t", "1.401 t"), "Slide 2 F0082"),
            ("Gotland reading", "03-TextIt.html", (">62 m<", ">63 m<"), "reader output"),
            ("raw OCR text", "Evidence/TextIt/stage58/raw/SEGP-specs/4-Text.txt", ("62 m", "63 m"), "TextIt visual comparison"),
            ("spreadsheet text", "Submarine-Atlas.xlsx", _workbook, "Facts!F89"),
            ("database value", "Data/atlas.sqlite", _database, "SQLite facts"),
            ("example query", "Queries.sql", ("'US1'", "'US2'"), "Queries.sql #4"),
            ("source register", "Data/source-tiers.csv", ("Naval fact file", "News report"), "Source stamps"),
            ("ledger supplement", "Data/ledger-claims.csv", ('"Reduced operating crew","32","sailors"', '"Reduced operating crew","33","sailors"'), "Claim CSV S01"),
            ("selection", "Evidence/JIM/pass-3.json", ("F0796", "F0797"), "JIM pass 3"),
            ("saved comparison", "Evidence/Checks/decisions.json", ('"returned": 5', '"returned": 6'), "Viewer saved results"),
            ("Git conversions", ".gitattributes", ("* -text", "* text=auto eol=lf"), "Git byte preservation"),
            ("project credits", "metadata.json", ('"JIMNET"', '"unexpected"'), "Project attribution"),
        ]
        for label, name, edit, error in tests:
            path = base / name
            if callable(edit):
                edit(path)
            else:
                _replace(path, *edit)
            reject(label + " / original manifest", "File mismatch: " + name)
            _refresh(base, required)
            reject(label + " / rebuilt manifest", error)
            shutil.copyfile(root / name, path)
            manifest.write_bytes(original)
            print("PASS  Rejected " + label + " change before and after rebuilding hashes")
        verify(base, verbose=False)
    print(f"PASS  {len(checks)} negative controls, clean copies passed before and after")
