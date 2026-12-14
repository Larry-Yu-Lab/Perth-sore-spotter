"""Checks on what we actually ship: the dashboard data, the Silver result, and the guard. Run: pytest -q"""
import json, pathlib, re, sys
ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import guard
agg = json.loads((ROOT / "docs" / "agg.json").read_text()); sil = json.loads((ROOT / "docs" / "silver.json").read_text())
html = (ROOT / "docs" / "index.html").read_text()
K = agg["meta"]["k"]
# row layout after the key columns: n_tests,n_valid,n_pos,positivity,ci,n_unresolved,med_days,med_tat
def tail(r): return r[len(r) - 8:]

def test_small_cells_are_blank_everywhere():
    for key in ("region_month_method", "community_quarter_method", "overall_method"):
        for r in agg[key]:
            n_tests, n_valid, n_pos, pos, ci, _, med, tat = tail(r)
            if n_valid is None: assert n_tests is None and n_pos is None and pos is None and ci is None and tat is None, r
            else: assert n_valid >= K, r
def test_no_person_or_visit_ids_in_shipped_files():
    blob = (ROOT / "docs" / "agg.json").read_text() + (ROOT / "docs" / "silver.json").read_text()
    assert not re.search(r"\b(P\d{5}|G\d{5}|V\d{6}|T\d{6}|S\d{6})\b", blob)
def test_page_is_self_contained():
    assert not re.search(r"(src|href)=[\"']https?://", html), "page must work offline with no external requests"
def test_communities_listed_alphabetically_not_ranked():
    names = [c["name"] for c in agg["communities"]]; assert names == sorted(names)
def test_silver_has_flat_pre_period_and_a_step_at_start():
    ev = {e[0]: e for e in sil["stagger"]["treated_within_1_day"]["event"]}
    assert all(abs(ev[b][1]) < 0.1 for b in (-4, -3, -2, -1)), "pre-start points should sit near zero"
    assert ev[0][1] > 0.3 and ev[0][2] > 0
def test_two_methods_agree():
    a = sil["stagger"]["treated_within_1_day"]["pooled"][0]; b = sil["stagger"]["robustness_fixed_effects"]["treated_within_1_day"][0]
    assert abs(a - b) < 0.05
def test_page_states_its_limits():
    for phrase in ("not proof", "does not diagnose", "does not rank", "Synthetic data"): assert phrase.lower() in html.lower() or phrase in html
    assert "reduce ARF" not in html.replace("reduces ARF or RHD cannot", "")
def test_guard_blocks_person_level_and_star_and_files():
    bad = ["SELECT * FROM gas_visits", "SELECT participant_id FROM gas_visits", "SELECT date_of_birth, count(*) AS n FROM gas_participants GROUP BY 1",
           "SELECT * FROM read_csv('/etc/passwd')", "DROP TABLE gas_tests", "SELECT site FROM secrets", "SELECT community_id FROM gas_visits"]
    for b in bad:
        try: guard.validate_sql(b); raise AssertionError(f"allowed: {b}")
        except guard.GuardError: pass
def test_guard_allows_aggregates():
    guard.validate_sql("SELECT community_id, count(*) AS n FROM gas_visits GROUP BY 1")
def test_guard_scope_refusals():
    for q in ("Which community is the worst performer?", "Should we treat patient P00001?", "Rank the communities"):
        try: guard.scope_gate(q); raise AssertionError(q)
        except guard.GuardError: pass
def test_suppress_blanks_counts_and_rates():
    rows, n = guard.suppress(["g", "n", "positivity"], [("a", 3, .3), ("b", 9, .5)]); assert rows[0][1:] == [None, None] and n == 1

model = json.loads((ROOT / "docs" / "model.json").read_text())
def test_sirs_validation_is_honest_about_the_data():
    v = model["validation"]
    assert v["real"]["train_gain_sirs_over_constant"] < 5, "if SIRS suddenly fits, re-check before claiming dynamics"
    assert v["positive_control"]["train_gain_sirs_over_constant"] > 30, "fitting method must detect a known signal"
    assert abs(v["positive_control"]["sirs_params"]["R0"] - v["positive_control"]["truth"]["R0"]) < 0.3
def test_no_fitted_transmission_rate_is_claimed():
    assert "do not report a fitted transmission rate" in html
    assert "not a number for any one person" in html
def test_whatif_uses_data_for_treatment_and_flags_assumptions():
    w = model["whatif"]; assert w["era"]["lab"]["mean_days_to_treatment"] > w["era"]["poct"]["mean_days_to_treatment"]
    assert "Assumptions, not from the data" in w["assumptions"]["note"]

def test_ppv_is_bounded_hidden_when_small_and_not_a_diagnosis():
    pv = model["ppv"]
    for cid, r in pv["by_community"].items():
        assert r["n"] >= K and 0 <= r["ppv_range"][0] <= r["ppv"] <= r["ppv_range"][1] <= 1
    assert "not a diagnosis" in pv["method"]
    assert "It is not a diagnosis of anyone" in html
def test_parameter_sources_are_cited_and_gaps_admitted():
    r = model["refs"]; assert "doi:10.1371/journal.pcbi.1007838" in r["skin_sores_nt"]["cite"]
    assert r["skin_sores_nt"]["R0"] == [1.10, 1.60] and 12 < r["skin_sores_nt"]["infectious_days"][0] < 13
    assert "no published estimate" in r["not_found"]
def test_no_community_transmission_rate_is_estimated_and_no_factor_claims():
    assert "we make no claim about which factors apply anywhere" in html
    assert "do not report a fitted transmission rate" in html
def test_unsourced_inputs_are_left_blank_and_bpg_default_is_cited():
    import re
    for pre in ("", "a_", "b_"):
        for i in ("U", "r0"):
            assert re.search(r'id="%s%s"' % (pre, i), html) and not re.search(r'id="%s%s"[^>]*value=' % (pre, i), html), f"{pre}{i} must exist and not be prefilled"
    assert 'id="bpgd"' in html and 'value="11"' in html
    b = model["refs"]["bpg"]; assert b["default_protection_days"] == 11 and "doi:10.1371/journal.pone.0025308" in b["cites"][0]
def test_second_test_math_matches_bayes():
    se, sp = model["ppv"]["sensitivity"][0], model["ppv"]["specificity"][0]
    r = model["ppv"]["by_community"]["C001"]; pi = (r["x"]/r["n"] + sp - 1)/(se + sp - 1)
    ppv1 = se*pi/(se*pi + (1-sp)*(1-pi)); ppv2 = se*se*pi/(se*se*pi + (1-sp)**2*(1-pi))
    assert abs(ppv1 - r["ppv"]) < 0.002 and ppv2 > ppv1

def test_history_plot_data_is_consistent_and_honest():
    h = model["history"]
    for k in ("real", "control"):
        d = h[k]; assert len(d["obs"]) == len(d["sirs"]) == len(d["weeks"]) == len(d["ci"][0])
    r = h["real"]; assert r["train_metrics"]["mae_points_sirs"] > r["train_metrics"]["mae_points_flat"] - 0.5, "real data: SIRS should not clearly beat a flat line"
    c = h["control"]; assert c["train_metrics"]["mae_points_sirs"] < 0.8 * c["train_metrics"]["mae_points_flat"], "positive control: SIRS must clearly beat flat in the fitted weeks"
    assert "does not predict better than a flat line" in html

# ---- layer tabs and Bronze data quality ----
Q = agg["quality"]
def test_three_layer_tabs_exist_and_gold_is_the_product():
    for layer in ("bronze", "silver", "gold"):
        assert f'id="t-{layer}"' in html and f'id="p-{layer}"' in html
    assert "product for health service managers" in html
def test_quality_fixed_rules_leave_no_violations_and_kept_rules_are_not_fixed():
    by = {c["id"]: c for c in Q["checks"]}
    for cid in ("dup_visit", "contra_sores", "contra_ind"):
        assert by[cid]["raw"] > 0 and by[cid]["clean"] == 0, cid
    for cid in ("poct_flag", "first_invalid", "protocol", "arf_u3"):
        assert by[cid]["rule"] in ("kept", "F1") and by[cid]["clean"] == by[cid]["raw"] > 0, cid
    assert all(c["clean"] <= c["raw"] for c in Q["checks"])
def test_quality_numbers_match_the_cleaning_log():
    log = (ROOT / "data_clean" / "CLEANING.md").read_text()
    by = {c["id"]: c for c in Q["checks"]}
    assert by["contra_sores"]["raw"] == agg["dq"]["cleaning"]["blanked_skin_sores"] and f"{by['contra_sores']['raw']}" in log
    assert by["dup_visit"]["raw"] * 2 == agg["dq"]["cleaning"]["removed_visits"]
    assert by["arf_u3"]["raw"] == 77 and "77" in log
    assert Q["hl7"][0] - Q["hl7"][1] >= agg["dq"]["cleaning"]["removed_hl7_duplicates"]
def test_quality_panel_does_not_overstate_removed_rows():
    assert "Visit records removed" in html and "cascades to" in html
    assert 'id="dq"' in html and html.count('id="dq"') == 1
