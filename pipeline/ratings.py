"""Bar association judicial ratings for Cook County: download, parse, and match to judges.

Sources (each is an evaluation published for voters before a Cook County judicial election):
  ISBA 2022 general  - Illinois State Bar Association, ratings PDF
  CBA 2024 general   - Chicago Bar Association "Judge Smart" guide PDF
  ISBA 2026 general  - Illinois State Bar Association, Cook County ratings web page

Writes output/ratings.csv and output/ratings.json: one row per (judge, organization, election) that matched a judge in output/judges.json.
Only the rating itself is stored, with a link to the source; the organizations' written narratives are not copied.
"""
import csv
import html
import json
import pathlib
import re
import sys
import urllib.request

from pypdf import PdfReader

ROOT = pathlib.Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw" / "ratings"
OUT = ROOT / "output"

SOURCES = [
    {"file": "isba_2022_general.pdf", "org": "ISBA", "election": "2022 General",
     "url": "https://www.isba.org/sites/default/files/judicialevaluations/2022general/ISBA%202022%20General%20Election%20Cook%20Ratings.pdf"},
    {"file": "cba_2024_general.pdf", "org": "CBA", "election": "2024 General",
     "url": "https://www.chicagobar.org/common/Uploaded%20files/JEC%20PDFs/2024%20General%20Election%20Smart%20Guide%20FINAL.pdf"},
    {"file": "isba_2026_general.html", "org": "ISBA", "election": "2026 General",
     "url": "https://www.isba.org/judicial-elections/counties/cook"},
]
ORG_NAMES = {"ISBA": "Illinois State Bar Association", "CBA": "Chicago Bar Association"}

POSITIVE = {"yes", "qualified", "highly qualified", "recommended"}
NEGATIVE = {"no", "not qualified", "not recommended"}


def fetch():
    RAW.mkdir(parents=True, exist_ok=True)
    for s in SOURCES:
        dest = RAW / s["file"]
        print(f"downloading {s['file']} <- {s['url']}")
        req = urllib.request.Request(s["url"], headers={"User-Agent": "judge-ratings-research-script/0.1"})
        with urllib.request.urlopen(req, timeout=60) as r:
            dest.write_bytes(r.read())
        head = dest.read_bytes()[:5]
        if s["file"].endswith(".pdf") and head != b"%PDF-":
            raise SystemExit(f"{s['file']}: server did not return a PDF")


def pdf_text(path):
    return "\n".join(p.extract_text() or "" for p in PdfReader(str(path)).pages)


# ---------- parsers: each returns [(name, rating, kind)] with kind "retention" or "candidate"

def parse_isba_2022(text):
    out = []
    cand = re.compile(r"^(.+?)\s+(Highly Qualified|Not Qualified|Not Recommended|Qualified)\s*$")
    retain = re.compile(r"(.+?)\s+(Yes|No Rating|No)(?=\s|$)")
    in_retention = False
    for line in text.splitlines():
        line = line.strip()
        if "retained in office" in line:
            in_retention = True
            continue
        if not line or "Ratings Key" in line or line.startswith("Candidates Who Do Not"):
            continue
        if in_retention:
            for m in retain.finditer(line):
                out.append((m.group(1).strip(), m.group(2), "retention"))
        else:
            m = cand.match(line)
            if m and not m.group(1).startswith(("Circuit Court", "Illinois", "Vacancy")):
                out.append((m.group(1).strip(), m.group(2), "candidate"))
    return out


def parse_cba_2024(text):
    out = []
    lines = [l.strip() for l in text.splitlines()]
    # Retention: names listed under QUALIFIED until the NOT RECOMMENDED heading, then named paragraphs.
    start = next(i for i, l in enumerate(lines) if l.startswith("CHICAGO BAR ASSOCIATION JUDICIAL EVALUATION COMMITTEE FINDINGS FOR"))
    mode = None
    for i in range(start, len(lines)):
        l = lines[i]
        if l.startswith("THE CHICAGO BAR ASSOCIATION FINDINGS"):
            break
        if l == "QUALIFIED":
            mode = "Qualified"
            continue
        if l.startswith("NOT RECOMM"):
            mode = "Not Recommended"
            continue
        if not l or l.isdigit() or l.isupper():
            continue
        if mode == "Qualified":
            out.append((l, "Qualified", "retention"))
        elif mode == "Not Recommended" and i + 1 < len(lines) and lines[i + 1].startswith("Judge ") \
                and "Recommended" in lines[i + 1] and len(l.split()) <= 5:
            out.append((l, "Not Recommended", "retention"))
    # Candidates: "NAME (party)   RATING" lines.
    cand = re.compile(r"^([A-Z][A-Z .,“”\"'’-]+?)(?:\s*\([A-Z]\))?\s{2,}(HIGHLY QUALIFIED|NOT RECOMMENDED|QUALIFIED)\s*$")
    for l in lines:
        m = cand.match(l)
        if m:
            out.append((m.group(1).strip().title(), m.group(2).title(), "candidate"))
    return out


def parse_isba_2026(raw_html):
    s = re.sub(r"<script.*?</script>|<style.*?</style>", "", raw_html, flags=re.S)
    lines = [l.strip() for l in html.unescape(re.sub(r"<[^>]+>", "\n", s)).splitlines() if l.strip()]
    out, kind = [], "candidate"
    for i in range(1, len(lines)):
        if lines[i] == "Retention":
            kind = "retention"
        if lines[i].startswith("–") and len(lines[i]) < 40:
            out.append((lines[i - 1], lines[i][1:].strip(), kind))
    return out


# ---------- matching

NICK = {"mike": "michael", "alex": "aleksandra", "evie": "eulalia", "bob": "robert", "jim": "james",
        "jamie": "james", "tom": "thomas", "nick": "nicholas", "dan": "daniel", "pat": "patricia",
        "lou": "luciano", "beth": "elizabeth", "charlie": "charles", "terry": "terrence"}
SUFFIX = {"jr", "sr", "ii", "iii", "iv"}


def tokens(name):
    # drop quoted nicknames, even with a missing closing quote: Aleksandra “Alex” Gillespie, Eulalia “Evie De La Rosa
    n = re.sub(r"[“”\"][A-Za-z]+[“”\"]?", " ", name)
    n = re.sub(r"[^A-Za-z' -]", " ", n.replace("’", "'")).lower()
    return [t for t in n.split() if t not in SUFFIX]


def first_names(t):
    return {t, NICK.get(t, t)}


def compatible(rated, judge):
    a, b = tokens(rated), tokens(judge)
    if len(a) < 2 or len(b) < 2:
        return False
    if not (first_names(a[0]) & first_names(b[0])):
        return False
    # Last names may span several words (De La Rosa, Slattery Boyle); try 1-3.
    for k in (1, 2, 3):
        if len(a) <= k or len(b) <= k or a[-k:] != b[-k:]:
            continue
        ma, mb = a[1:-k], b[1:-k]
        if not (ma and mb and ma[0][0] != mb[0][0]):  # middle initials must agree when both are present
            return True
    return False


def verdict(rating):
    r = rating.lower()
    return "positive" if r in POSITIVE else "negative" if r in NEGATIVE else "none"


def main():
    if "--fetch" in sys.argv or not all((RAW / s["file"]).exists() for s in SOURCES):
        fetch()
    judges = json.loads((OUT / "judges.json").read_text())
    parsed = []
    for s in SOURCES:
        f = RAW / s["file"]
        if s["file"] == "isba_2022_general.pdf":
            entries = parse_isba_2022(pdf_text(f))
        elif s["file"] == "cba_2024_general.pdf":
            entries = parse_cba_2024(pdf_text(f))
        else:
            entries = parse_isba_2026(f.read_text(encoding="utf-8", errors="ignore"))
        print(f"{s['org']} {s['election']}: {len(entries)} ratings parsed")
        parsed += [(s, *e) for e in entries]

    rows, ambiguous = [], []
    for s, name, rating, kind in parsed:
        hits = [j for j in judges if compatible(name, j["judge"])]
        if len(hits) > 1:
            ambiguous.append((name, [h["judge"] for h in hits]))
            continue
        if hits:
            rows.append({"slug": hits[0]["slug"], "judge": hits[0]["judge"], "name_as_rated": name,
                         "organization": s["org"], "organization_name": ORG_NAMES[s["org"]],
                         "election": s["election"], "kind": kind, "rating": rating,
                         "verdict": verdict(rating), "source_url": s["url"]})
    with open(OUT / "ratings.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(sorted(rows, key=lambda r: (r["judge"], r["election"], r["organization"])))
    (OUT / "ratings.json").write_text(json.dumps(sorted(rows, key=lambda r: (r["slug"], r["election"])), indent=1))
    pub = {j["slug"] for j in judges if j["published"]}
    print(f"{len(rows)} ratings matched to {len({r['slug'] for r in rows})} judges "
          f"({len({r['slug'] for r in rows if r['slug'] in pub})} with published profiles)")
    for name, hits in ambiguous:
        print(f"  skipped ambiguous: {name} -> {hits}")


if __name__ == "__main__":
    main()
