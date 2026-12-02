# -*- coding: utf-8 -*-
"""Round-7 acceptance + boundary tests (third audit round, self red-team).

Ensures the new v3.3.3 rules do NOT over-reject an HONEST record. Every test here is a
record that SHOULD be accepted; a failure means the checker became too strict (a false
positive), which is as bad as an open gap.

Boundary cases that must still ACCEPT:
  B1. whole_series observed == distinct_outside_wallets (at the cap, honest)
  B2. returning_wallets == returning_payments (every returning wallet returned exactly once)
  B3. amount_cap_usd == 0.5 ($0.50, a 1e-6 multiple)
  B4. amount_cap_usd == 0.000001 (1 micro-USDC, the smallest unit)
  B5. one-day window (window_end = window_start + 1)
  B6. real key_id + full verification block (verify_endpoint + jwks + payload_sha256)
  B7. excluded_wallets omitted (no exclusions, honest)
  B8. ecosystem record with caveat headline (only identified asserted non-organic)

Run: python acceptance_round7.py
Exit 0 = all pass; 1 = a false positive (an honest record was rejected).
"""
import json, jsonschema, sys, io, contextlib, hashlib

def real_hash(rec):
    """sha256 of the canonical (RFC 8785 JCS) record EXCLUDING the verification block (Hermes M3)."""
    import rfc8785
    rec_excl = {k: vv for k, vv in rec.items() if k != "verification"}
    return hashlib.sha256(rfc8785.dumps(rec_excl)).hexdigest()   # rfc8785.dumps -> bytes

SCHEMA = "sales_integrity_schema_v3.3.5.json"
s = json.load(open(SCHEMA, encoding="utf-8"))
v = jsonschema.Draft202012Validator(s)
import check_schema_v3 as ck

def schema_ok(rec):
    try:
        return not list(v.iter_errors(rec))
    except (ValueError, TypeError):
        return False

def run(name, rec, label):
    sa = schema_ok(rec)
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        cok = ck.check(rec, label)
    accepted = sa and cok
    print("[%s] schema=%s checker=%s => %s" % (name, "accept" if sa else "reject",
          "pass" if cok else "fail", "OK" if accepted else "!! FALSE POSITIVE"))
    if not accepted:
        print(buf.getvalue())
    return accepted

f0 = json.load(open("fixture_ecosystem.json", encoding="utf-8"))
f1 = json.load(open("fixture_per_seller.json", encoding="utf-8"))

results = []

# B1. whole_series observed == distinct_outside_wallets (at the cap, honest)
r = json.loads(json.dumps(f1))
for tv in r["evidence"]["threshold_verdicts"]:
    if tv["window"] == "whole_series":
        tv["observed"] = r["evidence"]["counts"]["distinct_outside_wallets"]  # 37 == 37
results.append(run("B1 whole_series observed == distinct wallets (boundary)", r, "B1"))

# B2. returning_wallets == distinct_outside_wallets (every wallet returned; honest boundary)
r = json.loads(json.dumps(f1))
c = r["evidence"]["counts"]
c["returning_wallets"] = c["distinct_outside_wallets"]  # 37 == 37 (all wallets returned)
r["evidence"]["returning_wallet_share_by_wallets"] = 1.0
results.append(run("B2 returning_wallets == distinct wallets (boundary)", r, "B2"))

# B3/B4. amount cap $0.50 and 1 micro-USDC (both 1e-6 multiples)
r = json.loads(json.dumps(f1))
r["scope"]["amount_cap_usd"] = 0.5
results.append(run("B3 amount_cap_usd = 0.5 ($0.50)", r, "B3"))
r = json.loads(json.dumps(f1))
r["scope"]["amount_cap_usd"] = 0.000001
results.append(run("B4 amount_cap_usd = 1e-6 (1 micro-USDC)", r, "B4"))

# B5. one-day window
r = json.loads(json.dumps(f1))
r["scope"]["window_start"] = "2026-11-18"
r["scope"]["window_end"] = "2026-11-19"
results.append(run("B5 one-day window (end = start + 1)", r, "B5"))

# B6. real key_id + full verification block + pinned source (all four profile requirements)
r = json.loads(json.dumps(f1))
r["publisher"]["key_id"] = "edge-signals-2026-11-27"
r["verification"] = {
    "verify_endpoint": "https://x402.org/verify",
    "certifier_jwks": "https://x402.org/jwks",
}
r["scope"]["data_sha256"] = "b" * 64   # a FINAL record must pin the source too (Hermes NEW-2)
r["verification"]["payload_sha256"] = real_hash(r)   # pinned bytes (Hermes M3)
results.append(run("B6 real key_id + full verification + pinned source (accept)", r, "B6"))

# B7. excluded_wallets omitted (no exclusions, honest)
r = json.loads(json.dumps(f1))
r["evidence"].pop("excluded_wallets", None)
results.append(run("B7 excluded_wallets omitted (accept)", r, "B7"))

# B8. ecosystem record (f0) — the honest ecosystem example
results.append(run("B8 ecosystem record (f0)", f0, "B8"))

# B9. v3.3.4 signature_ref — an honest signed record with verifier pinned to impl@version ACCEPTS
r = json.loads(json.dumps(f1))
r["publisher"]["key_id"] = "nightshift-measure-1"
r["verification"] = {
    "verify_endpoint": "https://nightshift-agent.solaris-organization.workers.dev/verify/evidence/x",
    "certifier_jwks": "https://nightshift-agent.solaris-organization.workers.dev/certifier/jwks.json",
    "signature_ref": {
        "kid": "nightshift-measure-1",
        "alg": "Ed25519",
        "verifier": {"impl": "@noble/curves", "version": "2.4.0"},
    },
}
r["scope"]["data_sha256"] = "b" * 64
r["verification"]["payload_sha256"] = real_hash(r)          # pinned bytes (Hermes M3)
r["verification"]["signature_ref"]["payload_sha256"] = r["verification"]["payload_sha256"]
results.append(run("B9 signature_ref with verifier impl@version (accept)", r, "B9"))

# B10. signature_ref without verifier — verifier is optional, so this honest record ACCEPTS
r = json.loads(json.dumps(f1))
r["publisher"]["key_id"] = "nightshift-measure-1"
r["verification"] = {
    "verify_endpoint": "https://nightshift-agent.solaris-organization.workers.dev/verify/evidence/x",
    "certifier_jwks": "https://nightshift-agent.solaris-organization.workers.dev/certifier/jwks.json",
    "signature_ref": {"kid": "nightshift-measure-1", "alg": "Ed25519"},
}
r["scope"]["data_sha256"] = "b" * 64
r["verification"]["payload_sha256"] = real_hash(r)
r["verification"]["signature_ref"]["payload_sha256"] = r["verification"]["payload_sha256"]
results.append(run("B10 signature_ref without verifier (accept)", r, "B10"))

# B11-B13. v3.3.4.1 M1 fix: $0.10 / $0.33 / $1.999999 are whole micro-USDC (honest caps that
#         jsonschema's float multipleOf 1e-6 wrongly rejected). The schema dropped the float
#         multipleOf; the checker enforces the exact integer multiple with Decimal -> ACCEPT.
for name, cap in (("B11", 0.10), ("B12", 0.33), ("B13", 1.999999)):
    r = json.loads(json.dumps(f1))
    r["scope"]["amount_cap_usd"] = cap
    results.append(run("%s amount_cap_usd %s (whole micro-USDC, accept)" % (name, cap), r, name))

print()
fails = sum(1 for x in results if not x)
print("ACCEPTANCE round-7: %d/%d PASS%s" % (len(results) - fails, len(results),
      "" if fails == 0 else "  <-- %d FALSE POSITIVES" % fails))
sys.exit(0 if fails == 0 else 1)
