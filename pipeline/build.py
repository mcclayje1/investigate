"""Build per-judge felony statistics for Cook County from CCSAO open data.

Unit of analysis
  Sentencing: one row per defendant-case (CASE_PARTICIPANT_ID): primary charge,
  current sentence, original sentencing phase, felony classes X/1/2/3/4,
  sentenced 2011-2024.
  Dispositions: one row per defendant-case primary charge, felony classes, disposed 2011-2024.

Peer comparison ("adjusted" metrics)
  Each case is compared with all *other* judges' cases in the same cell
  (offense category x felony class x year x courthouse district). A judge's expected rate is the average
  of those leave-one-judge-out cell rates over the judge's own caseload, so
  a judge with a heavier docket isn't scored as harsher for it.

Outputs (output/): judges.csv, judges.json, judges/<slug>.json
"""
import datetime
import json
import math
import re
import pathlib

import duckdb
import pandas as pd

from judge_names import normalize, slugify

ROOT = pathlib.Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
OUT = ROOT / "output"
MIN_CASES = 200          # minimum sentenced cases for a judge to get published metrics
MIN_GROUP = 50           # minimum cases per race group for a race comparison
MIN_BENCH = 30           # minimum bench decisions for a bench-trial acquittal rate
FELONY = "('X','1','2','3','4')"

HISPANIC = "('White [Hispanic or Latino]','HISPANIC','White/Black [Hispanic or Latino]')"


def connect():
    c = duckdb.connect()
    for name in ("sentencing", "dispositions"):
        c.execute(f"create view {name}_raw as select * from read_csv_auto('{RAW / (name + '.csv')}', all_varchar=true)")
    raw_names = c.sql("""
        select distinct SENTENCE_JUDGE as raw from sentencing_raw
        union select distinct JUDGE from dispositions_raw""").fetchdf()["raw"]
    names = pd.DataFrame({"raw": raw_names, "judge": [normalize(r) for r in raw_names]})
    c.register("judge_map", names)
    return c


def build_sentencing(c):
    c.execute(f"""
    create table sent as
    select s.CASE_PARTICIPANT_ID id, m.judge,
      strptime(s.SENTENCE_DATE, '%m/%d/%Y %I:%M:%S %p')::date dt,
      year(dt) yr,
      s.UPDATED_OFFENSE_CATEGORY cat, s.DISPOSITION_CHARGED_CLASS cls,
      s.SENTENCE_TYPE stype, s.SENTENCE_COURT_FACILITY facility,
      coalesce(s.SENTENCE_COURT_NAME, 'Unknown') court,
      (s.COMMITMENT_TYPE in ('Drug Court Probation','Mental Health Probation',
        'Veteran''s Court Probation','2nd Chance Probation'))::int specialty,
      s.CHARGE_DISPOSITION disp,
      s.DISPOSITION_CHARGED_OFFENSE_TITLE title,
      s.COMMITMENT_TYPE ctype, s.COMMITMENT_TERM term, s.COMMITMENT_UNIT unit,
      case when s.RACE='Black' then 'Black' when s.RACE='White' then 'White'
           when s.RACE in {HISPANIC} then 'Hispanic' else 'Other/Unknown' end race,
      (s.SENTENCE_TYPE='Prison')::int prison,
      case when s.SENTENCE_TYPE='Prison' and s.COMMITMENT_UNIT='Year(s)' then try_cast(s.COMMITMENT_TERM as double)*12
           when s.SENTENCE_TYPE='Prison' and s.COMMITMENT_UNIT='Months' then try_cast(s.COMMITMENT_TERM as double) end pmonths
    from sentencing_raw s join judge_map m on m.raw = s.SENTENCE_JUDGE
    where s.PRIMARY_CHARGE_FLAG='true' and s.CURRENT_SENTENCE_FLAG='true'
      and s.SENTENCE_PHASE='Original Sentencing'
      and s.DISPOSITION_CHARGED_CLASS in {FELONY}
      and m.judge is not null
    """)
    c.execute("delete from sent where yr not between 2011 and 2024 or cat is null")
    c.execute("update sent set pmonths = null where pmonths <= 0")

    # Leave-one-judge-out peer expectations per case.
    c.execute("""
    create table sent_adj as
    with cell as (select cat, cls, yr, court, count(*) n, sum(prison) p,
                         count(pmonths) ln, sum(ln(pmonths)) lsum from sent group by all),
         jcell as (select judge, cat, cls, yr, court, count(*) n, sum(prison) p,
                          count(pmonths) ln, sum(ln(pmonths)) lsum from sent group by all)
    select s.*,
      (cell.p - jcell.p) / nullif(cell.n - jcell.n, 0) exp_prison,
      (cell.lsum - jcell.lsum) / nullif(cell.ln - jcell.ln, 0) exp_logmonths
    from sent s
    join cell using (cat, cls, yr, court)
    join jcell using (judge, cat, cls, yr, court)
    """)


def judge_summary(c):
    base = c.sql(f"""
    select judge, count(*) cases, min(yr) first_year, max(yr) last_year,
      mode(facility) main_courthouse,
      avg(prison) prison_rate,
      avg(prison) filter (where exp_prison is not null) prison_rate_cmp,
      avg(exp_prison) expected_prison_rate,
      sqrt(sum(exp_prison*(1-exp_prison))) / count(exp_prison) prison_se,
      count(exp_prison) cmp_cases,
      median(pmonths) median_prison_months,
      exp(avg(ln(pmonths) - exp_logmonths)) length_ratio,
      count(pmonths) filter (where exp_logmonths is not null) length_cases,
      avg((disp not like 'Plea%')::int) trial_share,
      avg(specialty) specialty_court_share
    from sent_adj group by judge
    """).fetchdf()
    base["prison_diff_pp"] = (base.prison_rate_cmp - base.expected_prison_rate) * 100
    base["prison_diff_ci95_pp"] = 1.96 * base.prison_se * 100

    race = c.sql("""
    select judge, race, count(*) n, avg(prison - exp_prison) diff
    from sent_adj where exp_prison is not null and race in ('Black','White','Hispanic')
    group by all""").fetchdf()
    piv = race.pivot(index="judge", columns="race", values=["n", "diff"])
    piv.columns = [f"{a}_{b.lower()}" for a, b in piv.columns]
    piv = piv.reset_index()
    ok = (piv.n_black >= MIN_GROUP) & (piv.n_white >= MIN_GROUP)
    piv["black_white_gap_pp"] = ((piv.diff_black - piv.diff_white) * 100).where(ok)
    ok_h = (piv.n_hispanic >= MIN_GROUP) & (piv.n_white >= MIN_GROUP)
    piv["hispanic_white_gap_pp"] = ((piv.diff_hispanic - piv.diff_white) * 100).where(ok_h)
    base = base.merge(piv[["judge", "n_black", "n_white", "n_hispanic", "black_white_gap_pp", "hispanic_white_gap_pp"]],
                      on="judge", how="left")
    return base


def build_bench(c):
    """Bench trials: the judge alone decides guilt. Share of bench decisions that are acquittals."""
    c.execute(f"""
    create table bench as
    select m.judge, d.UPDATED_OFFENSE_CATEGORY cat, d.DISPOSITION_CHARGED_CLASS cls,
      (d.CHARGE_DISPOSITION = 'FNG')::int acquit
    from dispositions_raw d join judge_map m on m.raw = d.JUDGE
    where d.PRIMARY_CHARGE_FLAG='true' and d.DISPOSITION_CHARGED_CLASS in {FELONY}
      and m.judge is not null
      and year(strptime(d.DISPOSITION_DATE, '%m/%d/%Y %I:%M:%S %p')) between 2011 and 2024
      and (d.CHARGE_DISPOSITION = 'FNG' or d.CHARGE_DISPOSITION like 'Finding Guilty%')
    """)
    return c.sql("""
    with cell as (select cat, cls, count(*) n, sum(acquit) a from bench group by all),
         jcell as (select judge, cat, cls, count(*) n, sum(acquit) a from bench group by all),
         b as (select b.*, (cell.a - jcell.a) / nullif(cell.n - jcell.n, 0) exp_a
               from bench b join cell using (cat, cls) join jcell using (judge, cat, cls))
    select judge, count(*) bench_decisions, avg(acquit) bench_acquittal_rate,
           avg(exp_a) expected_bench_acquittal_rate
    from b group by judge""").fetchdf()


STYPE_GROUP = """case when stype='Prison' then 'Prison' when stype in ('Probation','2nd Chance Probation') then 'Probation'
    when stype='Jail' then 'County jail' when stype='Cook County Boot Camp' then 'Boot camp' else 'Other' end"""


def build_drilldown_tables(c):
    """Sentence-type mix vs peers (leave-one-judge-out, same cells as the prison comparison)
    and prison-term distribution by felony class vs all judges in the same courthouse district."""
    c.execute(f"create table sent_g as select *, {STYPE_GROUP} sgroup from sent")
    c.execute("""
    create table stype_mix as
    with cell as (select cat, cls, yr, court, count(*) n from sent_g group by all),
         jcell as (select judge, cat, cls, yr, court, count(*) n from sent_g group by all),
         cellt as (select cat, cls, yr, court, sgroup, count(*) n from sent_g group by all),
         jcellt as (select judge, cat, cls, yr, court, sgroup, count(*) n from sent_g group by all),
         groups as (select distinct sgroup from sent_g),
         cases as (select s.judge, s.cat, s.cls, s.yr, s.court, s.sgroup actual, g.sgroup
                   from sent_g s cross join groups g)
    select x.judge, x.sgroup, avg((x.actual = x.sgroup)::int) as share_actual,
      avg((coalesce(ct.n,0) - coalesce(jt.n,0)) / nullif(cell.n - jcell.n, 0)) expected
    from cases x
    join cell using (cat, cls, yr, court)
    join jcell using (judge, cat, cls, yr, court)
    left join cellt ct on ct.cat=x.cat and ct.cls=x.cls and ct.yr=x.yr and ct.court=x.court and ct.sgroup=x.sgroup
    left join jcellt jt on jt.judge=x.judge and jt.cat=x.cat and jt.cls=x.cls and jt.yr=x.yr and jt.court=x.court and jt.sgroup=x.sgroup
    group by all
    """)


# Illinois statutory prison ranges for a first sentence, in years (730 ILCS 5/5-4.5); extended terms are longer.
CLASS_RANGES = {"X": [6, 30], "1": [4, 15], "2": [3, 7], "3": [2, 5], "4": [1, 3]}


def class_terms(c, judge):
    rows = c.sql("""
    with mine as (select cls, court, count(*) n, avg(prison) prison_rate,
                    quantile_cont(pmonths, 0.25) p25, median(pmonths) med, quantile_cont(pmonths, 0.75) p75,
                    count(pmonths) prison_n
                  from sent where judge = $j group by cls, court),
         peers as (select cls, court, median(pmonths) peer_med, avg(prison) peer_prison
                   from sent where judge <> $j group by cls, court)
    select m.cls, sum(m.n) n, sum(m.prison_rate * m.n) / sum(m.n) prison_rate,
      -- report the judge's dominant courthouse district per class
      arg_max(m.p25, m.n) p25, arg_max(m.med, m.n) med, arg_max(m.p75, m.n) p75, sum(m.prison_n) prison_n,
      arg_max(p.peer_med, m.n) peer_med
    from mine m left join peers p using (cls, court)
    group by m.cls""", params={"j": judge}).fetchdf()
    order = ["X", "1", "2", "3", "4"]
    rows["o"] = rows.cls.map(order.index)
    rows = rows.sort_values("o").drop(columns="o")
    out = rows.to_dict("records")
    for r in out:
        r["statutory_years"] = CLASS_RANGES[r["cls"]]
    return out


def _term_text(term, unit):
    t = None
    try:
        t = float(term)
    except (TypeError, ValueError):
        pass
    if unit == "Natural Life":
        return "Natural life"
    if t is None or unit in (None, "None", "Term"):
        return ""
    n = int(t) if t == int(t) else t
    u = {"Year(s)": "year", "Months": "month", "Days": "day", "Weeks": "week", "Hours": "hour"}.get(unit)
    if not u:
        return ""
    return f"{n} {u}{'' if n == 1 else 's'}"


def _clean_title(t):
    if not t:
        return ""
    t = re.sub(r"\s+", " ", t.strip().strip("[]").replace("?S", "'S").replace("/ ", "/"))
    return t[:1] + t[1:].lower()


def case_rows(c, judge):
    """Individual sentences, without defendant demographics or case identifiers."""
    df = c.sql("""select dt, cat, title, cls, disp, stype, ctype, term, unit, facility
                  from sent where judge = $j order by dt desc""", params={"j": judge}).fetchdf()
    cols = ["date", "offense", "charge", "class", "how", "sentence", "term", "courthouse"]
    def how(d):
        d = d or ""
        if d.startswith("Plea"): return "Plea"
        if d.startswith("Verdict"): return "Jury trial"
        if d.startswith("Finding"): return "Bench trial"
        return "Other"
    def sentence(r):
        st = r.stype or ""
        if st in ("Probation",) and r.ctype and r.ctype not in ("Probation", "None"):
            return r.ctype
        return st
    rows = [[str(r.dt)[:10], r.cat, _clean_title(r.title), r.cls, how(r.disp), sentence(r), _term_text(r.term, r.unit), r.facility or ""]
            for r in df.itertuples()]
    return {"columns": cols, "rows": rows}


def per_judge_detail(c, judge):
    by_year = c.sql("""select yr as "year", count(*) cases, avg(prison) prison_rate, avg(exp_prison) expected
                       from sent_adj where judge=$j group by yr order by yr""", params={"j": judge}).fetchdf()
    by_cat = c.sql("""select cat as offense, count(*) cases, avg(prison) prison_rate, avg(exp_prison) expected,
                             median(pmonths) median_prison_months
                      from sent_adj where judge=$j group by cat order by cases desc limit 15""",
                   params={"j": judge}).fetchdf()
    mix = c.sql("select sgroup, share_actual as share, expected from stype_mix where judge=$j order by share_actual desc",
                params={"j": judge}).fetchdf()
    return {"by_year": by_year.to_dict("records"), "by_offense": by_cat.to_dict("records"),
            "sentence_mix": mix.to_dict("records"), "by_class": class_terms(c, judge)}


def clean(v):
    """Recursively convert numpy scalars to Python and NaN/inf to None (valid JSON)."""
    if isinstance(v, dict):
        return {k: clean(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [clean(x) for x in v]
    if hasattr(v, "item"):
        v = v.item()
    if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
        return None
    return v


def write_sources():
    """Citation details for each dataset the site's figures are computed from."""
    from fetch import DATASETS, RAW
    stamps_file = RAW / "fetched.json"
    stamps = json.loads(stamps_file.read_text()) if stamps_file.exists() else {}
    titles = {"sentencing.csv": "Sentencing", "dispositions.csv": "Dispositions"}
    out = {}
    for name, ident in DATASETS.items():
        downloaded = stamps.get(name) or datetime.date.fromtimestamp((RAW / name).stat().st_mtime).isoformat()
        out[name.removesuffix(".csv")] = {
            "title": f"{titles[name]} dataset",
            "publisher": "Cook County State's Attorney's Office",
            "portal": "Cook County Open Data",
            "id": ident,
            "url": f"https://datacatalog.cookcountyil.gov/d/{ident}",
            "downloaded": downloaded,
        }
    (OUT / "sources.json").write_text(json.dumps(out, indent=1))


def main():
    OUT.mkdir(exist_ok=True)
    write_sources()
    (OUT / "judges").mkdir(exist_ok=True)
    (OUT / "cases").mkdir(exist_ok=True)
    c = connect()
    build_sentencing(c)
    build_drilldown_tables(c)
    df = judge_summary(c).merge(build_bench(c), on="judge", how="left")
    df["slug"] = df.judge.map(slugify)
    df["published"] = df.cases >= MIN_CASES
    # Nearly every judge shows a Black-white gap (largely reflecting factors the data lacks,
    # e.g. criminal history), so also express each judge's gap relative to the typical judge.
    typical = df.loc[df.published, "black_white_gap_pp"].median()
    df["black_white_gap_vs_typical_pp"] = df.black_white_gap_pp - typical
    bench_ok = df.bench_decisions >= MIN_BENCH
    df.loc[~bench_ok, ["bench_acquittal_rate", "expected_bench_acquittal_rate"]] = float("nan")
    df = df.sort_values("cases", ascending=False)
    df.to_csv(OUT / "judges.csv", index=False, float_format="%.4f")

    records = [{k: clean(v) for k, v in r.items()} for r in df.to_dict("records")]
    (OUT / "judges.json").write_text(json.dumps(records, indent=1, default=str, allow_nan=False))
    for r in records:
        if r["published"]:
            detail = clean({**r, **per_judge_detail(c, r["judge"])})
            (OUT / "judges" / f"{r['slug']}.json").write_text(json.dumps(detail, indent=1, default=str, allow_nan=False))
            (OUT / "cases" / f"{r['slug']}.json").write_text(
                json.dumps(clean(case_rows(c, r["judge"])), separators=(",", ":"), default=str, allow_nan=False))
    print(f"{len(df)} judges, {int(df.published.sum())} published (>= {MIN_CASES} cases), "
          f"{int(df.cases.sum())} sentenced cases")


if __name__ == "__main__":
    main()
