"""Canonical club order for every list of clubs: longest first.

Every list of clubs — stat tables, chart lanes, filter dropdowns, legend and
chip order — starts with the driver and works down the bag: woods (3W before
7W), hybrids, irons (3-iron before 9-iron), wedges from the lowest loft up
(PW … 56°, 60°), then the putter, and anything unrecognizable last.

Averaging carry distances to order clubs breaks on a mis-hit session or a
mislabeled club; this key reads the name itself (`pretty_club` at
`parser.py:20` normalizes "4Iron" to "4 Iron"), so the order is stable.
"""

import re

# Bucket order: driver → woods → hybrids → irons → wedges → putter → unknown.
DRIVER, WOOD, HYBRID, IRON, WEDGE, PUTTER, UNKNOWN = range(7)
_FAMILY_RANK = {DRIVER: 0, WOOD: 1, HYBRID: 2, IRON: 3, WEDGE: 4,
                PUTTER: 5, UNKNOWN: 6}

# Nominal lofts so wedges and irons sort by distance: within a family the
# LONGEST (lowest-loft) club sorts first — PW before GW before 60°,
# 3-iron before 9-iron.
_PITCHING, _APPROACH, _GAP, _WEDGE, _SAND, _LOB = 46.0, 50.0, 52.0, 53.0, 55.0, 59.0
_WEDGE_ALIASES = {
    "pw": _PITCHING, "pitching": _PITCHING, "pitching wedge": _PITCHING,
    "gap": _GAP, "gw": _GAP, "gap wedge": _GAP,
    "approach": _APPROACH, "aw": _APPROACH, "approach wedge": _APPROACH,
    "sand": _SAND, "sw": _SAND, "sand wedge": _SAND,
    "lob": _LOB, "lw": _LOB, "lob wedge": _LOB,
    "wedge": _WEDGE, "wedges": _WEDGE,
}
# joined spellings for raw (un-pretty'd) upstream names like "PitchingWedge"
_WEDGE_ALIASES.update({k.replace(" ", ""): v for k, v in list(_WEDGE_ALIASES.items())})
_ALONE = {
    "driver": DRIVER, "drivers": DRIVER, "1w": DRIVER,
    "putter": PUTTER, "putters": PUTTER, "pt": PUTTER,
    "iron": IRON, "irons": IRON,
    "hybrid": HYBRID, "hybrids": HYBRID, "utility": HYBRID,
    "u": HYBRID, "utility wood": HYBRID,
    "wood": WOOD, "woods": WOOD, "fairway wood": WOOD,
}
_ALONE.update({k.replace(" ", ""): v for k, v in list(_ALONE.items())})

_NUMBERED = re.compile(
    r"^(?P<num>\d+(?:\.\d+)?)"
    r"(?P<sep>\s*(?:degree)?s?\s*degrees?)?"
    r"\s*(?P<tail>.*)$")
_BARE_DEG = re.compile(
    r"^(?P<num>\d+(?:\.\d+)?)"
    r"\s*(?:degree)?s?\s*degrees?$")
_LETTERS = re.compile(r"^(?P<pre>[a-z]+)(?P<num>\d+)(?P<post>[a-z]*)$")
_COMPACT_FAMILY = {"h": HYBRID, "i": IRON, "w": WOOD}


def club_sort_key(name):
    """Sort key placing a club name longest-club-first.

    `(family_rank, rank, ...)`: driver → woods → hybrids → irons → wedges →
    putter → unknown, and within a family the longest club first — wedges and
    irons ascend by loft (3-iron before 9-iron, PW before 60°), woods and
    hybrids by club number (3-wood before 7-wood). Equal keys fall back to
    the name, so ties are stable. Unrecognized names form their own
    alphabetical block at the end, with `pretty_club`'s "Unknown" sentinel
    last of all.
    """
    loft, family = _loft_and_family(name)
    unknown = family == UNKNOWN
    if loft is not None:  # wedges and irons: longest (lowest loft) first
        rank = loft
    elif family in (HYBRID, WOOD):  # numbered clubs: 3W, 5W, 7W
        rank = _leading_number(name)
    else:  # driver / putter / unknown: name alphabetical
        rank = 0.0
    return (_FAMILY_RANK[family], rank, unknown,
            (name or "") if unknown else "", (name or "").casefold())


def _leading_number(name):
    m = re.search(r"\d+(?:\.\d+)?", str(name or ""))
    return float(m.group()) if m else 0.0


def sort_clubs(names):
    """Club names (or any strings) in canonical order, driver first."""
    return sorted(names, key=club_sort_key)


def sort_values(frame, column="club"):
    """A DataFrame in club order (`column`), stable inside each club."""
    if frame.empty or column not in frame.columns:
        return frame
    keys = list(map(club_sort_key, frame[column]))
    order = sorted(range(len(keys)), key=keys.__getitem__)
    return frame.iloc[order]


def club_family(name):
    """Return the club family used to choose a face shape for a club name.

    ``driver``, ``fairway`` (wood/hybrid), ``iron`` and ``wedge`` each have a
    representative face outline in the impact view. Putter and unrecognised
    clubs deliberately return ``None`` rather than being assigned a
    misleading substitute outline.
    """
    _loft, family = _loft_and_family(name)
    return {
        DRIVER: "driver",
        WOOD: "fairway",
        HYBRID: "fairway",
        IRON: "iron",
        WEDGE: "wedge",
    }.get(family)


def _loft_and_family(raw):
    # mirror pretty_club's digit→letter split so upstream spellings like
    # "50Wedge" parse as "50 Wedge"; lowercasing makes a CamelCase-only split
    # impossible, and bare CamelCase ("PitchingWedge") is matched downstream
    # by its own alias entry
    name = re.sub(r"[-_/.]+", " ", str(raw or "")).lower()
    name = re.sub(r"(?<=\d)(?=[a-z])", " ", name)
    name = re.sub(r"\s+", " ", name).strip()
    if not name or name == "unknown":
        return None, UNKNOWN

    if name in _ALONE:
        return None, _ALONE[name]
    if name in _WEDGE_ALIASES:
        return _WEDGE_ALIASES[name], WEDGE
    # compact CamelCase with no digit boundary: raw upstream spellings like
    # "PitchingWedge" (one lowercased word; matched via the joined alias keys)
    joined = name.replace(" ", "")
    if joined in _WEDGE_ALIASES:
        return _WEDGE_ALIASES[joined], WEDGE
    if joined in _ALONE:
        return None, _ALONE[joined]

    m = _NUMBERED.match(name)
    if m:
        num = float(m["num"])
        tail = m["tail"].strip()
        if not tail:
            # a bare number: an angle wedge only with an explicit "degrees"
            # separator ("56 Degrees"); a lone "60" stays unknown rather
            # than guessing between a 60-iron nobody owns and a 60° wedge
            if m["sep"] and _BARE_DEG.match(name):
                return num, WEDGE
            return None, UNKNOWN
        family = _family_of_tail(tail)
        if family is None:
            return None, UNKNOWN
        if family is WOOD and num == 1:
            return None, DRIVER  # "1W" is the driver
        if family in (HYBRID, WOOD, DRIVER):
            return None, family  # numbered by club number, not loft
        return num, family

    m = _LETTERS.match(name)
    if m:  # compact spellings: 4H, 3W, 7W, 4I, U3 ("1W" never reaches here:
        pre, num, post = m["pre"], m["num"], m["post"]  # it starts with a digit
        if pre == "u":
            return None, HYBRID  # U3-style utility wood
        if pre == "d" and num == "1":
            return None, DRIVER
        family = _COMPACT_FAMILY.get(pre) or _COMPACT_FAMILY.get(post)
        return (None, family) if family else (None, UNKNOWN)

    return None, UNKNOWN


def _family_of_tail(tail):
    if tail in ("iron", "irons", "i"):
        return IRON
    if tail in ("wedge", "wedges", "wg"):
        return WEDGE
    if tail in ("hybrid", "hybrids", "h", "hbr", "utility", "utility wood"):
        return HYBRID
    # "w" means wood: TrackMan labels woods "3W"/"5W" while wedges carry
    # explicit names ("Pitching Wedge", "50 Wedge") — see parser.py
    if tail in ("wood", "woods", "w", "fw", "fairway", "fairway wood"):
        return WOOD
    if tail in ("driver", "drivers", "1w"):
        return DRIVER
    return None
