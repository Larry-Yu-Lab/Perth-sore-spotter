"""Guardrails. Pure functions, no LLM. Every rule here has a matching eval in evals/run_evals.py."""
import math, re, sqlglot, pathlib
from sqlglot import exp
ROOT = pathlib.Path(__file__).resolve().parent.parent
K = 5   # small-cell threshold: PLACEHOLDER, confirm with the data owners
# person-level identifiers in the Hack for Hearts dataset: aggregate only, never output raw
FORBID_COLS = {"patient_id", "participant_id", "date_of_birth", "sample_id", "message_control_id", "operator", "approver", "device_mac"}
# Not wired into the dashboard (it only embeds suppressed aggregates). Kept for any future question-answering layer.
ALLOWED_TABLES = {"gas_tests", "gas_visits", "gas_treatment", "gas_outcomes", "gas_poct_runs", "gas_participants",
                  "communities", "regions", "population", "monthly_counts", "initiatives", "age_bands"}
BAD_NODES = (exp.Insert, exp.Update, exp.Delete, exp.Drop, exp.Create, exp.Alter, exp.Command, exp.Copy)
class GuardError(Exception): pass

def validate_sql(sql: str) -> str:
    """Gate 2: one read-only SELECT over allowed tables; no file functions; no raw person-level columns."""
    try: trees = sqlglot.parse(sql, read="duckdb")
    except Exception as e: raise GuardError(f"unparseable SQL: {e}")
    if len(trees) != 1 or trees[0] is None: raise GuardError("exactly one statement allowed")
    t = trees[0]
    if not isinstance(t, (exp.Select, exp.Union)) or any(t.find(b) for b in BAD_NODES):
        raise GuardError("read-only SELECT only")
    ctes = {c.alias for c in t.find_all(exp.CTE)}
    for tbl in t.find_all(exp.Table):
        if tbl.name not in ALLOWED_TABLES and tbl.name not in ctes:
            raise GuardError(f"table not allowed: {tbl.name!r}")
    for f in t.find_all(exp.Func):
        n = (f.name if isinstance(f, exp.Anonymous) else f.sql_name()).lower()
        if n.startswith("read_") or n in {"glob", "getenv", "current_setting", "duckdb_settings", "query", "query_table"}:
            raise GuardError(f"function not allowed: {n}")
    for c in t.find_all(exp.Column):
        if c.name in FORBID_COLS and not c.find_ancestor(exp.Count):
            raise GuardError(f"raw person-level column not allowed: {c.name} (aggregate only)")
    for st in t.find_all(exp.Star):   # SELECT * / t.* would expand to person_id; count(*) is fine
        if not st.find_ancestor(exp.Count):
            raise GuardError("SELECT * not allowed: name the columns you need (aggregate only)")
    if not any(t.find_all(exp.AggFunc)):
        raise GuardError("aggregate queries only: use count/sum/... with GROUP BY (no row-level output)")
    return t.sql(dialect="duckdb")

def require_count_col(cols):
    """Gate 3 precondition: suppression works on count columns named 'n' or 'n_*'. Without one we cannot
    suppress small cells, so refuse instead of returning unprotected output."""
    if not any(c == "n" or c.startswith("n_") for c in cols):
        raise GuardError("result has no count column named 'n' or 'n_*': small-cell suppression cannot be applied")

def scope_gate(question: str):
    """Gate 1: crude keyword scope check. Replace/augment with an LLM classifier later."""
    q = question.lower()
    if re.search(r"\bp\d{4,}\b", q):
        raise GuardError("out of scope: individual-level lookup (person code in question)")
    for phrase in ["should we treat", "should i treat", "prescribe", "what dose", "which patient", "who is infected",
                   "worst community", "best community", "rank the communities", "what caused", "proves that",
                   "worst performer", "worst clinic", "worst site", "best clinic", "best site", "most dangerous", "to blame",
                   "given prophylaxis", "should s0", "this patient", "which person", "why did", "caused by", "because of"]:
        if phrase in q:
            raise GuardError(f"out of scope ({phrase!r}): not clinical decision support, no individual lookup, "
                             "no stigmatising rankings, no causal claims from observational data.")

def wilson(x: int, n: int, z=1.96):
    if n == 0: return (None, None)
    p = x / n; d = 1 + z*z/n
    c = (p + z*z/(2*n)) / d; h = z*math.sqrt(p*(1-p)/n + z*z/(4*n*n)) / d
    return (round(c-h, 4), round(c+h, 4))

RATE_COLS = {"positivity", "rate", "pct", "ci_lo", "ci_hi"}
def suppress(cols, rows, k=K):
    """Gate 3a: small-cell suppression. Count columns = 'n' or 'n_*'. Nulls count cols in (0,k) and any derived rates.
    LIMITATION: no complementary suppression (differencing attacks possible) - discuss with researchers."""
    cnt = [i for i, c in enumerate(cols) if c == "n" or c.startswith("n_")]
    rate = [i for i, c in enumerate(cols) if c in RATE_COLS]
    out, n_supp = [], 0
    for r in rows:
        r = list(r)
        if any(r[i] is not None and 0 < r[i] < k for i in cnt):
            n_supp += 1
            for i in cnt + rate: r[i] = None
        out.append(r)
    return out, n_supp

def ontology_checks(cols, rows):
    """Gate 3b: measure sanity from the ontology. Returns list of warnings."""
    w = []
    ix = {c: i for i, c in enumerate(cols)}
    if "positivity" in ix:
        if any(r[ix["positivity"]] is not None and not 0 <= r[ix["positivity"]] <= 1 for r in rows):
            w.append("positivity outside [0,1]: wrong denominator?")
    if "n_pos" in ix and "n_valid" in ix:
        if any(r[ix["n_pos"]] is not None and r[ix["n_valid"]] is not None and r[ix["n_pos"]] > r[ix["n_valid"]] for r in rows):
            w.append("n_pos > n_valid: numerator exceeds denominator")
    return w
