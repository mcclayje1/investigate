import fs from "node:fs";
import path from "node:path";

// The analysis pipeline (../pipeline/build.py) writes here.
const OUTPUT = path.resolve(process.cwd(), "..", "output");

export interface Judge {
  judge: string;
  slug: string;
  cases: number;
  first_year: number;
  last_year: number;
  main_courthouse: string | null;
  prison_rate: number;
  expected_prison_rate: number | null;
  prison_diff_pp: number | null;
  prison_diff_ci95_pp: number | null;
  cmp_cases: number;
  median_prison_months: number | null;
  length_ratio: number | null;
  length_cases: number;
  trial_share: number;
  specialty_court_share: number;
  n_black: number | null;
  n_white: number | null;
  n_hispanic: number | null;
  black_white_gap_pp: number | null;
  black_white_gap_vs_typical_pp: number | null;
  bench_decisions: number | null;
  bench_acquittal_rate: number | null;
  expected_bench_acquittal_rate: number | null;
  published: boolean;
}

export interface YearRow { year: number; cases: number; prison_rate: number; expected: number | null }
export interface OffenseRow { offense: string; cases: number; prison_rate: number; expected: number | null; median_prison_months: number | null }
export interface MixRow { sgroup: string; share: number; expected: number | null }
export interface ClassRow { cls: string; n: number; prison_rate: number; p25: number | null; med: number | null; p75: number | null; prison_n: number; peer_med: number | null; statutory_years: [number, number] }
export interface JudgeDetail extends Judge { by_year: YearRow[]; by_offense: OffenseRow[]; sentence_mix: MixRow[]; by_class: ClassRow[] }

export interface CaseFile { columns: string[]; rows: (string | null)[][] }
export function judgeCases(slug: string): CaseFile {
  const f = path.join(OUTPUT, "cases", `${slug}.json`);
  if (!fs.existsSync(f)) return { columns: [], rows: [] };
  return JSON.parse(fs.readFileSync(f, "utf8"));
}

let cache: Judge[] | null = null;

export function allJudges(): Judge[] {
  cache ??= JSON.parse(fs.readFileSync(path.join(OUTPUT, "judges.json"), "utf8"));
  return cache!;
}

export function publishedJudges(): Judge[] {
  return allJudges().filter((j) => j.published);
}

export function judgeDetail(slug: string): JudgeDetail {
  return JSON.parse(fs.readFileSync(path.join(OUTPUT, "judges", `${slug}.json`), "utf8"));
}

/** Data ends in 2024; a judge with sentences that year is treated as recently active. */
export const DATA_END_YEAR = 2024;

export interface Courthouse { key: string; slug: string; name: string; short: string; address: string; url: string }

const COURTHOUSES: Record<string, Omit<Courthouse, "key">> = {
  "26TH Street": { slug: "leighton-criminal-court", name: "George N. Leighton Criminal Courthouse", short: "26th Street (Chicago)", address: "2600 S. California Ave., Chicago", url: "https://www.cookcountycourtil.gov/location/george-n-leighton-criminal-courthouse" },
  "Skokie Courthouse": { slug: "skokie", name: "Skokie Courthouse (2nd District)", short: "Skokie", address: "5600 Old Orchard Rd., Skokie", url: "https://www.cookcountycourtil.gov/location/skokie-courthouse" },
  "Rolling Meadows Courthouse": { slug: "rolling-meadows", name: "Rolling Meadows Courthouse (3rd District)", short: "Rolling Meadows", address: "2121 Euclid Ave., Rolling Meadows", url: "https://www.cookcountycourtil.gov/location/rolling-meadows-courthouse" },
  "Maywood Courthouse": { slug: "maywood", name: "Maywood Courthouse (4th District)", short: "Maywood", address: "1500 Maybrook Dr., Maywood", url: "https://www.cookcountycourtil.gov/location/maywood-courthouse" },
  "Bridgeview Courthouse": { slug: "bridgeview", name: "Bridgeview Courthouse (5th District)", short: "Bridgeview", address: "10220 S. 76th Ave., Bridgeview", url: "https://www.cookcountycourtil.gov/location/bridgeview-courthouse" },
  "Markham Courthouse": { slug: "markham", name: "Markham Courthouse (6th District)", short: "Markham", address: "16501 S. Kedzie Pkwy., Markham", url: "https://www.cookcountycourtil.gov/location/markham-courthouse" },
};

export function courthouse(key: string | null): Courthouse | null {
  if (!key || !COURTHOUSES[key]) return null;
  return { key, ...COURTHOUSES[key] };
}

export function allCourthouses(): Courthouse[] {
  return Object.keys(COURTHOUSES).map((k) => courthouse(k)!);
}

/** Plain-language read of the peer comparison. Differences inside the margin of error are "in line". */
export function prisonVerdict(j: Judge): { label: string; tone: "more" | "less" | "same" | "na" } {
  if (j.prison_diff_pp == null || j.prison_diff_ci95_pp == null) return { label: "Not enough comparable cases", tone: "na" };
  if (Math.abs(j.prison_diff_pp) <= j.prison_diff_ci95_pp) return { label: "In line with peers", tone: "same" };
  return j.prison_diff_pp > 0
    ? { label: "Prison more often than peers", tone: "more" }
    : { label: "Prison less often than peers", tone: "less" };
}

export interface Rating {
  slug: string; judge: string; name_as_rated: string; organization: string; organization_name: string;
  election: string; kind: "retention" | "candidate"; rating: string; verdict: "positive" | "negative" | "none"; note: string; source_url: string;
}
let ratingsCache: Rating[] | null = null;
export function ratingsFor(slug: string): Rating[] {
  if (!ratingsCache) {
    const f = path.join(OUTPUT, "ratings.json");
    ratingsCache = fs.existsSync(f) ? JSON.parse(fs.readFileSync(f, "utf8")) : [];
  }
  // Newest election first.
  return ratingsCache!.filter((r) => r.slug === slug).sort((a, b) => b.election.localeCompare(a.election));
}

/** Ratings grouped by election, newest first; within an election, CBA then ISBA. */
export function ratingsByElection(slug: string): { election: string; ratings: Rating[] }[] {
  const groups = new Map<string, Rating[]>();
  for (const r of ratingsFor(slug)) {
    if (!groups.has(r.election)) groups.set(r.election, []);
    groups.get(r.election)!.push(r);
  }
  return [...groups.entries()].map(([election, ratings]) => ({
    election, ratings: ratings.sort((a, b) => a.organization.localeCompare(b.organization)),
  }));
}

/** Plain-language label for a bar association rating. */
export function ratingLabel(r: Rating): string {
  if (r.kind === "retention") {
    if (r.rating === "Yes") return "Recommended for retention";
    if (r.rating === "No") return "Not recommended for retention";
    if (r.rating === "No Rating") return "No rating";
    return `${r.rating} for retention`;
  }
  return `${r.rating} as a candidate`;
}

// ---------- corrections log (site/src/data/corrections.json)
import correctionsLog from "../data/corrections.json";

export interface Correction {
  date: string;        // YYYY-MM-DD the correction was published
  slug?: string;       // judge page affected, if any
  page?: string;       // or another page path, e.g. "/methodology/"
  summary: string;     // what was wrong and what changed, in plain language
}

export function allCorrections(): Correction[] {
  return [...(correctionsLog as Correction[])].sort((a, b) => b.date.localeCompare(a.date));
}

export function correctionsFor(slug: string): Correction[] {
  return allCorrections().filter((c) => c.slug === slug);
}

/** A judge's sentences as shown on the site: nulls as "", courthouse names shortened. */
export function judgeCasesForDisplay(slug: string): { columns: string[]; rows: string[][] } {
  const data = judgeCases(slug);
  const ci = data.columns.indexOf("courthouse");
  const rows = data.rows.map((r) => r.map((x) => x ?? ""));
  for (const r of rows) r[ci] = courthouse(r[ci])?.short ?? r[ci];
  return { columns: data.columns, rows };
}
