"""SIRS what-if and validation -> docs/model.json (aggregates only).
Question 1 (validation): do the data contain transmission dynamics that a SIRS model can learn?
   Fit SIRS on the first ~2 years of weekly pooled test positivity, forecast the rest, compare with a constant baseline
   and a month-of-year baseline. Positive control: the same pipeline on data simulated from a SIRS, to show the fitting
   works when a signal exists.
Question 2 (what-if, NOT fitted): using the real treatment-delay data (lab era vs point-of-care era) how much shorter is the
   expected infectious time per detected case, and what would that mean in a simple SIRS community? Scenario parameters
   that are not in the data are assumptions and are labelled as such."""
import duckdb, json, math, pathlib, random
import numpy as np
ROOT = pathlib.Path(__file__).resolve().parent.parent
rng = np.random.default_rng(11); random.seed(11)
con = duckdb.connect()
DATA = ROOT / "data_clean"   # cleaned copy of data/ (see data_clean/CLEANING.md)
for f in DATA.glob("*.csv"):
    if f.stem == "changes": continue   # cleaning log, not a dataset table
    con.execute(f"create table {f.stem} as select * from read_csv_auto('{f}', sample_size=-1)")
con.execute("""create view t as select v.visit_id, v.participant_id, v.community_id, v.visit_date, t.test_type,
  case when coalesce(t.result_2_if_repeat,t.result_1)='Strep A detected' or (t.result_2_if_repeat is null and t.lab_culture_result='Strep A detected') then 1
       when coalesce(t.result_2_if_repeat,t.result_1)='Strep A not detected' or t.lab_culture_result='Strep A not detected' then 0 end pos
  from gas_tests t join gas_visits v using (visit_id)""")
wk = con.execute("""select date_trunc('week', visit_date) w, count(pos) n, sum(pos) x from t where pos is not null
                    group by 1 having count(pos) >= 20 order by 1""").fetchall()
n = np.array([r[1] for r in wk], float); x = np.array([r[2] for r in wk], float); T = len(wk); ntr = int(T * 0.68)

def ll(p, n, x):
    p = np.clip(p, 1e-4, 1 - 1e-4); return float(np.sum(x * np.log(p) + (n - x) * np.log(1 - p)))

# ---------- signal tests on the real data ----------
cw = con.execute("""select community_id, date_trunc('week',visit_date) w, count(pos) n, sum(pos) x from t where pos is not null group by 1,2 having count(pos) >= 5 order by 1,2""").fetchall()
by = {}
for c, w, nn, xx in cw: by.setdefault(c, []).append(xx / nn)
num = den = 0
for c, l in by.items():
    if len(l) < 10: continue
    m = sum(l) / len(l); d = [v - m for v in l]; num += sum(d[i] * d[i + 1] for i in range(len(d) - 1)); den += sum(v * v for v in d)
acf1 = num / den
pm = x.sum() / n.sum()
chi = float(np.sum((x - n * pm) ** 2 / (n * pm * (1 - pm))))      # dispersion across weeks, df = T-1
months = np.array([r[0].month for r in wk]); mm = {m: (x[months == m].sum() / n[months == m].sum()) for m in range(1, 13)}
chi_season = float(sum(n[months == m].sum() * (mm[m] - pm) ** 2 / (pm * (1 - pm)) for m in range(1, 13)))   # df = 11
pp = con.execute("""with y as (select participant_id, visit_date, pos, lag(pos) over (partition by participant_id order by visit_date) pp,
   lag(visit_date) over (partition by participant_id order by visit_date) pd from t where pos is not null)
   select pp, count(*), avg(pos) from y where pd is not null and date_diff('day', pd, visit_date) <= 60 group by 1""").fetchall()
pers = {int(r[0]): [r[1], round(r[2], 3)] for r in pp}

# ---------- SIRS: weekly discrete model, positivity = clip(c * I) ----------
G = 1 / 1.5          # recovery per week: mean infectious period 1.5 weeks. ASSUMPTION fixed for identifiability.
def sirs_series(R0, w, c, I0, T):
    S, I, R = 1 - I0, I0, 0.0; out = []
    for _ in range(T):
        out.append(min(0.99, max(1e-3, c * I)))
        new = R0 * G * S * I; S, I, R = S - new + w * R, I + new - G * I, R + G * I - w * R
    return np.array(out)
def fit_sirs(n_tr, x_tr, trials=6000):
    best = (-1e18, None); T_tr = len(n_tr)
    for k in range(trials):
        th = (rng.uniform(0.8, 4), rng.uniform(1 / 80, 1 / 6), rng.uniform(0.3, 3.0), 10 ** rng.uniform(-3, -0.7))
        l = ll(sirs_series(*th, T_tr), n_tr, x_tr)
        if l > best[0]: best = (l, th)
    for k in range(3000):                       # local refinement
        th = tuple(np.clip(np.array(best[1]) * np.exp(rng.normal(0, 0.08, 4)), [0.5, 0.005, 0.1, 1e-4], [6, 0.5, 5, 0.5]))
        l = ll(sirs_series(*th, T_tr), n_tr, x_tr)
        if l > best[0]: best = (l, th)
    return best
def evaluate(n, x, ntr):
    n_tr, x_tr, n_te, x_te = n[:ntr], x[:ntr], n[ntr:], x[ntr:]
    p_const = x_tr.sum() / n_tr.sum()
    mon = np.array([0] * len(n))   # placeholder to keep signature simple
    l_const = ll(np.full(len(n_te), p_const), n_te, x_te)
    sl, th = fit_sirs(n_tr, x_tr)
    l_sirs = ll(sirs_series(*th, len(n))[ntr:], n_te, x_te)
    l_tr_const = ll(np.full(len(n_tr), p_const), n_tr, x_tr)
    return {"n_train_weeks": int(len(n_tr)), "train_gain_sirs_over_constant": round(sl - l_tr_const, 1), "n_test_weeks": int(len(n_te)), "loglik_constant": round(l_const, 1), "loglik_sirs": round(l_sirs, 1),
            "sirs_minus_constant": round(l_sirs - l_const, 1), "const_p": round(float(p_const), 4),
            "sirs_params": {"R0": round(th[0], 2), "waning_per_week": round(th[1], 3), "scale": round(th[2], 2), "I0": round(th[3], 4)}}
real = evaluate(n, x, ntr)
# month-of-year baseline (needs >1 year of training)
mtr = {m: (x[:ntr][months[:ntr] == m].sum() / max(1, n[:ntr][months[:ntr] == m].sum())) for m in range(1, 13)}
real["loglik_month_baseline"] = round(ll(np.array([mtr[m] for m in months[ntr:]]), n[ntr:], x[ntr:]), 1)
# positive control: simulate from a SIRS that is far from equilibrium, with the same weekly sample sizes
truth = (2.2, 1 / 10, 1.4, 0.02)
p_true = sirs_series(*truth, T)
xs = rng.binomial(n.astype(int), p_true).astype(float)
ctrl = evaluate(n, xs, ntr); ctrl["truth"] = {"R0": truth[0], "waning_per_week": round(truth[1], 3), "scale": truth[2], "I0": truth[3]}
ctrl["signal_range"] = [round(float(p_true.min()), 3), round(float(p_true.max()), 3)]

# ---------- what-if (not fitted) ----------
era = {}
for name, cond in (("lab", "t.test_type = 'Laboratory culture'"), ("poct", "t.test_type = 'PoCT'")):
    r = con.execute(f"""select count(*), avg((tr.treated_for_gas_skin_infection)::int), avg(tr.days_to_treatment) filter (where tr.treated_for_gas_skin_infection)
                        from t join gas_treatment tr using (visit_id) where t.pos = 1 and {cond}""").fetchone()
    era[name] = {"n_pos": r[0], "p_treated": round(r[1], 4), "mean_days_to_treatment": round(r[2], 3)}
def infectious_days(e, U, tail): return e["p_treated"] * (e["mean_days_to_treatment"] + tail) + (1 - e["p_treated"]) * U
scen = []
for U in (10, 21):
    for tail in (1, 3):
        dl, dp = infectious_days(era["lab"], U, tail), infectious_days(era["poct"], U, tail)
        scen.append({"untreated_days": U, "days_after_treatment": tail, "lab_days": round(dl, 2), "poct_days": round(dp, 2),
                     "relative_reduction": round(1 - dp / dl, 3)})
def trajectory(R0_lab, U=14, tail=2, days=3 * 365, N=1000, wan=1 / 180):
    dl, dp = infectious_days(era["lab"], U, tail), infectious_days(era["poct"], U, tail); res = {}
    beta = R0_lab / dl
    for name, d in (("lab", dl), ("poct", dp)):
        S, I, R = N - 5.0, 5.0, 0.0; g = 1 / d; pts = []
        for day in range(days + 1):
            if day % 14 == 0: pts.append(round(I / N, 4))
            new = beta * S * I / N; S, I, R = S - new + wan * R, I + new - g * I, R + g * I - wan * R
        res[name] = pts
    res["R_eff_poct"] = round(beta * dp, 2); res["R0_lab"] = R0_lab
    return res
traj = [trajectory(r) for r in (1.3, 1.6, 2.0)]
out = {"data_signal": {"weeks": T, "pooled_positivity": round(float(pm), 4), "acf1_community_weekly": round(acf1, 3),
                       "dispersion_chi2": round(chi, 1), "dispersion_df": T - 1, "season_chi2": round(chi_season, 1), "season_df": 11,
                       "persistence_after_positive_vs_negative_60d": pers},
       "validation": {"train_weeks": ntr, "test_weeks": T - ntr, "real": real, "positive_control": ctrl},
       "whatif": {"era": era, "scenarios": scen, "trajectories": traj, "assumptions": {
           "population": 1000, "waning_days": 180, "untreated_days_range": [10, 21], "days_after_treatment_range": [1, 3],
           "note": "Assumptions, not from the data: untreated infectious days, days still infectious after treatment, waning of immunity, R0. Treatment delay and share treated ARE from the data."}}}
(ROOT / "docs" / "model.json").write_text(json.dumps(out, separators=(",", ":")))
print(json.dumps({k: out[k] for k in ("data_signal", "validation")}, indent=1)); print(era); print(scen); print([ (t["R0_lab"], t["R_eff_poct"], t["lab"][-1], t["poct"][-1]) for t in traj])
