"""Independent public checks of the data behind topics R12 through R24.

F numbers refer to one-based positions in the frozen facts list. These tests
compare published readings and selected profile values without fetching sources.
"""

from collections import defaultdict
from decimal import Decimal, InvalidOperation
import re
from unicodedata import normalize


BEAM = "Beam / breadth"
HULL = "Pressure hull diameter"
SURFACE = "Surface displacement"
SUBMERGED = "Submerged displacement"
UNSPECIFIED = "Displacement • basis unspecified"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def conversions(facts, profiles):
    # Each metric conversion follows its feet reading in this edition. Six
    # Canadian readings also have an original feet-and-inches row before it.
    mixed, metric = set(), set()
    for n, result in enumerate(facts, 1):
        if not result["field"].endswith(" conversion"):
            continue
        msg = "R12 conversion F%04d" % n
        profile, field = result["id"], result["field"][:-len(" conversion")]
        column = {"Length": "length_m", BEAM: "width_m"}[field]
        source = facts[n - 2]
        require(n >= 2 and source["unit"] == "feet" and source["field"] == field
                and result["unit"] == "m" and result["status"] == "Inferred"
                and all(result[k] == source[k] for k in ("source", "id", "original")), msg)
        feet = Decimal(source["value"])
        if source["status"] == "Inferred":
            printed = facts[n - 3]
            parts = re.fullmatch(r"(\d+) ft (\d+) in", printed["value"])
            require(n >= 3 and parts and int(parts[2]) < 12 and printed["status"] == "Documented"
                    and printed["unit"] == "" and printed["value"] in printed["original"]
                    and all(printed[k] == source[k] for k in ("id", "source", "field", "original")), msg)
            exact = Decimal(parts[1]) + Decimal(parts[2]) / 12
            require(feet == exact.quantize(Decimal("0.0000000001")), msg + " mixed units")
            feet = exact
            mixed.add(n - 1)
        else:
            require(source["status"] == "Documented", msg)
        metres = (feet * Decimal("0.3048")).quantize(Decimal("0.01"))
        require(Decimal(result["value"]) == metres and profiles[profile][column] == float(metres), msg)
        metric.add(n)
    require(mixed == {145, 148, 166, 169, 187, 190}, "R12 six mixed-unit conversions")
    require(metric == {131, 146, 149, 167, 170, 188, 191, 788, 790, 810, 812, 832,
                       834, 854, 856, 880, 882, 905}, "R12 eighteen metric conversions")


def widths(rows, profiles):
    # Prefer the reported beam, then an explicit hull diameter, then a
    # generic diameter. Inconsistent measurements do not establish a width.
    for key, profile in profiles.items():
        values = defaultdict(set)
        for fact in rows[key]:
            field = fact["field"]
            if field == BEAM + " conversion":
                field = BEAM
            if field not in (BEAM, HULL, "Diameter") or fact["status"] == "Missing":
                continue
            unit = normalize("NFKC", fact["unit"])
            if unit in ("feet", ""):
                continue
            require(unit in ("m", "metros", "metres", "mètres", "mtrs.", "meter", "公尺"),
                    "R13 width unit " + key)
            number = normalize("NFKC", fact["value"]).lstrip("≈").replace(",", ".")
            values[field].add(float(number))
        expected = ("Not stated", None)
        for field in (BEAM, HULL, "Diameter"):
            if values[field]:
                if len(values[field]) == 1:
                    expected = (field, next(iter(values[field])))
                break
        require((profile["width_basis"], profile["width_m"]) == expected, "R13 width basis " + key)


def check_cases(data):
    """Raise ValueError when a public comparison or conversion no longer holds."""
    try:
        _check(data)
    except (KeyError, TypeError, IndexError, AttributeError, InvalidOperation, OverflowError) as exc:
        raise ValueError("Invalid field in public case checks: %s" % exc) from exc


def _check(data):
    facts = data["facts"]
    profiles = {p["id"]: p for p in data["classes"]}
    rows = defaultdict(list)
    for f in facts:
        rows[f["id"]].append(f)
    require(len(profiles) == len(data["classes"]) == 47 and rows.keys() == profiles.keys()
            and len(facts) == 911, "Expected 47 profiles and 911 field records")

    def reading(n, key, source, field, value, unit="", qualifier=None):
        f = facts[n - 1]
        require((f["id"], f["source"], f["field"], f["value"], f["unit"], f["status"]) ==
                (key, source, field, value, unit, "Documented")
                and (qualifier is None or qualifier == f["qualifier"]), "Reading F%04d (%s %s)" % (n, key, field))

    def selected(rule, key, **fields):
        for field, expected in fields.items():
            require(profiles[key][field] == expected, "%s %s %s" % (rule, key, field))

    conversions(facts, profiles)
    widths(rows, profiles)
    selected("R13", "PT1", width_basis=HULL, width_m=6.3)
    reading(336, "GR1", "GR", "Source check", "65.3/7.9/7.5", "m", "Individual axes are unlabelled")
    selected("R13", "GR1", length_m=None, width_m=None)
    axes = [(f["field"], f["status"], f["value"]) for f in rows["GR1"]
            if f["field"] in ("Length", BEAM, "Draught")]
    require(axes == [("Length", "Missing", ""), (BEAM, "Missing", "")], "R13 Greek dimensions")

    reading(82, "BR2", "BR3", SURFACE, "1.400", "t")
    reading(89, "BR2", "BR4", SURFACE, "1.260", "tons")
    reading(90, "BR2", "BR4", SUBMERGED, "1.440", "tons")
    selected("R14", "BR2", surface_t=None, submerged_t=None, other_displacement="1,440 tons (submerged)")
    reading(713, "SE2", "SEB", UNSPECIFIED, "1 925", "tons")
    selected("R15", "SE2", surface_t=None, submerged_t=None, other_displacement="1 925 tons (basis unstated)")

    for n, source, length, draft, power, unit in (
        (204, "CL6", "66,4", "5,2", "2.3", "mtrs."), (217, "CL2", "66", "5,5", "2.9", "m")
    ):
        reading(n, "CL1", source, "Length", length, unit)
        reading(n + 1, "CL1", source, BEAM, "6,2", unit)
        reading(n + 2, "CL1", source, "Draught", draft, unit)
        reading(210 if source == "CL6" else 221, "CL1", source, "Installed power", power, "MW")
    reading(207, "CL1", "CL6", SURFACE, "1.564", "tons")
    reading(208, "CL1", "CL6", SUBMERGED, "1.711", "tons")
    reading(220, "CL1", "CL2", UNSPECIFIED, "1.700", "tons")
    selected("R16", "CL1", length_m=66.4, surface_t=None, submerged_t=None,
             other_displacement="1,564 tons (surface) · 1,711 tons (submerged)")

    reading(429, "JP2", "JP2", "Standard displacement", "２,９５０", "ｔ")
    reading(439, "JP2", "JF", "Standard displacement", "約２，９５０", "ｔ")
    reading(443, "JP2", "JPS", SUBMERGED, "4,100", "tonnes", "Jinryu only")
    reading(430, "JP2", "JP2", "Length", "８４", "ｍ")
    reading(445, "JP2", "JPS", "Length", "84.0", "meters")
    selected("R17", "JP2", length_m=84, width_m=9.1, surface_t=None,
             submerged_t=4100, other_displacement="2,950 t (standard)")
    for n, field, value, unit in (
        (510, "Length", "56.03", "metros"), (517, "Length", "55.9", "metros"),
        (511, BEAM, "6.24", "metros"), (518, BEAM, "6.3", "metros"),
        (513, SUBMERGED, "mil 180", "toneladas"), (520, SURFACE, "1,180", "toneladas"),
        (521, SUBMERGED, "1,285", "toneladas"), (516, "Crew", "40", ""), (525, "Crew", "35", "hombres"),
        (514, "Surface speed", "12", "nudos"), (522, "Surface speed", "11", "nudos"),
        (515, "Submerged speed", "22", "nudos"), (523, "Submerged speed", "21", "nudos")
    ):
        reading(n, "PE1", "PE", field, value, unit)
    selected("R18", "PE1", length_m=None, width_m=None, surface_t=None, submerged_t=None,
             other_displacement="Not stated", performance="Not stated", crew="Disputed • 35 or 40")
    reading(378, "ID1", "IDN", "Crew", "40", qualifier="Accommodation capacity")
    reading(379, "ID1", "IDN", "Crew", "41 aboard", qualifier="Reported at handover")
    selected("R19", "ID1", crew="41 aboard at handover")

    for key, records in rows.items():
        totals = [(f["status"], f["value"], f["unit"]) for f in records if f["field"] == "Interior lighting power"]
        require(totals == [("Missing", "", "")], "R20 lighting total " + key)
        notes = [f["value"] for f in records if f["field"] == "Interior lighting"]
        selected("R20", key, lighting=" · ".join(notes + ["Total lighting power unavailable"]))
    reading(778, "GB3", "UBD", "Interior lighting", "Day and night lighting modes", qualifier="Design feature only")
    reading(867, "US4", "ONR", "Fixture count", "33", "fixtures", "USS New Hampshire trial only, mix unspecified")
    reading(868, "US4", "ONR", "Interior lighting", "LED berth light 5 W",
            qualifier="Program example per fixture. Exact trial fit unconfirmed")
    reading(869, "US4", "ONR", "Interior lighting", "Fluorescent berth light >10 W", qualifier="Comparator per fixture")
    reading(58, "AU1", "OX", "Fixture count", "326", "luminaires", "Initial boat only")
    reading(59, "AU1", "OXP", "Fixture count", "326", "luminaires", "Same initial boat")
    reading(60, "AU1", "OXP", "Interior lighting", "Follow-on contract for five more boats",
            qualifier="No installed wattage specified")
    require(sum(f["field"] == "Fixture count" for f in facts) == 3, "R21/R22 fixture count coverage")

    # Require each report edition to provide its own three readings.
    variants = (("360", "33", "≈6,900"), ("353", "40", "9,138"), ("453", "40", "12,158"),
                ("377", "34", "≈7,800"), ("461", "34", "≈10,200"))
    for n, (length, beam, tons) in enumerate(variants, 1):
        key = "US%d" % n
        for source in ("USD", "USDP", "USJ"):
            values = [(f["field"], f["value"], f["unit"]) for f in rows[key]
                      if f["source"] == source and f["status"] == "Documented"
                      and f["field"] in ("Length", BEAM, SUBMERGED)]
            expected = [("Length", length, "feet"), (BEAM, beam, "feet"), (SUBMERGED, tons, "tons")]
            require(sorted(values) == sorted(expected), "R23 report edition " + key + " " + source)
        selected("R23", key, surface_t=None, submerged_t=None, other_displacement=tons + " tons (submerged)")

    reading(629, "ZA1", "ZAB", "Diameter", "≈6.2", "m")
    reading(630, "ZA1", "ZAB", UNSPECIFIED, "≈1,450", "t")
    reading(631, "ZA1", "ZAB", "Crew", "35", "persons")
    reading(632, "ZA1", "ZA0", "Source check", "30", "crew", "Manthatisi delivery voyage only")
    selected("R24", "ZA1", width_basis="Diameter", crew="35 persons", surface_t=None,
             submerged_t=None, other_displacement="≈1,450 t (basis unstated)")
    for n, source, label in ((275, "EG", HULL), (280, "EG2", "Diameter")):
        reading(n, "EG1", source, label, "≈6.2", "m")
        reading(n + 1, "EG1", source, SURFACE, "≈1,450", "t")
        reading(n + 2, "EG1", source, SUBMERGED, "≈1,600", "t")
        reading(n + 3, "EG1", source, "Crew", "30")
    selected("R24", "EG1", width_basis=HULL, crew="30", surface_t=1450, submerged_t=1600)
