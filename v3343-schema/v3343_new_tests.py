# -*- coding: utf-8 -*-
"""v3.3.4.3 new-field tests (self red-team): verifier_absent + fetch_coverage.

Two new optional fields, from the 11-28 round:
  - verification.verifier_absent (DSHCorrectover): honest state meaning the executing node has
    no verifier for this signature type (measured for mbedTLS 3.6.2 / ESP-IDF). MUST NOT be
    combined with a pinned signature_ref.verifier (no verifier exists to pin).
  - scope.fetch_coverage (llm-9-to-5): how many source records could not be fetched, so a short
    count announces itself as a lower bound.

Negative tests (must REJECT): a self-contradictory verifier_absent, a malformed fetch_coverage.
Acceptance tests (must ACCEPT): an honest verifier_absent record, an honest fetch_coverage.

Run: python v3343_new_tests.py
Exit 0 = all pass; 1 = a gap or a false positive.
"""
import json, jsonschema, sys, io, contextlib, hashlib

def real_hash(rec):
    import rfc8785
    rec_excl = {k: vv for k, vv in rec.items() if k != "verification"}
    return hashlib.sha256(rfc8785.dumps(rec_excl)).hexdigest()

SCHEMA = "sales_integrity_schema_v3.3.5.json"
s = json.load(open(SCHEMA, encoding="utf-8"))
jsonschema.Draft202012Validator.check_schema(s)
v = jsonschema.Draft202012Validator(s)
import check_schema_v3 as ck

def schema_ok(rec):
    try:
        return not list(v.iter_errors(rec))
    except (ValueError, TypeError):
        return False

def checker_ok(rec, label):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        ok = ck.check(rec, label)
    return ok

def run(name, rec, label, expect_reject, note=""):
    sa = schema_ok(rec)
    cok = checker_ok(rec, label)
    rejected = (not sa) or (not cok)
    good = rejected if expect_reject else (not rejected)
    print("[%s] schema=%s checker=%s expect=%s => %s%s" % (
        name, "accept" if sa else "reject", "pass" if cok else "fail",
        "REJECT" if expect_reject else "ACCEPT", "OK" if good else "!! GAP/FALSE-POSITIVE",
        ("  " + note) if note else ""))
    return good

f1 = json.load(open("fixture_per_seller.json", encoding="utf-8"))

# A record with a real key + a signed, verifiable shape (the v3.3.4 honest pattern)
def _signed():
    r = json.loads(json.dumps(f1))
    r["publisher"]["key_id"] = "nightshift-measure-1"
    r["verification"] = {
        "verify_endpoint": "https://nightshift-agent.solaris-organization.workers.dev/verify/evidence/x",
        "certifier_jwks": "https://nightshift-agent.solaris-organization.workers.dev/certifier/jwks.json",
        "signature_ref": {"kid": "nightshift-measure-1", "alg": "Ed25519",
                          "verifier": {"impl": "@noble/curves", "version": "2.4.0"}},
    }
    r["scope"]["data_sha256"] = "b" * 64
    r["verification"]["payload_sha256"] = real_hash(r)
    r["verification"]["signature_ref"]["payload_sha256"] = r["verification"]["payload_sha256"]
    return r

results = []

# ===== NEGATIVE: verifier_absent self-contradiction =====
# V1: verifier_absent=true + signature_ref.verifier present -> REJECT (no verifier to pin)
r = _signed()
r["verification"]["verifier_absent"] = True
results.append(run("V1 verifier_absent=true + signature_ref.verifier REJECT", r, "V1", expect_reject=True,
                   note="self-contradictory: says no verifier but pins impl@version"))

# V1b: verifier_absent as a non-boolean / false -> schema rejects (const true)
r = _signed()
r["verification"]["verifier_absent"] = False
results.append(run("V1b verifier_absent=false REJECT (const true)", r, "V1b", expect_reject=True))
r = _signed()
r["verification"]["verifier_absent"] = "yes"
results.append(run("V1c verifier_absent='yes' REJECT (not boolean)", r, "V1c", expect_reject=True))

# V2: verifier_absent=true with signature_ref present but NO verifier -> ACCEPT (honest:
#     the record is signed, the signature exists, but the executing node cannot verify it)
r = _signed()
r["verification"]["signature_ref"].pop("verifier")   # a signature with no verifier is the honest shape
r["verification"]["verifier_absent"] = True
results.append(run("V2 verifier_absent=true + signature_ref(no verifier) ACCEPT", r, "V2",
                   expect_reject=False, note="signed but the executing node cannot verify (mbedTLS/ESP-IDF)"))

# V2b: verifier_absent=true with NO signature_ref at all -> ACCEPT (signed, no verifier pinned)
r = _signed()
r["verification"].pop("signature_ref")
r["verification"]["verifier_absent"] = True
results.append(run("V2b verifier_absent=true + no signature_ref ACCEPT", r, "V2b", expect_reject=False))

# ===== NEGATIVE: fetch_coverage malformed =====
# V3: fetch_coverage missing missing_records -> REJECT
r = _signed()
r["scope"]["fetch_coverage"] = {"failed_fetches": 0}
results.append(run("V3 fetch_coverage missing missing_records REJECT", r, "V3", expect_reject=True))

# V4: fetch_coverage negative count -> REJECT
r = _signed()
r["scope"]["fetch_coverage"] = {"missing_records": -1, "failed_fetches": 0}
results.append(run("V4 fetch_coverage missing_records=-1 REJECT", r, "V4", expect_reject=True))

# V5: fetch_coverage not an object -> REJECT
r = _signed()
r["scope"]["fetch_coverage"] = "silent null"
results.append(run("V5 fetch_coverage as string REJECT", r, "V5", expect_reject=True))

# V6: fetch_coverage count as a string -> REJECT
r = _signed()
r["scope"]["fetch_coverage"] = {"missing_records": "6082", "failed_fetches": 0}
results.append(run("V6 fetch_coverage missing_records='6082' REJECT", r, "V6", expect_reject=True))

# V6b: a bool is not an integer count -> REJECT
r = _signed()
r["scope"]["fetch_coverage"] = {"missing_records": True, "failed_fetches": 0}
results.append(run("V6b fetch_coverage missing_records=true REJECT", r, "V6b", expect_reject=True))

# V6c: an extra unknown field in fetch_coverage -> REJECT (additionalProperties: false)
r = _signed()
r["scope"]["fetch_coverage"] = {"missing_records": 0, "failed_fetches": 0, "extra": 1}
results.append(run("V6c fetch_coverage unknown field REJECT", r, "V6c", expect_reject=True))

# ===== ACCEPTANCE: honest fetch_coverage =====
# A1: the Solana case (llm-9-to-5): 6,082 silent blanks on a day -> honest lower bound.
# v3.3.5 (romeoreynolds 2026-12-02): incomplete data cannot state below_bar; the honest state is
# below_bar_incomplete, so the record's per_day below_bar verdict is now stated as such.
r = _signed()
r["scope"]["fetch_coverage"] = {
    "missing_records": 6082, "failed_fetches": 0,
    "note": "solana-rpc.publicnode.com returns result:null for older txs; fell back to api.mainnet-beta.solana.com; missing_txs written into every daily summary",
}
for _tv in r["evidence"]["threshold_verdicts"]:
    if _tv["verdict"] == "below_bar":
        _tv["verdict"] = "below_bar_incomplete"
r["verification"]["payload_sha256"] = real_hash(r)   # re-pin: the record gained fetch_coverage
r["verification"]["signature_ref"]["payload_sha256"] = r["verification"]["payload_sha256"]
results.append(run("A1 fetch_coverage Solana silent null ACCEPT", r, "A1", expect_reject=False))

# A2: complete coverage (0 missing, 0 failed) -> ACCEPT
r = _signed()
r["scope"]["fetch_coverage"] = {"missing_records": 0, "failed_fetches": 0}
r["verification"]["payload_sha256"] = real_hash(r)
r["verification"]["signature_ref"]["payload_sha256"] = r["verification"]["payload_sha256"]
results.append(run("A2 fetch_coverage complete (0/0) ACCEPT", r, "A2", expect_reject=False))

# A3: a record WITHOUT fetch_coverage still ACCEPTS (optional)
r = _signed()
results.append(run("A3 no fetch_coverage ACCEPT (optional)", r, "A3", expect_reject=False))

# A4: verifier_absent honest + fetch_coverage honest together -> ACCEPT (independent fields)
r = _signed()
r["verification"]["signature_ref"].pop("verifier")
r["verification"]["verifier_absent"] = True
r["scope"]["fetch_coverage"] = {"missing_records": 0, "failed_fetches": 0}
r["verification"]["payload_sha256"] = real_hash(r)
r["verification"]["signature_ref"]["payload_sha256"] = r["verification"]["payload_sha256"]
results.append(run("A4 verifier_absent + fetch_coverage ACCEPT", r, "A4", expect_reject=False))

# ===== P1-1 regression (Hermes round-3): a FINAL record with a non-finite value must be
#       REJECTED cleanly, NEVER crash the checker (rule 18 fail-fast + rule 11d backstop).
#       NaN/Infinity anywhere makes rfc8785.dumps raise FloatDomainError; a checker that
#       crashes instead of rejecting turns "record invalid" into "tool error". =====
def run_no_crash(name, rec, label, note=""):
    import traceback
    sa = schema_ok(rec)   # schema may or may not reject NaN; the checker MUST not crash
    buf = io.StringIO()
    crashed = False
    try:
        with contextlib.redirect_stdout(buf):
            cok = ck.check(rec, label)
    except Exception:
        crashed = True
        cok = False
    good = (not crashed) and (not cok)   # no crash AND checker rejects (fail-closed)
    print("[%s] schema=%s checker=%s crash=%s expect=REJECT-no-crash => %s%s" % (
        name, "accept" if sa else "reject", "pass" if cok else "fail", "YES" if crashed else "no",
        "OK" if good else "!! P1-1 GAP", ("  " + note) if note else ""))
    return good

# V7: FINAL record + NaN in amount_cap_usd -> REJECT (no crash)
r = _signed()
r["scope"]["amount_cap_usd"] = float("nan")
results.append(run_no_crash("V7 FINAL record NaN amount_cap_usd REJECT (no crash)", r, "V7",
                            note="Hermes P1-1: NaN must fail-closed, not crash rfc8785"))

# V8: FINAL record + NaN in fetch_coverage.missing_records -> REJECT (no crash)
r = _signed()   # payload_sha256 is the honest hash of the signed record (no NaN yet)
r["scope"]["fetch_coverage"] = {"missing_records": float("nan"), "failed_fetches": 0}
# NOTE: do NOT recompute real_hash(r) here — r now carries NaN, and recomputing would crash
# the TEST (rfc8785.dumps) before the checker even runs. The point is the CHECKER must reject
# (rule 18 fail-fast) without crashing; the stale hash is fine because rule 18 fires first.
results.append(run_no_crash("V8 FINAL record NaN fetch_coverage REJECT (no crash)", r, "V8",
                            note="Hermes P1-1: NaN in the new field must fail-closed"))

# V9: FINAL record + Infinity in buckets.unclassified_share -> REJECT (no crash)
r0 = json.load(open("fixture_ecosystem.json", encoding="utf-8"))
r0["publisher"]["key_id"] = "nightshift-measure-1"
r0["verification"] = {"verify_endpoint": "https://x402.org/verify", "certifier_jwks": "https://x402.org/jwks"}
r0["scope"]["data_sha256"] = "b" * 64
r0["verification"]["payload_sha256"] = real_hash(r0)
r0["result"]["buckets"]["unclassified_share"] = float("inf")
results.append(run_no_crash("V9 FINAL record Infinity buckets REJECT (no crash)", r0, "V9",
                            note="Hermes P1-1: Infinity anywhere must fail-closed"))

# ===== rule 23a defense-in-depth (subagent round-3 P2): the checker run ALONE must reject a
#       verifier_absent that is not literally true (false / 'yes' / non-true) — it must not
#       silently pass a value it cannot interpret, even if the schema's const would catch it. =====
def run_checker_only(name, rec, expect_reject, note=""):
    # call ck.check() DIRECTLY, bypassing schema validation — a standalone `python check_schema_v3.py`
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        cok = ck.check(rec, "checker-only")
    good = (not cok) if expect_reject else cok
    print("[%s] checker=%s expect=%s => %s%s" % (
        name, "pass" if cok else "fail", "REJECT" if expect_reject else "ACCEPT",
        "OK" if good else "!! GAP", ("  " + note) if note else ""))
    return good

# V10: checker alone (no schema) rejects verifier_absent=false (rule 23a)
r = _signed()
r["verification"]["verifier_absent"] = False
results.append(run_checker_only("V10 checker-only verifier_absent=false REJECT", r, True,
                                note="subagent P2: defense-in-depth, checker must not pass a non-true value"))

# V11: checker alone (no schema) rejects verifier_absent='yes' (rule 23a)
r = _signed()
r["verification"]["verifier_absent"] = "yes"
results.append(run_checker_only("V11 checker-only verifier_absent='yes' REJECT", r, True,
                                note="subagent P2: non-boolean value must fail-closed"))

# V12: checker alone (no schema) still ACCEPTS the honest verifier_absent=true (no signature_ref.verifier)
r = _signed()
r["verification"]["signature_ref"].pop("verifier")
r["verification"]["verifier_absent"] = True
results.append(run_checker_only("V12 checker-only verifier_absent=true honest ACCEPT", r, False,
                                note="rule 23a must not over-reject the honest true"))

print()
fails = sum(1 for x in results if not x)
print("V3343 NEW-FIELD TESTS: %d/%d PASS%s" % (len(results) - fails, len(results),
      "" if fails == 0 else "  <-- %d FAILED" % fails))
sys.exit(0 if fails == 0 else 1)
