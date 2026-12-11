"""Bar association judicial ratings for Cook County: download, parse, and match to judges.

Sources are evaluations the Illinois State Bar Association (ISBA) and Chicago Bar Association (CBA)
published for voters before Cook County judicial elections; see SOURCES. Two are archived copies
(Internet Archive) because the organizations replaced the pages after the election:
  - ISBA 2024 general: its Cook County ratings page as of 2024-11-02 (the same page now shows 2026).
  - CBA 2022 general: its 2022-10-12 press release. The CBA recommended retaining 62 of 64 judges and
    named the two it did not. Every other Circuit Court judge on that retention ballot (from ISBA's
    2022 list, which has 55 of them) is recorded as recommended, with a note saying how we know.

Writes output/ratings.csv and output/ratings.json: one row per (judge, organization, election, kind)
that matched a judge in output/judges.json. Only ratings are stored, with a link to the source;
the organizations' written narratives are not copied.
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

CBA_PDFS = "https://www.chicagobar.org/common/Uploaded%20files/JEC%20PDFs/"
SOURCES = [
    {"file": "isba_2022_general.pdf", "org": "ISBA", "election": "2022 General", "parser": "isba_pdf",
     "url": "https://www.isba.org/sites/default/files/judicialevaluations/2022general/ISBA%202022%20General%20Election%20Cook%20Ratings.pdf",
     # Link readers to ISBA's explanations, which state "recommended / not recommended for retention" for
     # each judge; the ratings sheet only shows the ballot question with a Yes/No column, which reads like a result.
     "link": "https://www.isba.org/sites/default/files/judicialevaluations/2022general/ISBA%202022%20General%20Election%20Cook%20Narratives.pdf"},
    {"file": "cba_2022_general_release.html", "org": "CBA", "election": "2022 General", "parser": "cba_2022_release",
     "url": "http://web.archive.org/web/20230607161637id_/https://www.chicagobar.org/chicagobar/CBA_TaggedContent/News_IItems/2022/JEC_Nov8.aspx",
     "link": "https://web.archive.org/web/20230607161637/https://www.chicagobar.org/chicagobar/CBA_TaggedContent/News_IItems/2022/JEC_Nov8.aspx"},
    {"file": "isba_2024_general.html", "org": "ISBA", "election": "2024 General", "parser": "isba_page",
     "url": "http://web.archive.org/web/20241102041636id_/https://www.isba.org/judicial-elections/counties/cook",
     "link": "https://web.archive.org/web/20241102041636/https://www.isba.org/judicial-elections/counties/cook"},
    {"file": "cba_2024_general.pdf", "org": "CBA", "election": "2024 General", "parser": "cba_guide",
     "url": CBA_PDFS + "2024%20General%20Election%20Smart%20Guide%20FINAL.pdf"},
    {"file": "cba_2026_primary.pdf", "org": "CBA", "election": "2026 Primary", "parser": "cba_guide",
     "url": CBA_PDFS + "2026MarchSmartGuide%20FINAL.pdf"},
    {"file": "isba_2026_general.html", "org": "ISBA", "election": "2026 General", "parser": "isba_page",
     "url": "https://www.isba.org/judicial-elections/counties/cook"},
    {"file": "cba_2026_general.pdf", "org": "CBA", "election": "2026 General", "parser": "cba_guide",
     "url": CBA_PDFS + "2026GeneralElectionSmartGuide.pdf"},
]
ORG_NAMES = {"ISBA": "Illinois State Bar Association", "CBA": "Chicago Bar Association"}

POSITIVE = {"yes", "qualified", "highly qualified", "recommended"}
NEGATIVE = {"no", "not qualified", "not recommended"}
RATING_WORDS = r"(HIGHLY QUALIFIED|NOT RECOMME[N]?DED|NOT QUALIFIED|QUALIFIED)"


def fetch():
    RAW.mkdir(parents=True, exist_ok=True)
    for s in SOURCES:
        dest = RAW / s["file"]
        print(f"downloading {s['file']} <- {s['url']}")
        req = urllib.request.Request(s["url"], headers={"User-Agent": "judge-ratings-research-script/0.1"})
        with urllib.request.urlopen(req, timeout=120) as r:
            dest.write_bytes(r.read())
        if s["file"].endswith(".pdf") and dest.read_bytes()[:5] != b"%PDF-":
            raise SystemExit(f"{s['file']}: server did not return a PDF")


def pdf_text(path):
    return "\n".join(p.extract_text() or "" for p in PdfReader(str(path)).pages)


def html_lines(raw):
    s = re.sub(r"<script.*?</script>|<style.*?</style>", "", raw, flags=re.S)
    return [l.strip() for l in html.unescape(re.sub(r"<[^>]+>", "\n", s)).splitlines() if l.strip()]


def norm_rating(r):
    r = re.sub(r"\s+", " ", r).strip().title()
    return "Not Recommended" if r.startswith("Not Recomme") else r


# ---------- parsers: each returns [(name, rating, kind, note)]; kind is "retention" or "candidate"

def parse_isba_pdf(text):
    out = []
    cand = re.compile(r"^(.+?)\s+(Highly Qualified|Not Qualified|Not Recommended|Qualified)\s*$")
    retain = re.compile(r"(.+?)\s+(Yes|No Rating|No)(?=\s|$)")
    in_retention = False
    parse_isba_pdf.circuit = []  # circuit-court retention names, used as the 2022 ballot for the CBA release
    circuit = False
    for line in text.splitlines():
        line = line.strip()
        if "retained in office" in line:
            in_retention = True
            circuit = "as judge" in line
            continue
        if not line or "Ratings Key" in line or line.startswith("Candidates Who Do Not"):
            continue
        if in_retention:
            for m in retain.finditer(line):
                out.append((m.group(1).strip(), m.group(2), "retention", ""))
                if circuit:
                    parse_isba_pdf.circuit.append(m.group(1).strip())
        else:
            m = cand.match(line)
            if m and not m.group(1).startswith(("Circuit Court", "Illinois", "Vacancy")):
                out.append((m.group(1).strip(), m.group(2), "candidate", ""))
    return out


def parse_isba_page(raw):
    lines = html_lines(raw)
    out, kind = [], "candidate"
    for i in range(1, len(lines)):
        if lines[i] == "Retention":
            kind = "retention"
        if lines[i].startswith("–") and len(lines[i]) < 40:
            j = i - 1
            while j > 0 and re.fullmatch(r"\([A-Z]\)", lines[j]):  # party label on its own line
                j -= 1
            out.append((lines[j], lines[i][1:].strip(), kind, ""))
    return out


def _unbreak(lines):
    """Rejoin words the PDF split after one letter: 'M' + 'egan Goldish' -> 'Megan Goldish'."""
    out = []
    for l in lines:
        if out and len(out[-1]) == 1 and out[-1].isalpha() and l[:1].islower():
            out[-1] += l
        else:
            out.append(l)
    return out


def parse_cba_guide(text):
    out = []
    lines = _unbreak([l.strip() for l in text.splitlines()])
    # Retention: names under QUALIFIED until the NOT RECOMMENDED heading, then named paragraphs.
    starts = [i for i, l in enumerate(lines) if l.startswith("CHICAGO BAR ASSOCIATION JUDICIAL EVALUATION COMMITTEE FINDINGS FOR")]
    if starts and "RETENTION" in " ".join(lines[starts[0]:starts[0] + 3]):
        mode = None
        for i in range(starts[0] + 1, len(lines)):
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
                out.append((l, "Qualified", "retention", ""))
            elif mode == "Not Recommended" and i + 1 < len(lines) and lines[i + 1].startswith("Judge ") \
                    and "Recommended" in lines[i + 1] and len(l.split()) <= 5:
                out.append((l, "Not Recommended", "retention", ""))
    # Candidates: "NAME (party)   RATING" (2024), "NAME  |  RATING" (2026 general) or "NAME RATING" (2026 primary).
    cand = re.compile(r"^([A-Z][A-Z .,“”\"'’-]+?)(?:\s*\([A-Z]\))?\s*(?:\||\s+)\s*" + RATING_WORDS + r"\s*$")
    for l in lines:
        m = cand.match(l)
        if m:
            out.append((m.group(1).strip().title(), norm_rating(m.group(2)), "candidate", ""))
    return out


def parse_cba_2022_release(raw, ballot):
    """The release names only the two judges it didn't recommend; the rest of the 2022 retention ballot was recommended."""
    text = " ".join(html_lines(raw))
    m = re.search(r"recommends retaining (\d+) of (\d+) Cook County judges", text)
    if not m:
        raise SystemExit("CBA 2022 release: recommendation sentence not found")
    recommended, total = int(m.group(1)), int(m.group(2))
    declined = ["Daniel James Pierce", "Ann Finley Collins"]
    if not all(d in text for d in declined):
        raise SystemExit("CBA 2022 release: expected names of non-recommended judges not found")
    # ISBA's circuit list is a subset of the CBA's 64-judge ballot (which also counts upper-court justices);
    # everyone on it except the two named judges was recommended.
    if len(ballot) > total or total - recommended != len(declined) or not all(d in ballot for d in declined):
        raise SystemExit(f"CBA 2022 release: inconsistent with ballot of {len(ballot)} circuit judges")
    out = []
    for name in ballot:
        if name in declined:
            out.append((name, "Not Recommended", "retention", "Declined to take part in the evaluation"))
        else:
            out.append((name, "Qualified", "retention",
                        f"The CBA's release recommended {recommended} of {total} judges on the ballot and named the two it did not"))
    return out


# ---------- matching

NICK = {"mike": "michael", "alex": "aleksandra", "evie": "eulalia", "bob": "robert", "jim": "james",
        "jamie": "james", "tom": "thomas", "tony": "anthony", "nick": "nicholas", "dan": "daniel",
        "pat": "patricia", "lou": "luciano", "beth": "elizabeth", "charlie": "charles", "terry": "terrence",
        "liz": "elizabeth", "chris": "christopher"}
SUFFIX = {"jr", "sr", "ii", "iii", "iv"}

# Hand-verified matches where a source's name conflicts with the automatic rules. Each needs evidence.
MANUAL_MATCHES = {
    # ISBA's 2024 page says "Carol A. Howard"; the CBA's 2024 guide lists "Carol M. Howard" on the same
    # retention ballot, and ISBA's narrative (felony courtroom at the Leighton Criminal Courthouse,
    # elected 2006) describes Carol M Howard. Treated as an ISBA typo.
    ("ISBA", "2024 General", "Carol A. Howard"): "carol-m-howard",
}


def tokens(name):
    # drop quoted nicknames, even with a missing closing quote: Aleksandra “Alex” Gillespie, Eulalia “Evie De La Rosa
    n = re.sub(r"[“”\"][A-Za-z]+[“”\"]?", " ", name)
    n = re.sub(r"\s*-\s*", "-", n)  # "Ayala - Gonzalez" -> "Ayala-Gonzalez"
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


def parse_all():
    parsed, isba_2022_ballot = [], []
    for s in SOURCES:
        f = RAW / s["file"]
        p = s["parser"]
        if p == "isba_pdf":
            entries = parse_isba_pdf(pdf_text(f))
            if s["election"] == "2022 General":
                isba_2022_ballot = list(parse_isba_pdf.circuit)
        elif p == "isba_page":
            entries = parse_isba_page(f.read_text(encoding="utf-8", errors="ignore"))
        elif p == "cba_guide":
            entries = parse_cba_guide(pdf_text(f))
        elif p == "cba_2022_release":
            entries = parse_cba_2022_release(f.read_text(encoding="utf-8", errors="ignore"), isba_2022_ballot)
        else:
            raise SystemExit(f"unknown parser {p}")
        kinds = {k: sum(1 for e in entries if e[2] == k) for k in ("retention", "candidate")}
        print(f"{s['org']} {s['election']}: {kinds['retention']} retention, {kinds['candidate']} candidate ratings")
        parsed += [(s, *e) for e in entries]
    return parsed


def main():
    if "--fetch" in sys.argv or not all((RAW / s["file"]).exists() for s in SOURCES):
        fetch()
    judges = json.loads((OUT / "judges.json").read_text())
    rows, ambiguous, seen = [], [], set()
    for s, name, rating, kind, note in parse_all():
        manual = MANUAL_MATCHES.get((s["org"], s["election"], name))
        hits = [j for j in judges if j["slug"] == manual] if manual else [j for j in judges if compatible(name, j["judge"])]
        if len(hits) > 1:
            ambiguous.append((name, [h["judge"] for h in hits]))
            continue
        if not hits:
            continue
        key = (hits[0]["slug"], s["org"], s["election"], kind)
        if key in seen:
            continue
        seen.add(key)
        rows.append({"slug": hits[0]["slug"], "judge": hits[0]["judge"], "name_as_rated": name,
                     "organization": s["org"], "organization_name": ORG_NAMES[s["org"]],
                     "election": s["election"], "kind": kind, "rating": rating,
                     "verdict": verdict(rating), "note": note, "source_url": s.get("link", s["url"])})
    rows.sort(key=lambda r: (r["judge"], r["election"], r["organization"]))
    with open(OUT / "ratings.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    (OUT / "ratings.json").write_text(json.dumps(rows, indent=1))
    pub = {j["slug"] for j in judges if j["published"]}
    print(f"{len(rows)} ratings matched to {len({r['slug'] for r in rows})} judges "
          f"({len({r['slug'] for r in rows if r['slug'] in pub})} with published profiles)")
    for name, hits in ambiguous:
        print(f"  skipped ambiguous: {name} -> {hits}")


if __name__ == "__main__":
    main()
