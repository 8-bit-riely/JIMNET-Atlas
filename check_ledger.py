"""Cross-check the sharing edition's ledger, source register and saved results."""

import csv
import hashlib
import json
from collections import Counter
from urllib.parse import urlsplit


# The first label is the broad source category. The CSV and display badges
# use the more specific document types on the right.
SOURCE_TYPES = {
    "Primary · shipyard": ("Primary yard",),
    "Primary · supplier": ("Primary supplier",),
    "Official · navy": ("Naval fact file", "Navy directory", "Navy overview", "Navy release"),
    "Official · government": ("Government",),
    "Official · naval history": ("Navy book", "Naval history"),
    "Official · legislative": ("Legislative record", "Congressional release"),
    "Official · archive": ("Official archive",),
    "Official · museum": ("Official museum",),
    "Official · trial report": ("Naval research release",),
    "Legislative · research": ("Congressional research",),
    "Archive · naval journal": ("Naval journal", "Naval journal · OCR"),
    "Secondary · media": ("News report",),
    "Secondary · academic": ("Academic source",),
}

# These are the seven saved comparisons, not a replay of the model or the
# private validation run. Check the answer key as well as the returned values.
DECISIONS = {
    "us4_ship_lighting_watts": ("D06", "F0867 F0868 F0873", None),
    "us4_led_example_watts": ("D06", "F0868", 5),
    "br2_surface_metric_tonnes": ("D21", "F0082 F0089", None),
    "br4_surface_print": ("D21", "F0089", "1.260 tons"),
    "jp2_same_condition": ("D11", "F0429 F0443", False),
    "cl1_machine_claims_match": ("D22", "F0210 F0221", False),
    "se1_beam_metres": ("D19", "F0693 F0700", 6.2),
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def same_json(a, b):
    # Python equality alone would treat False as 0 and True as 1.
    return json.dumps(a, sort_keys=True, allow_nan=False) == json.dumps(b, sort_keys=True, allow_nan=False)


def csv_index(root, path, key, count):
    with (root / path).open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        names = reader.fieldnames or []
        require(key in names and len(names) == len(set(names)), path + " headers")
        rows = list(reader)
    index = {row[key]: row for row in rows}
    require(len(index) == len(rows) == count, path + " row count or duplicate ID")
    return index


def check_sources(root, data, sources, receipts, proof):
    core = {s["source"]: s for s in data["sources"]}
    require(len(core) == len(data["sources"]) == 91 and len(sources) == 95, "Source counts")
    require(sources.keys() - core.keys() == {"ESB", "ESY", "ESM", "ESN"}, "Supplemental source IDs")
    tiers = csv_index(root, "Data/source-tiers.csv", "source", 95)
    require(tiers == proof["stamps"] and tiers.keys() == sources.keys(), "Source stamps")
    table = csv_index(root, "Evidence/APPA/retrievals.csv", "source", 83)
    require(table.keys() == receipts.keys() == {k for k, s in sources.items() if s["sha256"]},
            "Receipt coverage")
    require(len(core.keys() & receipts.keys()) == 81, "Core receipt count")
    for key, source in sources.items():
        require(source["source"] == key, "Source ID " + key)
        if key in core:
            original = {k: v for k, v in source.items() if k not in ("tier", "trust")}
            require(core[key] == original, "Core source " + key)
        for url in (source["url"], source["parent"] or source["url"]):
            parsed = urlsplit(url)
            require(parsed.scheme == "https" and parsed.hostname and parsed.username is None,
                    "Source URL " + key)
        tier = tiers[key]["tier"]
        require(tier in SOURCE_TYPES[source["tier"]], "Source category " + key)
        require(tiers[key] == {
            "source": key, "tier": tier, "publisher": source["publisher"],
            "published": source["date"], "url": source["url"],
            "access_date_local": source["accessed"], "body_sha256": source["sha256"],
        }, "Source register " + key)
        if key in receipts:
            require(source["trust"] == "File matched" and source["method"] in ("APPA • PDF", "APPA • HTML"),
                    "Capture label " + key)
            size = receipts[key]["bytes_received"]
            require(type(size) is int and size > 0, "Receipt size " + key)
            expected = dict(source=key, status="loaded", url=source["url"],
                            payload_sha256="sha256:" + source["sha256"], bytes_received=size)
            require(receipts[key] == expected, "APPA source or digest " + key)
            require(table[key] == {k: str(v) for k, v in expected.items()}, "APPA retrieval CSV " + key)
        else:
            require(source["sha256"] == "" and source["trust"] == "Web reading"
                    and source["method"] in ("Web • direct", "Web • PDF text"), "Web reading " + key)
    return tiers


def check_cases(root, data, cases, claims):
    table = csv_index(root, "Data/ledger-cases.csv", "key", 29)
    require(len(cases) == 29 and len(data["review"]) == 28, "Case and review counts")
    require({c["key"] for c in cases} == {"D%02d" % n for n in range(1, 30)}, "Case IDs")
    links = {ref: set() for ref in claims}
    for case in cases:
        key = case["key"]
        flat = {k: " | ".join(v) if isinstance(v, list) else "" if v is None else v
                for k, v in case.items()}
        require(table[key] == flat, "Case CSV " + key)
        if key != "D29":
            note = data["review"][int(key[1:]) - 1]
            require(all(case[k] == v for k, v in note.items()), "Review note " + key)
        refs = case["left"] + case["right"] + case["extra"]
        require(case["left"] and case["right"] and len(refs) == len(set(refs))
                and set(refs) <= claims.keys(), "Claim references " + key)
        require(case["id"] in {claims[r]["id"] for r in refs}, "Case profile " + key)
        tags = {claims[r]["source"] for r in refs}
        require(tags == set(case["tags"]) and len(tags) == len(case["tags"])
                and set(case["sources"].split(" · ")) <= tags, "Source references " + key)
        for ref in refs:
            links[ref].add(key)
    return links


def check_claims(root, data, book, claims, tiers, links):
    profiles = {p["id"]: p for p in data["classes"]}
    require(len(profiles) == len(data["classes"]) == 47, "Profile IDs")
    require(len(data["facts"]) == 911 and len(book["supplement"]) == 7, "Claim counts")
    table = csv_index(root, "Data/ledger-claims.csv", "ref", 918)
    require(len(claims) == 918 and claims.keys() == table.keys(), "Viewer claim IDs")
    require(Counter(c["status"] for c in claims.values()) ==
            {"Documented": 719, "Missing": 172, "Inferred": 27}, "Claim statuses")
    for n, fact in enumerate(data["facts"], 1):
        ref = "F%04d" % n
        original = {k: v for k, v in claims[ref].items() if k not in ("ref", "assessment", "cases")}
        require(original == fact, "Core claim " + ref)
    for n, extra in enumerate(book["supplement"], 1):
        ref = "S%02d" % n
        require(claims[ref] == extra, "Supplemental claim " + ref)
    for ref, claim in claims.items():
        profile = profiles[claim["id"]]
        key = claim["source"]
        source = book["sources"][key]
        require(claim["ref"] == ref and claim["cases"] == " ".join(sorted(links[ref])),
                "Reverse case references " + ref)
        require(all(claim[k] == profile[k] for k in ("name", "country")), "Claim profile " + ref)
        trail = source["trail"]
        if ref.startswith("F"):
            require(key in profile["sources"].split(" · "), "Profile source " + ref)
            if source["parent"]:
                trail += " • " + source["parent"]
        require(claim["trail"] == trail and claim["locator"]
                and all(claim[k] == source[k] for k in ("url", "date")), "Citation " + ref)
        assessment = {"Documented": source["trust"], "Missing": "No selected value",
                      "Inferred": "Inferred"}[claim["status"]]
        require(claim["assessment"] == assessment and bool(claim["value"]) == (claim["status"] != "Missing"),
                "Claim assessment " + ref)
        columns = ("language", "publisher", "title", "method", "parent", "accessed", "sha256")
        row = dict(claim, tier=tiers[key]["tier"])
        row.update({k: source[k] for k in columns})
        require(table[ref] == row, "Claim CSV " + ref)


def check_results(root, view, links):
    folder = root / "Evidence/Checks"
    rules = json.loads((folder / "dataset.json").read_text(encoding="utf-8"))
    saved = json.loads((folder / "decisions.json").read_text(encoding="utf-8"))
    require(same_json(view["rules"], rules) and same_json(view["review"], saved), "Viewer saved results")
    require(len(rules) == 24 and {r["id"] for r in rules} == {"R%02d" % n for n in range(1, 25)},
            "Dataset rule IDs")
    for rule in rules:
        require(rule["passed"] is True and rule["caught"] is True
                and all(rule[k] for k in ("title", "detail", "probe")), "Saved rule " + rule["id"])
    require(saved["accepted"] is True and same_json(saved["negative_controls_rejected"], 7),
            "Saved decision summary")
    checks = saved["checks"]
    require(len(checks) == 7 and {d["key"] for d in checks} == DECISIONS.keys(), "Saved decision IDs")
    for check in checks:
        key = check["key"]
        case, refs, expected = DECISIONS[key]
        require(check["case"] == case and check["refs"] == refs and
                all(case in links[r] for r in refs.split()), "Decision references " + key)
        require(check["passed"] is True and same_json(check["expected"], expected)
                and same_json(check["returned"], expected), "Decision type or value " + key)
    lighting = {"D06": ["F0873", "R21"], "D02": ["F0061", "R22"], "D28": ["F0781", "R20"]}
    require(view["proof"]["decisions"] == lighting, "Lighting decision links")
    for case, (ref, _) in lighting.items():
        claim = view["claims"][ref]
        require(case in links[ref] and claim["field"] == "Interior lighting power"
                and claim["status"] == "Missing", "Lighting decision " + case)


def check_ledger(root, data, book, view, receipts, beam):
    """Raise ValueError on a mismatch. No network requests or model runs."""
    try:
        digest = hashlib.sha256((root / "Data/data.json").read_bytes()).hexdigest()
        require(book["atlas_sha256"] == view["pin"] == digest, "Ledger dataset digest")
        require(view["sources"] == book["sources"] and view["items"] == book["cases"],
                "Viewer sources or cases")
        require(view["portable"] is False and not view["pictures"], "Sharing edition evidence mode")
        proof = view["proof"]
        require(len(beam) == 2 and same_json(proof["steps"], {"beam": beam}), "Viewer TextIt rows")
        tiers = check_sources(root, data, book["sources"], receipts, proof)
        links = check_cases(root, data, book["cases"], view["claims"])
        check_claims(root, data, book, view["claims"], tiers, links)
        check_results(root, view, links)
    except (KeyError, IndexError, TypeError, AttributeError, csv.Error, OSError) as exc:
        raise ValueError("Missing or invalid ledger data: %s" % exc) from exc
