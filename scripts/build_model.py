"""SIRS what-if and validation -> docs/model.json (aggregates only).
Question 1 (validation): do the data contain transmission dynamics that a SIRS model can learn?
   Fit SIRS on the first ~2 years of weekly pooled test positivity, forecast the rest, compare with a constant baseline
   and a month-of-year baseline. Positive control: the same pipeline on data simulated from a SIRS, to show the fitting
   works when a signal exists.
Question 2 (what-if, NOT fitted): using the real treatment-delay data (lab era vs point-of-care era) how much shorter is the
   expected infectious time per detected case, and what would that mean in a simple SIRS community? Scenario parameters
   that are not in the data are assumptions and are labelled as such."""
import datetime, duckdb, json, math, pathlib, random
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
    pred = sirs_series(*th, len(n))
    return {"_pred": pred.tolist(), "_const": float(p_const), "n_train_weeks": int(len(n_tr)), "train_gain_sirs_over_constant": round(sl - l_tr_const, 1), "n_test_weeks": int(len(n_te)), "loglik_constant": round(l_const, 1), "loglik_sirs": round(l_sirs, 1),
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
def history(n, x, r, label):
    pred = np.array(r.pop("_pred")); pc_ = r.pop("_const"); te = slice(ntr, None); nn, xx = n[te], x[te]
    po = xx / nn; mae = lambda q: round(float(np.sum(nn * np.abs(po - q)) / nn.sum()) * 100, 2)
    rm = lambda q: round(float(np.sqrt(np.sum(nn * (po - q) ** 2) / nn.sum())) * 100, 2)
    q_s, q_c = pred[te], np.full(len(po), pc_)
    def cover(q):   # share of held-out weeks whose count falls inside the model's 95% binomial prediction interval
        sd = np.sqrt(nn * q * (1 - q)); return round(float(np.mean(np.abs(xx - nn * q) <= 1.96 * sd)), 3)
    lo, hi = [], []
    for a, b in zip(x, n):
        p_ = a / b; d = 1 + 3.84 / b; c = (p_ + 1.96 ** 2 / (2 * b)) / d; h = 1.96 * math.sqrt(p_ * (1 - p_) / b + 3.84 / (4 * b * b)) / d; lo.append(round(c - h, 4)); hi.append(round(c + h, 4))
    trn = slice(0, ntr); n1, x1 = n[trn], x[trn]; po1 = x1 / n1
    mae1 = lambda q: round(float(np.sum(n1 * np.abs(po1 - q)) / n1.sum()) * 100, 2)
    train_metrics = {"mae_points_sirs": mae1(pred[trn]), "mae_points_flat": mae1(np.full(len(po1), pc_))}
    return {"train_metrics": train_metrics, "label": label, "train_weeks": ntr, "weeks": [str(r_[0])[:10] for r_ in wk], "n": n.astype(int).tolist(), "x": x.astype(int).tolist(),
            "obs": [round(float(a / b), 4) for a, b in zip(x, n)], "ci": [lo, hi], "sirs": [round(float(v), 4) for v in pred], "flat": round(pc_, 4),
            "test_metrics": {"mae_points_sirs": mae(q_s), "mae_points_flat": mae(q_c), "rmse_points_sirs": rm(q_s), "rmse_points_flat": rm(q_c),
                             "within_95_sirs": cover(q_s), "within_95_flat": cover(q_c)}}
hist_real = history(n, x, real, "Real data"); hist_ctrl = history(n, xs, ctrl, "Simulated from a known SIRS (positive control)")
out = {"history": {"real": hist_real, "control": hist_ctrl}, "data_signal": {"weeks": T, "pooled_positivity": round(float(pm), 4), "acf1_community_weekly": round(acf1, 3),
                       "dispersion_chi2": round(chi, 1), "dispersion_df": T - 1, "season_chi2": round(chi_season, 1), "season_df": 11,
                       "persistence_after_positive_vs_negative_60d": pers},
       "validation": {"train_weeks": ntr, "test_weeks": T - ntr, "real": real, "positive_control": ctrl},
       "whatif": {"era": era, "scenarios": scen, "trajectories": traj, "assumptions": {
           "population": 1000, "waning_days": 180, "untreated_days_range": [10, 21], "days_after_treatment_range": [1, 3],
           "note": "Assumptions, not from the data: untreated infectious days, days still infectious after treatment, waning of immunity, R0. Treatment delay and share treated ARE from the data."}}}
(ROOT / "docs" / "model.json").write_text(json.dumps(out, separators=(",", ":")))
print(json.dumps({k: out[k] for k in ("data_signal", "validation")}, indent=1)); print(era); print(scen); print([ (t["R0_lab"], t["R_eff_poct"], t["lab"][-1], t["poct"][-1]) for t in traj])

# ---------- Q1: how likely is a positive point-of-care result to be a true positive, by community ----------
ref = con.execute("""select coalesce(t.result_2_if_repeat, t.result_1) r, t.lab_culture_result l, count(*) from gas_tests t
    where t.test_type='PoCT' and t.lab_culture_result is not null
      and coalesce(t.result_2_if_repeat, t.result_1) in ('Strep A detected','Strep A not detected') group by 1,2""").fetchall()
cm = {(r, l): c for r, l, c in ref}
TP, FN = cm.get(("Strep A detected", "Strep A detected"), 0), cm.get(("Strep A not detected", "Strep A detected"), 0)
FP, TN = cm.get(("Strep A detected", "Strep A not detected"), 0), cm.get(("Strep A not detected", "Strep A not detected"), 0)
def wil(xx, nn, z=1.96):
    p = xx / nn; d = 1 + z * z / nn; c = (p + z * z / (2 * nn)) / d; h = z * math.sqrt(p * (1 - p) / nn + z * z / (4 * nn * nn)) / d
    return p, max(0, c - h), min(1, c + h)
se, se_lo, se_hi = wil(TP, TP + FN); sp, sp_lo, sp_hi = wil(TN, TN + FP)
def ppv_npv(app, se_, sp_):
    prev = min(1, max(0, (app + sp_ - 1) / (se_ + sp_ - 1)))
    num = se_ * prev; den = num + (1 - sp_) * (1 - prev)
    num2 = sp_ * (1 - prev); den2 = num2 + (1 - se_) * prev
    return (num / den if den else None), (num2 / den2 if den2 else None), prev
pc = con.execute("""select c.community_id, count(*) n, sum(pos) x from t join communities c using (community_id)
                    where t.test_type='PoCT' and pos is not null group by 1 order by 1""").fetchall()
ppv = {}
for cid, nn, xx in pc:
    if nn < 5: continue
    p, plo, phi = wil(int(xx), int(nn)); vals = []
    for a in (plo, p, phi):
        for s1 in (se_lo, se, se_hi):
            for s2 in (sp_lo, sp, sp_hi):
                vals.append(ppv_npv(a, s1, s2))
    pv = [v[0] for v in vals if v[0] is not None]; nv = [v[1] for v in vals if v[1] is not None]
    mid = ppv_npv(p, se, sp)
    ppv[cid] = {"n": int(nn), "positivity": round(p, 3), "ppv": round(mid[0], 3), "ppv_range": [round(min(pv), 3), round(max(pv), 3)],
                "npv": round(mid[1], 3), "npv_range": [round(min(nv), 3), round(max(nv), 3)]}
out["ppv"] = {"sensitivity": [round(se, 3), round(se_lo, 3), round(se_hi, 3)], "specificity": [round(sp, 3), round(sp_lo, 3), round(sp_hi, 3)],
              "n_reference_samples": TP + FN + FP + TN, "by_community": ppv,
              "method": "Rogan-Gladen correction of observed positivity with sensitivity and specificity against lab culture (itself imperfect), then Bayes' rule. Range = 95% intervals of all three inputs combined. A property of the test and the group tested, not a diagnosis of any person."}
# ---------- Q3: parameter presets with sources actually read ----------
out["refs"] = {
 "skin_sores_nt": {"label": "Skin sores (impetigo), remote Northern Territory Aboriginal communities", "infectious_days": [12.19, 19.97], "infectious_days_ci": [10.23, 24.56],
   "R0": [1.10, 1.60], "R0_by_dataset": {"PHN (children under 5)": [1.60, 1.56, 1.65], "HH (general population)": [1.10, 1.09, 1.11], "RC": [1.42, 1.34, 1.51]},
   "immunity": "SIS model: no period of immunity assumed (recovered people become susceptible again)",
   "caveat": "Infectious period here includes the effect of routine treatment, so it is shorter than the natural period. Estimated from three datasets of impetigo, driven mainly by GAS in these settings.",
   "cite": "Lydeamore MJ et al. PLoS Comput Biol 2020;16(10):e1007838, doi:10.1371/journal.pcbi.1007838 (Table 2; Discussion)"},
 "gas_general": {"label": "GAS and ARF SIS model (setting not checked by us)", "recovery_per_day_treated": [0.1, 1.0], "treatment_efficacy": [0.8, 1.0],
   "cite": "Yokchoo K, Patanarapeelert K, Patanarapeelert N. Theor Biol Med Model 2019;16:14, doi:10.1186/s12976-019-0110-8 (Table 1)",
   "caveat": "Ranges for treated recovery in a general GAS model, not an Australian community estimate."},
 "not_found": "We found no published estimate for sore-throat (pharyngitis) infectious period or waning immunity specific to remote Australian communities; enter your own and treat results as illustration."}
(ROOT / "docs" / "model.json").write_text(json.dumps(out, separators=(",", ":")))
print("ppv communities:", len(ppv), "sens/spec", out["ppv"]["sensitivity"], out["ppv"]["specificity"]); print(list(ppv.items())[:2])

# ---------- additions: region priors, BPG treatment pattern from the data, BPG pharmacokinetic references ----------
rg = con.execute("""select c.region_id, r.health_region, r.pop_total, count(*) n, sum(pos) x from t join communities c using (community_id) join regions r using (region_id)
                    where t.test_type='PoCT' and pos is not null group by 1,2,3 order by 1""").fetchall()
out["ppv"]["by_region"] = {rid: {"name": nm, "population": int(pt), "n": int(nn), "x": int(xx)} for rid, nm, pt, nn, xx in rg}
for cid, nn, xx in pc: 
    if cid in out["ppv"]["by_community"]: out["ppv"]["by_community"][cid]["x"] = int(xx)
bp = {}
for name, cond in (("poct", "t.test_type = 'PoCT'"), ("lab", "t.test_type = 'Laboratory culture'")):
    r = con.execute(f"""select count(*), count(*) filter (where tr.treatment_administered = 'Bicillin (BPG) injection'),
        avg(tr.days_to_treatment) filter (where tr.treatment_administered = 'Bicillin (BPG) injection')
        from t join gas_treatment tr using (visit_id) where t.pos = 1 and {cond}""").fetchone()
    bp[name] = {"n_pos": r[0], "share_bpg": round(r[1] / r[0], 3), "mean_days_to_bpg": round(r[2], 2)}
for name, cond in (("poct", "t.test_type = 'PoCT'"), ("lab", "t.test_type = 'Laboratory culture'")):
    r = con.execute(f"""select count(*), count(*) filter (where tr.treatment_administered = 'Bicillin (BPG) injection')
        from t join gas_treatment tr using (visit_id) where t.pos = 0 and {cond}""").fetchone()
    bp[name]["n_neg"] = r[0]; bp[name]["share_bpg_neg"] = round(r[1] / r[0], 3)
vr = con.execute("""select count(*) * 1000.0 / (select sum(population) from communities where in_gas_trial = 'Yes')
    / (date_diff('day', min(visit_date), max(visit_date)) / 365.25) from t""").fetchone()[0]
bp["visits_per_1000_per_year"] = round(vr, 2)
# yearly numbers (calendar years, scaled for the part of the year observed) used for monthly interpolation in the page
_pop = con.execute("select sum(population) from communities where in_gas_trial = 'Yes'").fetchone()[0]
_mn, _mx = con.execute("select min(visit_date), max(visit_date) from t").fetchone()
vy = {}
for yr, nn in con.execute("select year(visit_date), count(*) from t group by 1 order by 1").fetchall():
    a = max(_mn, datetime.date(yr, 1, 1)); b = min(_mx, datetime.date(yr, 12, 31))
    vy[str(yr)] = round(nn * 1000.0 / _pop / (((b - a).days + 1) / 365.25), 2)
bp["visits_by_year"] = vy
out["bpg_pattern"] = bp
out["refs"]["bpg"] = {
  "default_protection_days": 11,
  "default_basis": "Mean serum penicillin G level fell below 0.02 ug/mL by day 11 after one 1.2 million unit BPG injection (Broderick et al. 2011).",
  "figures": [
    "Half-life of serum penicillin G 4.1 days; more than 50% of people below 0.02 ug/mL on day 9 and below 0.01 on day 16; levels 'less than protective' in under 2.5 weeks (Broderick 2011).",
    "Only 23.2% of 5,000 simulated patients kept levels above 0.02 mg/L four weeks after the last dose of 1.2 MU every 4 weeks; 'nearly fully cleared from the body within 1 month' (Neely 2014)."],
  "cites": ["Broderick MP, Hansen CJ, Russell KL, Kaplan EL, Blumer JL, Faix DJ. PLoS One 2011;6(10):e25308, doi:10.1371/journal.pone.0025308",
            "Neely M, Kaplan EL, Blumer JL, Faix DJ, Broderick MP. Antimicrob Agents Chemother 2014;58(11):6735-6741, doi:10.1128/AAC.02744-14"],
  "caveat": "Measured in 329 healthy young male US military recruits given 1.2 million units (not remote-community children). The 0.02 ug/mL threshold is one proposed minimum for protection (range proposed 0.01 to 0.03). We found no source for how long a treated person stays infectious after BPG, or the infectious period of untreated infection."}
(ROOT / "docs" / "model.json").write_text(json.dumps(out, separators=(",", ":")))
print(out["bpg_pattern"], list(out["ppv"]["by_region"].items())[:1])
