"""Normalize raw judge-name strings from the CCSAO data to one canonical display name."""
import re

# Raw variants that refer to the same judge (after basic cleanup) -> canonical name.
ALIASES = {
    "Doug Simpson": "Douglas J Simpson",
    "Ricky Jones": "Rickey Jones",
    "William Raines": "William B Raines",
    "Shelley Sutker": "Shelley Sutker-Dermer",
    "C Mc Sweeney-Moore": "Colleen McSweeney Moore",
    "Colleen Mcsweeney Moore": "Colleen McSweeney Moore",
    "Cheyrl D Ingram": "Cheryl D Ingram",
    "Joy Viriginia Cunningham": "Joy Virginia Cunningham",
    "Annie Odonnell": "Annie O'Donnell",
}
# Fragments that can't be attributed to a single judge.
UNUSABLE = {"Flood", "J Hynes", "None", ""}


def _smart_title(s: str) -> str:
    def fix(w):
        if not w.isupper() or len(w) <= 1:
            return w
        t = w.capitalize()
        return re.sub(r"(?<=[-'])(\w)", lambda m: m.group(1).upper(), t)
    return " ".join(fix(w) for w in s.split())


def normalize(raw):
    if raw is None:
        return None
    s = re.sub(r"\s+", " ", raw).strip().replace(".", "")
    if "," in s:  # "Araujo, Mauricio" -> "Mauricio Araujo"
        last, first = [p.strip() for p in s.split(",", 1)]
        s = f"{first} {last}"
    s = _smart_title(s)
    s = ALIASES.get(s, s)
    return None if s in UNUSABLE else s


def slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower().replace("'", "")).strip("-")
