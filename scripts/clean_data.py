"""Clean the Hack for Hearts dataset. Reads data/, writes data_clean/. The raw files in data/ are never changed.

What it does (justifications in data_clean/CLEANING.md):
  R1  Remove exact duplicate HL7 messages (same MSH-10, byte-identical copies sent twice).
  R2  Remove same-person, same-day duplicate visits that contradict each other, with their tests,
      analyser runs, HL7 messages, treatment and outcome rows.
  V1  Blank skin_sores_present where it contradicts an impetigo diagnosis.
  V2  Blank patients.indigenous_status where the detailed answer was "Prefer not to say",
      and recompute monthly_counts.arf_cases_indigenous / rate_per_100k_indigenous to match.
  F1  Flag (do not remove) ARF episodes with onset before age 3.

Outputs in data_clean/: the cleaned tables (same names and columns as data/), removed/<table>.csv
(every removed row plus removal_reason), changes.csv (every changed value), flags/ (kept but suspicious).
Run: python scripts/clean_data.py
"""
import pathlib, shutil, re
import pandas as pd

ROOT = pathlib.Path(__file__).resolve().parent.parent
SRC, OUT = ROOT / "data", ROOT / "data_clean"

# Read every value as text so untouched cells are written back byte for byte.
T = {f.stem: pd.read_csv(f, dtype=str, keep_default_na=False) for f in sorted(SRC.glob("*.csv"))}
removed, changes, flags = {}, [], {}

def remove(table, mask, reason):
    rows = T[table][mask].copy()
    if len(rows):
        rows["removal_reason"] = reason
        removed[table] = pd.concat([removed.get(table, rows.iloc[:0]), rows])
        T[table] = T[table][~mask].reset_index(drop=True)
    return len(rows)

def change(table, mask, column, new, reason, key):
    df = T[table]
    for _, r in df[mask].iterrows():
        changes.append({"table": table, "key": r[key], "column": column, "old_value": r[column], "new_value": new, "reason": reason})
    df.loc[mask, column] = new
    return int(mask.sum())

log = {}

# ---- R1: exact duplicate HL7 messages -------------------------------------------------------------
hl7_raw = (SRC / "gas_poct_hl7_messages.txt").read_text(encoding="utf-8")
blocks = hl7_raw.rstrip("\n").split("\n\n")
header, msgs = blocks[0], blocks[1:]
assert header.startswith("#") and all(m.startswith("MSH|") for m in msgs)
mid = lambda m: m.split("\n", 1)[0].split("|")[9]
seen, kept_msgs, hl7_removed = {}, [], []
for m in msgs:
    k = mid(m)
    if k in seen:
        assert seen[k] == m, f"message {k} repeated with different content: not a plain resend"
        hl7_removed.append((k, "R1 exact duplicate HL7 message (same MSH-10, identical content)"))
    else:
        seen[k] = m; kept_msgs.append(m)
log["R1"] = len(hl7_removed)

# ---- R2: contradictory same-day duplicate visits ---------------------------------------------------
V = T["gas_visits"]
dup = V.duplicated(["participant_id", "visit_date"], keep=False)
cols = [c for c in V.columns if c != "visit_id"]
groups = V[dup].groupby(["participant_id", "visit_date"])
conflicting = [g.visit_id.tolist() for _, g in groups if len(g[cols].drop_duplicates()) > 1]
identical = [g.visit_id.tolist() for _, g in groups if len(g[cols].drop_duplicates()) == 1]
bad_visits = {v for grp in conflicting for v in grp} | {v for grp in identical for v in grp[1:]}
assert not T["arf_episodes"].preceding_gas_visit_id.isin(bad_visits).any(), "a duplicate visit is linked to an ARF episode"
why = "R2 same participant and date as another visit record with conflicting details; cannot tell which is right"
bad_tests = set(T["gas_tests"][T["gas_tests"].visit_id.isin(bad_visits)].test_id)
bad_msgs = set(T["gas_poct_runs"][T["gas_poct_runs"].visit_id.isin(bad_visits)].message_control_id)
log["R2"] = {
    "visit pairs": len(conflicting) + len(identical),
    "gas_visits": remove("gas_visits", T["gas_visits"].visit_id.isin(bad_visits), why),
    "gas_tests": remove("gas_tests", T["gas_tests"].visit_id.isin(bad_visits), why),
    "gas_poct_runs": remove("gas_poct_runs", T["gas_poct_runs"].visit_id.isin(bad_visits), why),
    "gas_treatment": remove("gas_treatment", T["gas_treatment"].visit_id.isin(bad_visits), why),
    "gas_outcomes": remove("gas_outcomes", T["gas_outcomes"].visit_id.isin(bad_visits), why),
}
before = len(kept_msgs)
hl7_removed += [(mid(m), why) for m in kept_msgs if mid(m) in bad_msgs]
kept_msgs = [m for m in kept_msgs if mid(m) not in bad_msgs]
log["R2"]["hl7 messages"] = before - len(kept_msgs)

# ---- V1: impetigo diagnosed but "no skin sores" ----------------------------------------------------
V = T["gas_visits"]
m = (V.diagnosis == "GAS impetigo") & (V.skin_sores_present == "No")
log["V1"] = change("gas_visits", m, "skin_sores_present", "",
                   "V1 contradicts the impetigo (skin sore) diagnosis; true value unknown", "visit_id")

# ---- V2: "Prefer not to say" classed as Indigenous or Non-Indigenous -------------------------------
P = T["patients"]
m = P.indigenous_status_detail.eq("Prefer not to say") & P.indigenous_status.ne("")
log["V2"] = change("patients", m, "indigenous_status", "",
                   "V2 person chose 'Prefer not to say'; a status should not be assigned", "patient_id")

# Recompute monthly_counts.arf_cases_indigenous from episodes (checking it first reproduces the raw table),
# then scale the rate by the same denominator (rate / cases is constant within a region-year).
def indig_counts(patients):
    a = T["arf_episodes"].merge(patients[["patient_id", "region_id", "indigenous_status"]], on="patient_id")
    a = a[a.indigenous_status == "Indigenous"]
    return a.assign(year_month=a.onset_date.str[:7]).groupby(["region_id", "year_month"]).size()
raw_p = pd.read_csv(SRC / "patients.csv", dtype=str, keep_default_na=False)
MC = T["monthly_counts"]
key = pd.MultiIndex.from_frame(MC[["region_id", "year_month"]])
old = indig_counts(raw_p).reindex(key, fill_value=0).to_numpy()
assert (old == MC.arf_cases_indigenous.astype(int).to_numpy()).all(), "cannot reproduce monthly_counts from raw data"
new = indig_counts(T["patients"]).reindex(key, fill_value=0).to_numpy()
mc_changed = 0
for i in [i for i in range(len(MC)) if new[i] != old[i]]:
    r = MC.loc[i]; ident = f"{r.region_id} {r.year_month}"
    rate = f"{float(r.rate_per_100k_indigenous) * new[i] / old[i]:.2f}" if old[i] else r.rate_per_100k_indigenous
    for col, val in [("arf_cases_indigenous", str(new[i])), ("rate_per_100k_indigenous", rate)]:
        changes.append({"table": "monthly_counts", "key": ident, "column": col, "old_value": r[col], "new_value": val,
                        "reason": "V2 recomputed after removing assigned status for 'Prefer not to say'"})
        MC.loc[i, col] = val
    mc_changed += 1
log["V2 monthly_counts rows"] = mc_changed

# ---- F1: ARF onset before age 3 (flag only) ---------------------------------------------------------
A = T["arf_episodes"]
flags["arf_onset_under_3"] = A[A.age_at_onset.astype(int) < 3].assign(
    flag_reason="F1 ARF before age 3 is clinically very rare; kept because dates are consistent and removal would strip whole patient records")
log["F1"] = len(flags["arf_onset_under_3"])

# ---- write ------------------------------------------------------------------------------------------
# Clear only generated output; CLEANING.md (the hand-written log) is kept.
for sub in ("removed", "flags"):
    shutil.rmtree(OUT / sub, ignore_errors=True); (OUT / sub).mkdir(parents=True)
csv = lambda df, p: df.to_csv(p, index=False, lineterminator="\n")

# data dictionary: recompute blank_pct; note the new meaning of a blank where V1/V2 introduce one
DD = T.pop("data_dictionary").copy()
for i, r in DD.iterrows():
    t = r.table[:-4]
    if t in T and r.column in T[t]:
        DD.loc[i, "blank_pct"] = f"{(T[t][r.column] == '').mean() * 100:.1f}"
note = {("patients.csv", "indigenous_status"): " (blank = not stated; cleaned, see data_clean/CLEANING.md V2)",
        ("gas_visits.csv", "skin_sores_present"): " (blank = unknown, contradicted the diagnosis; see data_clean/CLEANING.md V1)"}
for (t, c), s in note.items():
    DD.loc[(DD.table == t) & (DD.column == c), "description"] += s
csv(DD, OUT / "data_dictionary.csv")
for name, df in T.items(): csv(df, OUT / f"{name}.csv")
(OUT / "gas_poct_hl7_messages.txt").write_text(header + "\n\n" + "\n\n".join(kept_msgs) + hl7_raw[len(hl7_raw.rstrip("\n")):], encoding="utf-8")
for name, df in removed.items(): csv(df, OUT / "removed" / f"{name}.csv")
csv(pd.DataFrame(hl7_removed, columns=["message_control_id", "removal_reason"]), OUT / "removed" / "gas_poct_hl7_messages.csv")
csv(pd.DataFrame(changes), OUT / "changes.csv")
for name, df in flags.items(): csv(df, OUT / "flags" / f"{name}.csv")
for f in ["LICENSE", "README_POCT_HL7.md", "README_DATASET.md"]:
    if (SRC / f).exists(): shutil.copy(SRC / f, OUT / f)
for k, v in log.items(): print(k, v)
