"""Silver analyses -> docs/silver.json (aggregates only).
1. Staggered rollout comparison: does time to treatment change after a community starts point-of-care testing,
   compared with communities that had not started yet (or never did) at the same calendar time?
2. Communities with a long gap in recorded tests ("going quiet", a completeness flag, not a ranking).
3. Trust checks: PoCT vs lab culture agreement where both exist; invalid-run screen by device and tube lot."""
import duckdb, json, math, pathlib, datetime as dt
ROOT = pathlib.Path(__file__).resolve().parent.parent
K = 5
con = duckdb.connect()
DATA = ROOT / "data_clean"   # cleaned copy of data/, see data_clean/CLEANING.md (rebuild: python scripts/clean_data.py)
for f in DATA.glob("*.csv"):
    if f.stem == "changes": continue   # cleaning log, not a dataset table
    con.execute(f"create table {f.stem} as select * from read_csv_auto('{f}', sample_size=-1)")

# ---- 1. staggered comparison (positives only), plain Python, no regression ----
# For each visit we take its outcome minus the average outcome, in the SAME calendar quarter, at communities that
# had not started point-of-care testing yet (or never did), excluding the visit's own community. Then average by
# time since the community's start (bins of ~3 months). Bins before the start are a check: they should sit near 0.
# 95% intervals come from resampling whole communities (bootstrap), so repeated visits in one community are not
# counted as independent.
rows = con.execute("""
select v.community_id, v.visit_date, c.poct_start_date, tr.treated_for_gas_skin_infection, tr.days_to_treatment
from gas_tests t join gas_visits v using (visit_id) join communities c using (community_id)
left join gas_treatment tr using (visit_id)
where coalesce(t.result_2_if_repeat, t.result_1) = 'Strep A detected'
   or (t.result_2_if_repeat is null and t.result_1 not in ('Strep A detected','Strep A not detected') and t.lab_culture_result = 'Strep A detected')
""").fetchall()
import random
random.seed(7)
LO, HI = -4, 6
def qidx(d): return (d.year - 2023) * 4 + (d.month - 1) // 3
def ebin(d, st):
    if st is None: return None
    return max(LO, min(HI, (d - st).days // 91))
def make(outcome):
    recs = []
    for c, d, st, tr, days in rows:
        y = outcome(tr, days)
        if y is None: continue
        recs.append((c, qidx(d), ebin(d, st), 1 if (st is not None and d >= st) else 0, float(y)))
    return recs
def estimate(recs, comms):
    # control sums by quarter and community: visits not yet on PoCT
    cs = {}; 
    for c, q, e, post, y in recs:
        if not post: cs.setdefault((q, c), [0, 0.0]); cs[(q, c)][0] += 1; cs[(q, c)][1] += y
    qt = {}
    for (q, c), (n, sm) in cs.items(): qt.setdefault(q, [0, 0.0]); qt[q][0] += n; qt[q][1] += sm
    acc = {}; pool = [0, 0.0]; naive = {0: [0, 0.0], 1: [0, 0.0]}
    for c, q, e, post, y in recs:
        n, sm = qt.get(q, [0, 0.0]); n0, s0 = cs.get((q, c), [0, 0.0])
        if n - n0 < 5: continue
        diff = y - (sm - s0) / (n - n0)
        if e is not None: a = acc.setdefault(e, [0, 0.0]); a[0] += 1; a[1] += diff
        if post: pool[0] += 1; pool[1] += diff
        naive[post][0] += 1; naive[post][1] += y
    return ({e: v[1] / v[0] for e, v in acc.items() if v[0] >= K}, {e: v[0] for e, v in acc.items()},
            pool[1] / pool[0] if pool[0] else None, naive)
def run(outcome, B=300):
    recs = make(outcome); by = {}
    for r in recs: by.setdefault(r[0], []).append(r)
    cl = list(by); pt, ns, pool, naive = estimate(recs, cl)
    boots = []; poolb = []
    for _ in range(B):
        samp = []
        for i, c in enumerate(random.choices(cl, k=len(cl))): samp += [(f"{c}#{i}",) + r[1:] for r in by[c]]
        e, _, pl, _ = estimate(samp, None); boots.append(e); poolb.append(pl)
    def ci(vals):
        vals = sorted(v for v in vals if v is not None)
        return [round(vals[int(.025 * len(vals))], 4), round(vals[int(.975 * len(vals)) - 1], 4)] if len(vals) > 20 else [None, None]
    ev = [[e, round(pt[e], 4)] + ci([b.get(e) for b in boots]) + [ns[e]] for e in sorted(pt)]
    return {"n": len(recs), "communities": len(cl), "event": ev, "pooled": [round(pool, 4)] + ci(poolb),
            "pre_mean": round(naive[0][1] / naive[0][0], 4), "post_mean": round(naive[1][1] / naive[1][0], 4)}
out = {"stagger": {
    "treated_within_1_day": run(lambda tr, d: None if tr is None else float(tr is True and d is not None and d <= 1)),
    "treated_at_all": run(lambda tr, d: None if tr is None else float(tr is True)),
    "never_started": con.execute("select count(*) from communities where in_gas_trial='Yes' and poct_start_date is null").fetchone()[0],
    "started": con.execute("select count(*) from communities where poct_start_date is not null").fetchone()[0],
    "bins": {"lo": LO, "hi": HI, "width_days": 91}}}


# ---- 1b. robustness: second method (linear probability model, community + quarter fixed effects, clustered SE) ----
import numpy as np
def twfe(outcome):
    recs = [(c, qidx(d), 1.0 if (st is not None and d >= st) else 0.0, y) for c, d, st, tr, days in rows
            for y in [outcome(tr, days)] if y is not None]
    cs = sorted({r[0] for r in recs}); nq = max(r[1] for r in recs) + 1
    X = np.zeros((len(recs), 1 + len(cs) + nq - 1)); y = np.array([r[3] for r in recs]); cl = np.array([r[0] for r in recs])
    for i, (c, q, post, _) in enumerate(recs):
        X[i, 0] = post; X[i, 1 + cs.index(c)] = 1
        if q > 0: X[i, 1 + len(cs) + q - 1] = 1
    XtXi = np.linalg.pinv(X.T @ X); b = XtXi @ X.T @ y; e = y - X @ b; meat = 0
    for g in cs: m = cl == g; sc = X[m].T @ e[m]; meat = meat + np.outer(sc, sc)
    G = len(cs); n, pcol = X.shape; V = XtXi @ meat @ XtXi * (G / (G - 1)) * ((n - 1) / (n - pcol)); se = float(np.sqrt(V[0, 0]))
    return [round(float(b[0]), 4), round(float(b[0] - 1.96 * se), 4), round(float(b[0] + 1.96 * se), 4)]
out["stagger"]["robustness_fixed_effects"] = {
    "treated_within_1_day": twfe(lambda tr, d: None if tr is None else float(tr is True and d is not None and d <= 1)),
    "treated_at_all": twfe(lambda tr, d: None if tr is None else float(tr is True)),
    "note": "Two-way fixed effects can be biased when effects differ by start time; shown only as a cross-check."}

# ---- 2. long gaps in recorded tests ----
gaps = con.execute("""
with g as (select community_id, visit_date, lag(visit_date) over (partition by community_id order by visit_date) prev from gas_visits),
mx as (select max(visit_date) d from gas_visits)
select c.community_name, max(date_diff('day', prev, visit_date)) longest_gap, date_diff('day', max(visit_date), (select d from mx)) days_since_last
from g join communities c using (community_id) group by 1 order by 1""").fetchall()
out["quiet"] = {"threshold_days": 60, "data_end": str(con.execute("select max(visit_date) from gas_visits").fetchone()[0]),
                "communities": [[n, gp, ds] for n, gp, ds in gaps if (gp or 0) > 60 or ds > 60]}

# ---- 3. trust checks ----
conc = con.execute("""select coalesce(result_2_if_repeat,result_1) r, lab_culture_result l, count(*) from gas_tests
    where test_type='PoCT' and lab_culture_result is not null and coalesce(result_2_if_repeat,result_1) in ('Strep A detected','Strep A not detected')
    group by 1,2""").fetchall()
cm = {(r, l): n for r, l, n in conc}
tp, fn, fp, tn = cm.get(("Strep A detected", "Strep A detected"), 0), cm.get(("Strep A not detected", "Strep A detected"), 0), cm.get(("Strep A detected", "Strep A not detected"), 0), cm.get(("Strep A not detected", "Strep A not detected"), 0)
def wil(x, n, z=1.96):
    p = x / n; d = 1 + z*z/n; c = (p + z*z/(2*n))/d; h = z*math.sqrt(p*(1-p)/n + z*z/(4*n*n))/d; return [round(p, 3), round(c-h, 3), round(c+h, 3)]
def screen(col):
    rs = con.execute(f"select {col}, count(*), count(*) filter (where interpretation in ('Invalid','Aborted','Indeterminate')) from gas_poct_runs where run_sequence=1 group by 1").fetchall()
    N = sum(r[1] for r in rs); X = sum(r[2] for r in rs); flagged = 0; tested = 0
    for _, n, x in rs:
        if n >= 30:
            tested += 1; p0 = (X - x) / (N - n)
            if (x / n - p0) / math.sqrt(p0 * (1 - p0) / n) >= 3.5 and x / n >= 1.5 * p0: flagged += 1   # must be unusual AND materially higher
    return {"groups_checked": tested, "flagged": flagged}
out["trust"] = {"agreement": {"both_detected": tp, "poct_negative_lab_positive": fn, "poct_positive_lab_negative": fp, "both_not_detected": tn,
                              "agree_on_lab_positive": wil(tp, tp + fn), "agree_on_lab_negative": wil(tn, tn + fp)},
                "invalid_screen": {"device": screen("device_serial"), "tube_lot": screen("tube_lot"), "software": screen("software_version")}}
(ROOT / "docs" / "silver.json").write_text(json.dumps(out, separators=(",", ":")))
s = out["stagger"]
for k in ("treated_within_1_day", "treated_at_all"):
    print(k, "n", s[k]["n"], "pooled", s[k]["pooled"], "pre/post mean", s[k]["pre_mean"], s[k]["post_mean"])
    print("   event", [(e[0], e[1]) for e in s[k]["event"]])
print("quiet:", out["quiet"]); print("trust:", out["trust"])
