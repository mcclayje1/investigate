# investigate: Cook County judge analytics

Per-judge felony statistics for the Circuit Court of Cook County, built from the
Cook County State's Attorney's Office (CCSAO) case-level open data.

## Run it

```sh
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python pipeline/fetch.py   # ~600 MB into data/raw/ (gitignored)
.venv/bin/python pipeline/build.py   # writes output/ in a few seconds
.venv/bin/python pipeline/ratings.py # bar association ratings -> output/ratings.{csv,json} (add --fetch to re-download)
```

## Website (local)

An Astro static site in `site/` reads `output/` at build time: one page per published judge,
courthouse pages, a searchable judge table and a methodology page.

```sh
cd site && npm install
npm run dev        # http://localhost:4321
npm run build      # static HTML in site/dist/
```

Re-run `pipeline/build.py` and rebuild the site to refresh the numbers.

## Domain, sitemap and robots.txt

The site's address is set by `SITE_URL` (see `site/astro.config.mjs`). It defaults to the placeholder
`https://example.com`, used in the sitemap (`/sitemap-index.xml`), canonical links and `/robots.txt`.
Build with the real domain before publishing: `SITE_URL=https://yourdomain.com npm run build`.

## Corrections

- Requests arrive by email at `CORRECTIONS_EMAIL` in `site/src/lib/site.ts`. **It's a placeholder
  (`corrections@example.com`); set a real inbox before publishing.** The corrections page shows a
  setup warning until you do.
- To publish a correction, fix the data or code, then add an entry to `site/src/data/corrections.json`:

  ```json
  [{ "date": "2027-01-15", "slug": "mary-margaret-brosnahan", "summary": "What was wrong and what changed." }]
  ```

  Use `"page": "/methodology/"` instead of `slug` for a non-judge page. Entries appear in the log at
  `/corrections/` and as a dated note at the top of the judge's page.

## Sources

| Dataset | Portal id | Judge field | Coverage used |
|---|---|---|---|
| Sentencing | `tg8v-tm6u` | `SENTENCE_JUDGE` | 2011–2024 |
| Dispositions | `apwk-dzx8` | `JUDGE` | 2011–2024 |

The CCSAO stopped updating these datasets on 2024-12-30. Rows dated after 2024 are data-entry errors.

## Bar association ratings

`pipeline/ratings.py` parses Cook County judicial evaluations from the Illinois State Bar Association
(ISBA) and Chicago Bar Association (CBA) and matches them to judges by name:

| Election | ISBA | CBA |
|---|---|---|
| 2022 general | ratings PDF | press release (62 of 64 recommended; the 2 exceptions named), via Internet Archive |
| 2024 general | Cook County page as of 2024-11-02, via Internet Archive | "Judge Smart" guide PDF |
| 2026 primary | | guide PDF (candidates) |
| 2026 general | Cook County page | guide PDF |

Only the rating and a source link are kept. Matching requires the same first name (or a known
nickname) and last name, with middle initials agreeing when both records have one; ambiguous names
are skipped. `MANUAL_MATCHES` holds hand-verified exceptions, each with its evidence. The script
checks that the CBA's 2022 counts agree with ISBA's ballot list before deriving those ratings.
voteforjudges.org (the Alliance of Bar Associations) refuses automated downloads, so it isn't included.

## Outputs

- `output/judges.csv` / `output/judges.json`: one row per judge (all 305; `published` = at least 200 sentenced cases).
- `output/judges/<slug>.json`: detail for the 119 published judges: summary, breakdowns by year, offense, sentence type and felony class.
- `output/cases/<slug>.json`: each published judge's individual sentences (no defendant demographics or case ids). Generated, not committed.
- `output/ratings.csv` / `output/ratings.json`: bar association ratings matched to judges.

## Methodology

**Unit.** One row per defendant per case: the primary charge, the current sentence and the original
sentencing (not probation-violation resentencing). Felony classes X, 1, 2, 3 and 4 only.

**Judge names** are normalized in `pipeline/judge_names.py`: whitespace and case are cleaned up,
"Last, First" is flipped, and known variants are merged through an alias table.

**Peer comparison.** Each case is compared with cases that *other* judges sentenced in the same
offense category, felony class, year and courthouse district. A judge's *expected* rate is the
average of those peer rates over the judge's own cases. So a judge isn't scored as harsh for
drawing a heavier docket, or for sitting at 26th Street rather than a suburban courthouse.

| Field | Meaning |
|---|---|
| `prison_rate` | Share of sentences to Illinois Dept. of Corrections |
| `expected_prison_rate` | Peer rate for the same mix of charges |
| `prison_diff_pp` | Actual minus expected, in percentage points (+ = harsher than peers) |
| `prison_diff_ci95_pp` | 95% margin of error for `prison_diff_pp` |
| `length_ratio` | Prison term relative to peers for the same cell (geometric mean; 1.10 = 10% longer) |
| `trial_share` | Share of sentences that followed a trial rather than a plea |
| `specialty_court_share` | Share of drug, mental-health, veterans or 2nd Chance probation sentences |
| `bench_acquittal_rate` | In bench trials (the judge decides guilt), share of not-guilty findings (shown for 30+ decisions) |
| `black_white_gap_pp` | (Black actual − expected) − (white actual − expected) prison rate (shown for 50+ cases per group) |
| `black_white_gap_vs_typical_pp` | The gap above, minus the median judge's gap |

## Known limitations (state these on the site)

- **Most outcomes are negotiated.** About 90% of sentences follow guilty pleas, and prosecutors
  shape those deals. A judge's numbers partly reflect the deals made in that courtroom.
- **No criminal history.** Prior record drives Illinois sentencing: it decides probation
  eligibility and extended terms, and the data doesn't include it. This is the main reason
  nearly every judge shows a Black-white gap (median about 13 points). Race-gap metrics should
  only be shown relative to the typical judge, with this caveat beside them.
- **Assignments vary.** Specialty calls, such as drug or mental-health court, and judges'
  rotations between courtrooms affect which cases a judge sees.
- **Data ends in 2024**, and current judge assignments must come from the court's directory.
