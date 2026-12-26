"""Compare the static HTML tables and selected slide content with the release data.

No rendering engine is involved. These checks do not test browser behaviour,
recognize text from images, verify external URLs or replay the original work.
"""
from collections import defaultdict
import csv
from html.parser import HTMLParser
from pathlib import PurePosixPath


def _equal(actual, expected, where):
    if actual != expected:
        raise ValueError(f"{where}: expected {expected!r}, found {actual!r}")


def _clean(text):
    return " ".join(text.split())


class _Element:
    def __init__(self, name, attrs=()):
        self.name = name
        self.attr = dict(attrs)
        self.children = []

    def find(self, name, css=None):
        """All matching descendants, in document order."""
        found = []
        for child in self.children:
            if isinstance(child, _Element):
                if child.name == name and (css is None or css in child.attr.get("class", "").split()):
                    found.append(child)
                found.extend(child.find(name, css))
        return found

    def one(self, name, css=None):
        matches = self.find(name, css)
        _equal(len(matches), 1, f"{self.name} / {name} {css or ''} count")
        return matches[0]

    def text(self):
        chunks = (c.text() if isinstance(c, _Element) else c for c in self.children)
        return _clean(" ".join(chunks))

    def texts(self, name, css=None):
        return [c.text() for c in self.find(name, css)]


class _Page(HTMLParser):
    """A small parser for this bundle's explicit, nested HTML tags."""
    def __init__(self, path):
        super().__init__()
        self.stack = [_Element("document")]
        self.feed(path.read_text(encoding="utf-8"))
        self.close()
        _equal(len(self.stack), 1, f"Unclosed elements in {path.name}")
        self.doc = self.stack[0]

    def handle_starttag(self, tag, attrs):
        element = _Element(tag, attrs)
        self.stack[-1].children.append(element)
        if tag not in {"meta", "br", "input", "img", "col", "hr", "link"}:
            self.stack.append(element)

    def handle_endtag(self, tag):
        _equal(self.stack[-1].name, tag, "HTML closing tag")
        self.stack.pop()

    def handle_data(self, data):
        self.stack[-1].children.append(data)


def _reading(fact):
    return _clean((fact["value"] or "—") + " " + fact["unit"])


def _dimension(profile, facts, key, field):
    value = profile[key]
    if value is None:
        return "—"
    approximate = any(f["field"] == field and f["value"].startswith("≈") for f in facts)
    return ("≈" if approximate else "") + f"{value:,g}"


def _display(value):
    return "—" if value == "Not stated" else _clean(value)


def _atlas(doc, data, counts):
    summary = "{} profiles across {} countries · {} source records · {} review notes"
    _equal(doc.one("header").one("p").text(), summary.format(*counts), "Atlas counts")
    groups = [g for g in doc.find("tbody") if "data-i" in g.attr]
    _equal([g.attr["data-i"] for g in groups], [c["id"] for c in data["classes"]], "Atlas profiles")
    facts, notes = defaultdict(list), defaultdict(list)
    for i, fact in enumerate(data["facts"], 1):
        facts[fact["id"]].append((f"F{i:04d}", fact))
    for note in data["review"]:
        notes[note["id"]].append(_clean("{issue} · {sources} {observations} {treatment}".format(**note)))
    _equal(len(doc.find("aside")), len(data["review"]), "Atlas review count")
    _equal(len(doc.find("table", "facts")), counts[0], "Atlas tables")
    for group, p in zip(groups, data["classes"]):
        key = p["id"]
        records = [r for _, r in facts[key]]
        _equal(group.attr.get("data-n"), p["country"], f"{key} country filter")
        _equal(group.attr.get("data-sources", "").split(), p["sources"].split(" · "), f"{key} source IDs")
        terms = " ".join([str(v) for v in p.values()] + [r["original"] for r in records]).lower()
        _equal(group.attr.get("data-terms"), terms, f"Atlas {key} search index")
        row = group.one("tr", "headrow")
        width = _dimension(p, records, "width_m", p["width_basis"])
        if p["width_m"] is not None:
            width += " " + p["width_basis"]
        expected = [
            f"{p['name']} {key} · {len(records)} records", p["country"],
            _dimension(p, records, "length_m", "Length"), width,
            _dimension(p, records, "surface_t", "Surface displacement"),
            _dimension(p, records, "submerged_t", "Submerged displacement"),
            *(_display(p[k]) for k in ("other_displacement", "crew", "performance"))
        ]
        _equal(row.texts("td"), expected, f"Atlas {key} summary")
        detail = group.one("tr", "info")
        _equal(detail.attr.get("id"), "detail-" + key, f"{key} expansion target")
        _equal(row.one("button").attr.get("aria-controls"), "detail-" + key, f"{key} expansion button")
        _equal(detail.one("h2").text(), p["name"], f"{key} profile title")
        _equal(detail.texts("aside"), notes[key], f"{key} review notes")
        grid = [("Builder", "builder"), ("Design or series", "generation"),
                ("Construction", "construction"), ("Propulsion", "propulsion"),
                ("Equipment", "equipment"), ("Lighting", "lighting")]
        _equal(detail.one("div", "grid").texts("div"),
               [label + " " + _display(p[k]) for label, k in grid], f"{key} details")
        rows = detail.one("table", "facts").one("tbody").find("tr")
        _equal(len(rows), len(records), f"{key} record count")
        for tr, (ref, f) in zip(rows, facts[key]):
            _equal(tr.attr.get("class"), f["status"], f"Atlas {ref} status")
            _equal(tr.texts("td"), [
                _clean(f["field"] + " " + f["status"]), _reading(f),
                _clean(f["original"]), _clean(f["qualifier"]),
                _clean("{source} ↗ · {date} {locator}".format(**f))
            ], f"Atlas {ref} cells")
            _equal(tr.one("a").attr.get("href"), f["url"], f"Atlas {ref} source URL")


def _overview(main, profiles, counts):
    labels = ("Profiles", "Countries", "Source records", "Review notes")
    _equal(main.one("div", "nums").texts("div"), [f"{n} {label}" for n, label in zip(counts, labels)],
           "Slide 1 counts")
    expected = []
    for key in ("AR1", "AU1", "BR2", "CA1", "DE1", "JP2", "SE1", "US1"):
        p = profiles[key]
        expected.append([p["name"], p["country"], f"{p['length_m']:g} m", key])
    _equal([tr.texts("td") for tr in main.one("tbody").find("tr")], expected, "Slide 1 lengths")


def _tupi(main, profiles, view):
    claims = view["claims"]
    _equal(profiles["BR2"]["surface_t"], None, "Tupi surface selection")
    _equal(main.one("h2").text(), claims["F0082"]["field"], "Slide 2 field")
    panels = main.one("div", "pair").find("div", "pad")
    _equal(len(panels), 2, "Slide 2 sources")
    for panel, ref, label in zip(panels, ("F0082", "F0089"), ("Navy book · p. 98", "Journal table · p. 5")):
        f = claims[ref]
        _equal((f["id"], f["field"]), ("BR2", "Surface displacement"), ref)
        _equal(panel.text(), f"{f['source']} {ref} {_reading(f)} {f['original']} {label}", f"Slide 2 {ref}")
    checks = view["rules"]
    passed = sum(rule["passed"] for rule in checks)
    _equal(main.find("span", "badge")[0].text(), f"Saved checks · {passed}/{len(checks)} passed", "Slide 2 checks")
    _equal(main.one("div", "note").one("b").text(), "Comparison withheld", "Slide 2 decision")
    light = claims["F0098"]
    _equal((light["id"], light["field"], light["status"], light["value"]),
           ("BR2", "Interior lighting power", "Missing", ""), "F0098")
    _equal(main.one("div", "item").one("div", "spread").text(), "Separate field / F0098 Unavailable",
           "Slide 2 lighting")
    if "L.260" in main.text():
        raise ValueError("Slide 2 contains an unsupported OCR quotation")


def _textit(main, prefix, beam, claims):
    _equal(main.find("span", "badge")[0].text(), "Beam · F0693", "TextIt claim ID")
    panels = main.one("div", "pair").find("div", "pad")
    _equal(len(panels), 2, "TextIt panels")
    _equal(len(beam), 2, "TextIt beam rows")
    reading = _reading(claims["F0693"])
    for panel, row in zip(panels, beam):
        label = "TextIt " + row["run"]
        _equal((row["ref"], row["visual_reading"]), ("F0693", reading), label + " reading")
        picture = panel.one("img")
        _equal(picture.attr.get("src"), prefix + row["proof"], label + " image")
        _equal(picture.attr.get("alt"), "Printed " + reading, label + " alternate text")
        _equal(panel.one("span", "big").text(), row["reader_text"], label + " reader output")
        _equal(panel.one("code").text(), row["example"], label + " candidate")
        _equal(panel.texts("div", "file"), [
            row["run"] + " / " + PurePosixPath(row["proof"]).name, PurePosixPath(row["altPath"]).name
        ], label + " file captions")
        matches = row["reader_text"] == row["visual_reading"]
        _equal(panel.one("span", "badge").text(), "Image match" if matches else "Misread", label + " badge")
    _equal(main.one("div", "note").one("b").text(), f"The verified beam is {reading}.", "TextIt result")
    if not all(f'“{row["reader_state"]}”' in main.one("p", "sub").text() for row in beam):
        raise ValueError("TextIt reader state")


def _catalog(root, review, sources):
    with (root / "Evidence/TextIt/index.csv").open(encoding="utf-8-sig", newline="") as f:
        index = list(csv.DictReader(f))
    bodies = review.one("div", "catalog").one("table").find("tbody")
    actual = []
    for body in bodies:
        for row in body.find("tr"):
            actual.append((body.attr.get("id"), row.attr.get("id"), row.texts("td"), row.one("a").attr.get("href")))
    _equal(len(actual), len(index), "TextIt catalog length")
    for record, item in zip(index, actual):
        run, src = record["run"], record["source_id"]
        _equal(record["url"], sources[src]["url"], run + " publication URL")
        page = record["page"]
        _equal(item, (src, run, [run, _clean(record["original_table"]), record["publisher"], f"p. {page} ↗"],
                      record["url"] + "#page=" + page), f"TextIt catalog {run}")


def _provenance(main, claims, receipts):
    f, receipt = claims["F0796"], receipts["USJ"]
    _equal(main.one("section").find("div", "line")[0].text(), "{source} / {name} / {ref}".format(**f),
           "Slide 4 claim")
    _equal(main.one("span", "badge").text(), f["status"], "Slide 4 status")
    _equal(main.one("div", "mono").text(), "status {status} · bytes_received {bytes_received}".format(**receipt),
           "Slide 4 receipt")
    _equal(main.one("div", "hash").text(), "SHA-256 " + receipt["payload_sha256"].split(":", 1)[1],
           "Slide 4 full hash")
    _equal(main.one("pre").text(),
           "SELECT value, unit FROM facts WHERE source = '{source}' AND id = '{id}' AND field = '{field}';".format(**f),
           "Slide 4 SQL")
    _equal(main.one("div", "sheet").one("div", "spread").text(),
           _reading(f) + " " + f["locator"].split(" • ")[0].replace(", ", " · "), "Slide 4 reading and pages")
    _equal(_reading(f), "360 feet", "F0796")


def check_views(root, data, view, receipts, beam):
    """Raise ValueError if a checked static view differs from its backing data."""
    try:
        profiles = {p["id"]: p for p in data["classes"]}
        counts = (len(profiles), len({p["country"] for p in profiles.values()}),
                  len(data["sources"]), len(data["review"]))
        _atlas(_Page(root / "Atlas.html").doc, data, counts)
        slides = [_Page(root / name).doc.one("main") for name in (
            "01-Atlas.html", "02-Tupi.html", "03-TextIt.html", "04-Provenance.html"
        )]
        _overview(slides[0], profiles, counts)
        _tupi(slides[1], profiles, view)
        _textit(slides[2], "Evidence/TextIt/", beam, view["claims"])
        _provenance(slides[3], view["claims"], receipts)
        review = _Page(root / "Evidence/TextIt/Review.html").doc
        _textit(review.one("main"), "", beam, view["claims"])
        _equal(review.one("main").text(), slides[2].text(), "Slide 3 and TextIt review")
        _catalog(root, review, view["sources"])
    except (KeyError, IndexError, TypeError, AttributeError) as exc:
        raise ValueError(f"Incomplete HTML or view data: {exc}") from exc
