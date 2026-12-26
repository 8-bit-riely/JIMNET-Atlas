"""Verify the JIMNET Atlas sharing edition, offline, with Python's standard library."""
import argparse
from collections import Counter
import csv
import hashlib
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import sys
from urllib.parse import unquote, urlsplit

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parent
# A release inventory independent of the hash list. A truncated or extended
# manifest must fail even when every remaining digest is valid.
REQUIRED = set("""
.gitattributes 01-Atlas.html 02-Tupi.html 03-TextIt.html 04-Provenance.html
Atlas.html Ledger.html Queries.sql README.md Submarine-Atlas.xlsx JIMNET.png
metadata.json verify.py check_ledger.py check_tables.py check_views.py
check_cases.py regression.py
Data/atlas.sqlite Data/data.json Data/facts.csv Data/ledger-cases.csv
Data/ledger-claims.csv Data/ledger.json Data/profiles.csv Data/review.csv
Data/source-tiers.csv Data/sources.csv
Evidence/APPA/connection-receipts.json Evidence/APPA/retrievals.csv
Evidence/Checks/dataset.json Evidence/Checks/decisions.json
Evidence/JIM/jobs.json Evidence/JIM/pass-3.json Evidence/TextIt/Review.html
Evidence/TextIt/beam-rows.json Evidence/TextIt/index.csv
""".split())
OCR = (("SEGP-specs", "4", "62 m", 0.88099), ("SEGP-beam-retry", "1", "6,2 m", 0.8602))
for run, region, _, _ in OCR:
    for end in ("proof.png", "Text.txt", "Alternatives.txt"):
        REQUIRED.add(f"Evidence/TextIt/stage58/raw/{run}/{region}-{end}")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def inventory(root):
    found = set()
    def walk(folder):
        for p in folder.iterdir():
            if folder == root and p.name == ".git":
                continue
            name = p.relative_to(root).as_posix()
            require(not p.is_symlink(), "Symlink in release: " + name)
            if p.is_dir():
                walk(p)
            elif p.parent.name == "__pycache__" and p.suffix == ".pyc":
                continue
            else:
                require(p.is_file(), "Unexpected file type: " + name)
                found.add(name)
    walk(root)
    return found


def check_manifest(root):
    delta = inventory(root) ^ (REQUIRED | {"SHA256SUMS"})
    require(not delta, "Missing or extra release files: " + ", ".join(sorted(delta)))
    entries = {}
    for line in (root / "SHA256SUMS").read_text(encoding="utf-8").splitlines():
        match = re.fullmatch(r"([0-9a-f]{64})  (.+)", line)
        require(match is not None, "Malformed SHA256SUMS line")
        digest, name = match.groups()
        require(name in REQUIRED and name not in entries, "Unexpected or duplicate entry: " + name)
        entries[name] = digest
    require(set(entries) == REQUIRED, "Incomplete SHA256SUMS coverage")
    for name, digest in entries.items():
        require(sha(root / name) == digest, "File mismatch: " + name)


def unique(pairs):
    obj = {}
    for key, value in pairs:
        require(key not in obj, "Duplicate JSON key: " + key)
        obj[key] = value
    return obj


def invalid_constant(text):
    raise ValueError("Non-finite JSON number: " + text)


DECODER = json.JSONDecoder(object_pairs_hook=unique, parse_constant=invalid_constant)


def read(root, name):
    return DECODER.decode((root / name).read_text(encoding="utf-8"))


def embedded(root):
    text = (root / "Ledger.html").read_text(encoding="utf-8")
    markers = list(re.finditer(r"(?m)^\s*const\s+D\s*=\s*", text))
    require(len(markers) == 1, "Expected one ledger dataset")
    view, end = DECODER.raw_decode(text, markers[0].end())
    require(text[end:].lstrip().startswith(";"), "Unexpected ledger data suffix")
    return view


def check_core(root, data):
    counts = {"classes": 47, "sources": 91, "facts": 911, "review": 28}
    require({k: len(v) for k, v in data.items()} == counts, "Core table counts")
    require(len({p["country"] for p in data["classes"]}) == 26, "Country count")
    require(Counter(r["status"] for r in data["facts"]) ==
            {"Documented": 712, "Missing": 172, "Inferred": 27}, "Core statuses")
    for key, records in data.items():
        name = "profiles" if key == "classes" else key
        with (root / "Data" / (name + ".csv")).open(encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream, strict=True)
            require(reader.fieldnames == list(records[0]), "CSV columns: " + name)
            rows = list(reader)
        require(len(rows) == counts[key], "CSV record count: " + name)
        for i, (raw, row) in enumerate(zip(records, rows), 1):
            require(row == {k: "" if v is None else str(v) for k, v in raw.items()},
                    f"CSV {name} record {i}")
    require(sha(root / "Data/data.json") ==
            "db517cfe9543748042844a0cb4fa9ebe20eb79047fd093a5c07a698ab203891a",
            "Core data changed from the reviewed edition")


def check_selection(root, view, receipts):
    jobs = read(root, "Evidence/JIM/jobs.json")
    # The original job extract records navigation even for three pages that
    # did not enter the published source register. Do not invent receipts.
    followed = [["UK0", "UK1", "UK2", "JP0", "JP1", "JP2", "ASC"],
                ["B97", "B99", "B100", "B95", "B96", "B101", "B102", "SEA", "SAB", "ITD"],
                ["USJ"]]
    require(jobs == [dict(pass_no=i, state="done", followed=ids)
                     for i, ids in enumerate(followed, 1)], "JIM pass history")
    outside = {s for job in jobs for s in job["followed"]} - view["sources"].keys()
    require(outside == {"B95", "B96", "B97"}, "Unmapped JIM navigation references")
    selection = read(root, "Evidence/JIM/pass-3.json")
    claim = view["claims"]["F0796"]
    require(selection == dict(jobs[2], selected_document=claim["url"], claim_reference="F0796",
                              scope="Document selection. The length was checked separately against page 8."),
            "JIM pass 3 and F0796")
    r = receipts["USJ"]
    require(claim["source"] == "USJ" and r["url"] == claim["url"] and
            r["bytes_received"] == 1390874 and r["payload_sha256"] ==
            "sha256:48152f0a167de0059e80aa77154d30915849eba3b020a03999c9fe6aa0e26bbf",
            "USJ receipt and selected document")


def check_ocr(root, data, view, beam):
    folder = root / "Evidence/TextIt"
    with (folder / "index.csv").open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream, strict=True))
    runs = {row["run"]: row for row in rows}
    require(len(runs) == len(rows) == 25, "TextIt index count or duplicate run")
    profiles = {p["id"]: p for p in data["classes"]}
    for row in rows:
        key = row["source_id"]
        require(key in profiles[row["class_id"]]["sources"].split(" · ")
                and row["publisher"] == view["sources"][key]["publisher"]
                and row["url"] == view["sources"][key]["url"], "TextIt mapping " + row["run"])
    ref = view["claims"]["F0693"]
    require((ref["id"], ref["source"], ref["field"], ref["value"], ref["unit"]) ==
            ("SE1", "SEGP", "Beam / breadth", "6,2", "m"), "F0693 source reading")
    require(len(beam) == 2, "Expected both beam readings")
    for row, (run, number, output, score) in zip(beam, OCR):
        run_info = runs[run]
        require(row["run"] == run and row["region"] == number and row["ref"] == "F0693"
                and row["source_id"] == run_info["source_id"] == ref["source"]
                and row["page"] == run_info["page"] == "2", "TextIt evidence identity " + run)
        base = f"stage58/raw/{run}/{number}-"
        for field, suffix in (("proof", "proof.png"), ("raw", "Text.txt"), ("altPath", "Alternatives.txt")):
            require(row[field] == base + suffix, "TextIt path " + run)
        require(sha(folder / row["proof"]) == row["proof_sha256"] and
                sha(folder / row["altPath"]) == row["altSha"], "TextIt file hashes " + run)
        alt = (folder / row["altPath"]).read_text(encoding="utf-8")
        require(alt == row["altText"] and row["line"] == 1 and alt.splitlines()[0] == row["example"],
                "TextIt alternatives " + run)
        reading = ref["value"] + " " + ref["unit"]
        require((folder / row["raw"]).read_text(encoding="utf-8") == row["reader_text"] == output
                and row["reader_state"] == "review" and row["ctc"] == score
                and row["visual_reading"] == reading
                and row["check"] == ("exact" if output == reading else "corrected"),
                "TextIt visual comparison " + run)
    require(beam[1]["reader_text"] in beam[0]["altText"].splitlines(), "First reading candidate")


class Links(HTMLParser):
    def __init__(self, path):
        super().__init__()
        self.ids, self.targets = set(), []
        self.feed(path.read_text(encoding="utf-8"))
        self.close()

    def handle_starttag(self, tag, attrs):
        for key, value in attrs:
            if key == "id" and value:
                require(value not in self.ids, "Duplicate HTML id " + value)
                self.ids.add(value)
            if key in ("href", "src") and value:
                self.targets.append(value)


def check_links(root, data, view):
    pages = {name: Links(root / name) for name in REQUIRED if name.endswith(".html")}
    pages["Atlas.html"].ids.update(p["id"] for p in data["classes"])
    pages["Ledger.html"].ids.update(c["key"] for c in view["items"])
    pages["Ledger.html"].ids.update({"audit", "sources", "claims"})
    targets = [(name, link) for name, page in pages.items() for link in page.targets]
    md = (root / "README.md").read_text(encoding="utf-8")
    targets += [("README.md", link) for link in re.findall(r"\]\(([^)]+)\)", md)]
    for name, link in targets:
        u = urlsplit(link)
        if u.scheme == "https" and u.hostname and u.username is None:
            continue
        require(not u.scheme and not u.netloc and not u.path.startswith(("/", "\\")), "Invalid link " + link)
        source = root / name
        dest = (source.parent / unquote(u.path)).resolve() if u.path else source
        require(root in dest.parents and dest.is_file(), f"Broken local link in {name}: {link}")
        if u.fragment:
            page = pages[dest.relative_to(root).as_posix()]
            require(unquote(u.fragment) in page.ids, f"Unknown HTML target in {name}: {link}")


def verify(root, verbose=True):
    root = root.resolve()
    def status(message):
        if verbose:
            print("PASS  " + message)
    check_manifest(root)
    status(f"{len(REQUIRED)} file digests and complete inventory")
    from check_tables import check_tables
    from check_cases import check_cases
    from check_ledger import check_ledger
    from check_views import check_views
    require((root / ".gitattributes").read_bytes() == b"* -text\n", "Git byte preservation")
    require(read(root, "metadata.json") == {
        "name": "JIMNET Atlas", "author": "Riely Dionne", "github": "8-bit-riely",
        "contributor": "JIMNET", "icon": "JIMNET.png"}, "Project attribution")
    require(sha(root / "JIMNET.png") ==
            "0585e7d408c822c353643a39776d1dea2631365d84d78237acc7d6de8d383157",
            "JIMNET icon or embedded attribution changed")
    data, book = read(root, "Data/data.json"), read(root, "Data/ledger.json")
    view = embedded(root)
    receipts = read(root, "Evidence/APPA/connection-receipts.json")
    beam = read(root, "Evidence/TextIt/beam-rows.json")
    check_core(root, data)
    status("47 profiles, 26 countries, 91 core sources, 911 fields and 28 notes across JSON and CSV")
    check_ledger(root, data, book, view, receipts, beam)
    status("918 ledger entries, 29 cases, 95 sources, 83 receipts and 12 web readings")
    status("24 saved rule results and 7 saved decision comparisons")
    check_selection(root, view, receipts)
    check_ocr(root, data, view, beam)
    status("3 JIM selection passes, F0796, 25 TextIt index entries and both Gotland readings")
    check_cases(data)
    status("Public comparisons for the 13 topics covered by R12 through R24")
    check_tables(root, data, receipts)
    status("6 workbook sheets, 5 SQLite tables, evidence view and 5 example queries")
    check_views(root, data, view, receipts, beam)
    check_links(root, data, view)
    status("Atlas, ledger data, 4 HTML slides, TextIt review and static local links")
    status("Riely Dionne and JIMNET project metadata")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--self-test", action="store_true", help="also run negative controls on temporary copies")
    args = cli.parse_args()
    try:
        # The GitHub checkout also carries the byte-for-byte release in
        # Download.html. Compare the source files before using the checkers.
        from io import BytesIO
        from tempfile import TemporaryDirectory
        from zipfile import ZipFile
        from unpack import release_bytes
        payload = release_bytes()
        print("PASS  Complete ZIP digest")
        with TemporaryDirectory(prefix="atlas-release-") as temp:
            with ZipFile(BytesIO(payload)) as archive:
                archive.extractall(temp)
            release = Path(temp) / "Atlas"
            check_manifest(release)
            for name in sorted(REQUIRED):
                if "/" in name or name in ("README.md", "verify.py", "JIMNET.png", "Submarine-Atlas.xlsx"):
                    continue
                # Browser editors can add a final line break to a text file.
                expected = (release / name).read_bytes().rstrip(b"\n")
                require((ROOT / name).read_bytes().rstrip(b"\n") == expected,
                        "Repository source differs from release: " + name)
            print("PASS  Repository copies of HTML, SQL, metadata, attributes and check modules")
            verify(release)
            if args.self_test:
                from regression import run
                run(release, verify, REQUIRED)
        print("Offline comparisons only. No live sources, private checks or models were run.")
        return 0
    except (ValueError, KeyError, OSError, TypeError, IndexError, csv.Error, RuntimeError) as exc:
        print("FAIL  " + str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
