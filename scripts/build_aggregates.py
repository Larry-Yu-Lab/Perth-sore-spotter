"""Build suppressed aggregates for the dashboard. Reads data_clean/*.csv (cleaned data), writes docs/agg.json.
Only counts and rates over groups leave this script; no participant/visit rows. Cells with n_valid < K are blanked."""
import duckdb, json, math, pathlib, datetime as dt
ROOT = pathlib.Path(__file__).resolve().parent.parent
K = 5
con = duckdb.connect()
DATA = ROOT / "data_clean"   # cleaned copy of data/, see data_clean/CLEANING.md (rebuild: python scripts/clean_data.py)
for f in DATA.glob("*.csv"):
    if f.stem == "changes": continue   # cleaning log, not a dataset table
    con.execute(f"create table {f.stem} as select * from read_csv_auto('{f}', sample_size=-1)")

# One row per test with a FINAL result (dataset README: result_2 if present, else result_1; if PoCT never gave a
# valid result, fall back to the lab culture where one was also sent).
con.execute("""
create view t as
select t.test_id, v.visit_id, v.community_id, c.region_id, t.test_type,
       date_trunc('month', t.sample_collection_date) as month,
       date_trunc('quarter', t.sample_collection_date) as quarter,
       coalesce(t.result_2_if_repeat, t.result_1) as r_raw, t.lab_culture_result, t.result_turnaround_hours,
       case
         when coalesce(t.result_2_if_repeat, t.result_1) = 'Strep A detected' then 'pos'
         when coalesce(t.result_2_if_repeat, t.result_1) = 'Strep A not detected' then 'neg'
         when t.lab_culture_result = 'Strep A detected' then 'pos'
         when t.lab_culture_result = 'Strep A not detected' then 'neg'
         else 'none' end as res,
       tr.days_to_treatment, tr.treated_for_gas_skin_infection as treated
from gas_tests t join gas_visits v using (visit_id) join communities c using (community_id)
left join gas_treatment tr using (visit_id)
""")
def wilson(x, n, z=1.96):
    if not n: return [None, None]
    p = x / n; d = 1 + z*z/n; c = (p + z*z/(2*n))/d; h = z*math.sqrt(p*(1-p)/n + z*z/(4*n*n))/d
    return [round(c-h, 4), round(c+h, 4)]
def grp(keys):
    sel = ", ".join(keys)
    rows = con.execute(f"""select {sel}, count(*) as n_tests, count(*) filter (where res<>'none') as n_valid,
        count(*) filter (where res='pos') as n_pos, count(*) filter (where res='none') as n_unresolved,
        median(days_to_treatment) filter (where res='pos' and treated='Yes') as med_days,
        count(*) filter (where res='pos' and treated='Yes') as n_pos_treated,
        median(result_turnaround_hours) as med_tat_h
        from t group by {sel} order by {sel}""").fetchall()
    out = []
    for r in rows:
        *k, nt, nv, npos, nun, med, npt, tat = r
        k = [str(x)[:10] if isinstance(x, (dt.date, dt.datetime)) else x for x in k]
        small = nv < K
        out.append(k + [None if small else nt, None if small else nv, None if small else npos,
                        None if small else round(npos / nv, 4) if nv else None,
                        None if small else wilson(npos, nv), nun,
                        None if (small or npt < K) else med, None if small else round(tat, 2) if tat is not None else None])
    return out
cols = ["n_tests", "n_valid", "n_pos", "positivity", "ci", "n_unresolved", "med_days_to_treatment", "med_tat_hours"]
regions = {r[0]: r[1] for r in con.execute("select region_id, health_region from regions").fetchall()}
comms = con.execute("""select community_id, community_name, region_id, remoteness, in_gas_trial, poct_start_date, population from communities
                       order by community_name""").fetchall()
agg = {
  "meta": {"k": K, "cols": cols, "generated": dt.date.today().isoformat(),
           "note": "Synthetic data (Hack for Hearts dataset, Interfuze, CC BY-NC 4.0). Cells with fewer than %d valid tests are hidden." % K},
  "regions": regions,
  "communities": [{"id": c[0], "name": c[1], "region": c[2], "remoteness": c[3], "program": c[4], "poct_start": str(c[5]) if c[5] else None, "population": int(c[6])} for c in comms],
  "region_month_method": grp(["region_id", "month", "test_type"]),
  "community_quarter_method": grp(["community_id", "quarter", "test_type"]),
  "overall_method": grp(["test_type"]),
  "dq": {
    "invalid_first_run_by_method": con.execute("""select test_type, count(*) filter (where result_1 in ('Assay Invalid. Repeat Assay.','Error Assay Aborted.','Strep A Indeterminate. Repeat Assay.')),
        count(*) from gas_tests group by 1""").fetchall(),
    "unresolved": con.execute("select count(*) from t where res='none'").fetchone()[0],
    "pos_untreated": con.execute("select count(*) filter (where res='pos' and treated='No'), count(*) filter (where res='pos') from t").fetchone(),
    "protocol_deviation": con.execute("select count(*) filter (where collected_according_to_protocol='No'), count(*) from gas_tests").fetchone(),
    "visits_poct_flag_mismatch": con.execute("""select count(*) from gas_visits v join communities c using(community_id)
        where (v.poct_available='Yes') <> (c.poct_start_date is not null and v.visit_date>=c.poct_start_date)""").fetchone()[0],
    "duplicate_visit_rows": con.execute("select count(*) from (select 1 from gas_visits group by participant_id, visit_date having count(*)>1)").fetchone()[0],
    # what scripts/clean_data.py took out before these numbers were made (counts only)
    "cleaning": {"removed_visits": sum(1 for _ in open(DATA / "removed" / "gas_visits.csv")) - 1,
                 "removed_hl7_duplicates": sum(1 for l in open(DATA / "removed" / "gas_poct_hl7_messages.csv") if "R1 " in l),
                 "blanked_skin_sores": sum(1 for l in open(DATA / "changes.csv") if "skin_sores_present" in l)},
  },
}
(ROOT / "docs").mkdir(exist_ok=True)
(ROOT / "docs" / "agg.json").write_text(json.dumps(agg, separators=(",", ":"), default=str))
print("wrote docs/agg.json", (ROOT / "docs" / "agg.json").stat().st_size, "bytes")
print(agg["overall_method"]); print(agg["dq"])
html = (ROOT / "scripts" / "template.html").read_text().replace("__DATA__", (ROOT / "docs" / "agg.json").read_text()).replace("__SILVER__", (ROOT / "docs" / "silver.json").read_text()).replace("__MODEL__", (ROOT / "docs" / "model.json").read_text())
(ROOT / "docs" / "index.html").write_text(html); print("wrote docs/index.html")
