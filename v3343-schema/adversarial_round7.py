# -*- coding: utf-8 -*-
"""Adversarial tests for the round-7 review (romeoreynolds, comment 725xxxxx / gist 11-28).

Covers every gap romeoreynolds flagged in v3.3.2, plus the post-vs-schema mismatches and the
new problems. Each is a NEGATIVE test: the checker/schema must REJECT a record that asserts an
impossible or unverifiable figure.

The 7 unclosed gaps:
  A. a verdict left out for a threshold the method defines
  B. whole_series observed exceeding the distinct-wallet count
  C. returning_wallets exceeding returning_payments
  D. NaN as a bucket value (a number that is not finite)
  E. a crawler share with no reference to the crawler list
  F. verification block with no payload_sha256
  G. a real key_id that needs the block but the block still needs no hash

The 3 post-vs-schema mismatches:
  1. decimals:6 on the amount cap (USDC 6 decimals, multipleOf 1e-6)
  2. an excluded wallet that is not a real in-scope payer (zero address caught here;
     full validity needs the data, which is what data_ref+data_sha256 are for)
  3. a chain-derived record declaring probe_level=listing (the field is required, the
     VALUE is now also enforced)

The new problems:
  n1. delivery:true on a chain-only (chain_read) record
  n3. placeholder key_id "[to-be-published]x" treated as a placeholder (exact match now)
  n4. window date 2026-02-31 accepted because format checking was off (real-date check now)
  n5. data_ref on an editable host with no data_sha256 -> WARN (not fail) — pinning is
      required for a FINAL record; a draft may point at a not-yet-final source.

Run: python adversarial_round7.py
Exit 0 = all pass; 1 = a gap still open.
"""
import json, jsonschema, sys, io, contextlib, math, hashlib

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
        # a non-finite number under multipleOf (NaN with a multipleOf keyword) crashes the
        # validator; treat that as a schema REJECT (fail-closed) rather than a pass.
        return False

def checker_ok(rec, label):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        ok = ck.check(rec, label)
    return ok, buf.getvalue()

def run(name, rec, label, expect_reject, note=""):
    sa = schema_ok(rec)
    cok, _ = checker_ok(rec, label)
    rejected = (not sa) or (not cok)
    good = rejected if expect_reject else (not rejected)
    print("[%s] schema=%s checker=%s expect=%s => %s%s" % (
        name, "accept" if sa else "reject", "pass" if cok else "fail",
        "REJECT" if expect_reject else "ACCEPT", "OK" if good else "!! GAP OPEN", ("  " + note) if note else ""))
    return good

f0 = json.load(open("fixture_ecosystem.json", encoding="utf-8"))
f1 = json.load(open("fixture_per_seller.json", encoding="utf-8"))

results = []

# ===== Gap A: a method threshold with no corresponding verdict =====
r = json.loads(json.dumps(f1))
r["evidence"]["threshold_verdicts"] = r["evidence"]["threshold_verdicts"][:1]  # drop the series verdict
results.append(run("GA missing verdict for defined threshold", r, "GA", expect_reject=True,
                   note="method defines small_seller_20_wallet_bar_series but evidence omits it"))

# ===== Gap B: whole_series observed exceeding distinct wallets =====
r = json.loads(json.dumps(f1))
for tv in r["evidence"]["threshold_verdicts"]:
    if tv["window"] == "whole_series":
        tv["observed"] = 99  # distinct_outside_wallets is 37
results.append(run("GB whole_series observed 99 > 37 wallets", r, "GB", expect_reject=True))

# ===== Gap C: returning_wallets exceeding returning_payments =====
r = json.loads(json.dumps(f1))
r["evidence"]["counts"]["returning_wallets"] = 37
r["evidence"]["counts"]["returning_payments"] = 10
r["evidence"]["returning_wallet_share_by_wallets"] = 1.0   # 37/37
r["evidence"]["returning_wallet_share_by_payments"] = 10/158
results.append(run("GC 37 returning wallets > 10 returning payments", r, "GC", expect_reject=True))
# ===== rule 21 (third audit find): returning_wallets exceeding distinct_outside_wallets =====
r = json.loads(json.dumps(f1))
r["evidence"]["counts"]["returning_wallets"] = 50   # > 37 distinct
r["evidence"]["counts"]["returning_payments"] = 138
r["evidence"]["returning_wallet_share_by_wallets"] = 50/37   # > 1, also schema-rejected
results.append(run("GC2 50 returning wallets > 37 distinct wallets", r, "GC2", expect_reject=True))

# ===== Gap D: NaN as a bucket value =====
r = json.loads(json.dumps(f0))
r["result"]["buckets"]["unclassified_share"] = float("nan")
results.append(run("GD NaN as a bucket value", r, "GD", expect_reject=True,
                   note="NaN is a JSON number but not finite; schema accepts, checker must reject"))
r = json.loads(json.dumps(f0))
r["result"]["buckets"]["unclassified_share"] = float("inf")
results.append(run("GD2 Infinity as a bucket value", r, "GD2", expect_reject=True))
r = json.loads(json.dumps(f1))
r["scope"]["amount_cap_usd"] = float("nan")
results.append(run("GD3 NaN amount_cap_usd", r, "GD3", expect_reject=True))
r = json.loads(json.dumps(f1))
for tv in r["evidence"]["threshold_verdicts"]:
    tv["observed"] = float("nan")
results.append(run("GD4 NaN threshold observed", r, "GD4", expect_reject=True))

# ===== Gap E: crawler share with no reference to the crawler list =====
r = json.loads(json.dumps(f1))
r["evidence"]["crawler_payer_share_by_payments"] = 0.42
r["method"].pop("crawler_spec", None)   # no mark rule / population / recompute
results.append(run("GE crawler share without crawler_spec", r, "GE", expect_reject=True))
r = json.loads(json.dumps(f1))
r["evidence"]["crawler_payer_share_by_payers"] = 0.1
r["method"]["crawler_spec"].pop("population_ref", None)
results.append(run("GE2 crawler share with incomplete crawler_spec", r, "GE2", expect_reject=True))

# ===== Gap F: verification block with no payload_sha256 =====
r = json.loads(json.dumps(f1))
r["verification"] = {"verify_endpoint": "https://x402.org/verify", "certifier_jwks": "https://x402.org/jwks"}
results.append(run("GF verification block without payload_sha256", r, "GF", expect_reject=True))

# ===== Gap G: real key_id but verification block with no hash =====
r = json.loads(json.dumps(f1))
r["publisher"]["key_id"] = "edge-signals-2026-11-27"
r["verification"] = {"verify_endpoint": "https://x402.org/verify", "certifier_jwks": "https://x402.org/jwks"}
results.append(run("GG real key_id but block has no hash", r, "GG", expect_reject=True))

# ===== post-vs-schema 1: amount cap decimals (multipleOf 1e-6) =====
r = json.loads(json.dumps(f1))
r["scope"]["amount_cap_usd"] = 0.1234567   # not a 1e-6 multiple
results.append(run("P1 cap not a 1e-6 multiple (7 decimals)", r, "P1", expect_reject=True))
r = json.loads(json.dumps(f1))
r["scope"]["amount_cap_usd"] = 1.0   # $1 IS a valid USDC amount
results.append(run("P1b cap $1 is a valid USDC multiple", r, "P1b", expect_reject=False))

# ===== post-vs-schema 2: excluded wallet not a real payer (zero address) =====
r = json.loads(json.dumps(f1))
r["evidence"]["excluded_wallets"] = ["0x0000000000000000000000000000000000000000"]
results.append(run("P2 zero address in excluded_wallets", r, "P2", expect_reject=True))

# ===== post-vs-schema 3: chain-derived record declaring a non-chain-reading probe =====
r = json.loads(json.dumps(f1))
r["scope"]["probe_level"] = "listing"
results.append(run("P3 chain-derived record says listing", r, "P3", expect_reject=True,
                   note="listing does not read on-chain payment volume"))
r = json.loads(json.dumps(f1))
r["scope"]["probe_level"] = "unpaid_request"
results.append(run("P3b chain-derived record says unpaid_request", r, "P3b", expect_reject=True,
                   note="unpaid_request does not read on-chain payment volume"))

# ===== new problem n1: delivery=true on chain-only record =====
r = json.loads(json.dumps(f1))
r["not_measured"]["delivery"] = True
results.append(run("N1 delivery=true on chain_read record", r, "N1", expect_reject=True))

# ===== new problem n3: placeholder prefix match =====
r = json.loads(json.dumps(f1))
r["publisher"]["key_id"] = "[to-be-published]x"
results.append(run("N3 key_id '[to-be-published]x' treated as placeholder", r, "N3", expect_reject=True,
                   note="exact-match now: this is a real-looking key with no verification -> reject"))

# ===== new problem n4: non-date window accepted by format-blind validator =====
r = json.loads(json.dumps(f1))
r["scope"]["window_start"] = "2026-02-31"
results.append(run("N4 window_start 2026-02-31 (not a real date)", r, "N4", expect_reject=True))

# ===== new problem n5: data_ref editable host no hash -> WARN (not fail) for a DRAFT =====
r = json.loads(json.dumps(f1))
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    ok = ck.check(r, "N5")
results.append(run("N5 gist data_ref no data_sha256 (draft warn only)", r, "N5", expect_reject=False,
                   note="WARN emitted: %s" % ("yes" if "WARN" in buf.getvalue() else "NO!!")))
# A pinned data_ref is accepted and quiet
r = json.loads(json.dumps(f1))
r["scope"]["data_sha256"] = "a" * 64
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    ok = ck.check(r, "N5b")
results.append(run("N5b pinned data_ref quiet", r, "N5b", expect_reject=False))

# ===== Hermes NEW-2 (BLOCKER): a FINAL record at an editable host with no hash MUST FAIL =====
r = json.loads(json.dumps(f1))
r["publisher"]["key_id"] = "edge-signals-2026-11-27"   # real key -> FINAL
r["verification"] = {"verify_endpoint": "https://x402.org/verify", "certifier_jwks": "https://x402.org/jwks",
                     "payload_sha256": "a" * 64}
results.append(run("H2 final record gist no data_sha256 FAILS", r, "H2", expect_reject=True,
                   note="profile req 2 (pinned bytes) applies to a FINAL record; WARN alone is not enough"))
# Final record WITH data_sha256 is accepted
r = json.loads(json.dumps(f1))
r["publisher"]["key_id"] = "edge-signals-2026-11-27"
r["verification"] = {"verify_endpoint": "https://x402.org/verify", "certifier_jwks": "https://x402.org/jwks"}
r["scope"]["data_sha256"] = "b" * 64
r["verification"]["payload_sha256"] = real_hash(r)
results.append(run("H2b final record with data_sha256 ACCEPTED", r, "H2b", expect_reject=False))

# ===== Hermes NEW-3: NaN hidden in classifier.params (free-form object) =====
r = json.loads(json.dumps(f1))
r["method"]["thresholds"][0]["classifier"]["params"] = {"threshold_nan": float("nan")}
results.append(run("H3 NaN in classifier.params REJECTED", r, "H3", expect_reject=True,
                   note="recursive finite walk must catch it"))

# ===== Hermes NEW-4: per_day observed exceeding distinct_outside_wallets =====
r = json.loads(json.dumps(f1))
for tv in r["evidence"]["threshold_verdicts"]:
    if tv["window"] == "per_day":
        tv["observed"] = 99   # > 37 distinct
        tv["verdict"] = "above_bar"   # honest label, but the figure is impossible
results.append(run("H4 per_day observed 99 > 37 wallets REJECTED", r, "H4", expect_reject=True,
                   note="a single day's distinct set is a subset of the window's"))

# ===== Hermes NEW-1: paid_call / permissioned chain reads are LEGITIMATE (must ACCEPT) =====
r = json.loads(json.dumps(f1))
r["scope"]["probe_level"] = "paid_call"
results.append(run("H1 paid_call chain read ACCEPTED", r, "H1", expect_reject=False))
r = json.loads(json.dumps(f1))
r["scope"]["probe_level"] = "permissioned"
results.append(run("H1b permissioned chain read ACCEPTED", r, "H1b", expect_reject=False))
# listing / unpaid_request still rejected (cannot read on-chain volume)
r = json.loads(json.dumps(f1))
r["scope"]["probe_level"] = "listing"
results.append(run("H1c listing still REJECTED", r, "H1c", expect_reject=True))
r = json.loads(json.dumps(f1))
r["scope"]["probe_level"] = "unpaid_request"
results.append(run("H1d unpaid_request still REJECTED", r, "H1d", expect_reject=True))

# ===== Hermes R-BYPASS-1 (round-3): URL normalization bypasses of rule 11b =====
# A FINAL record at an editable host with NO data_sha256 must FAIL even when the host string is
# not the plain "gist.github.com". Each variant below resolves to the same editable gist (DNS
# verified for the trailing-dot case) but was missed by a non-normalizing hostname match.
for _i, _dr in enumerate([
    "https://gist.github.com/80475647d6ec19ef042ee49527346d6f",
    "https://gist.github.com./80475647d6ec19ef042ee49527346d6f",   # trailing dot, same IP
    "https://gist.github.com\\80475647d6ec19ef042ee49527346d6f",   # backslash as path sep
    "gist.github.com/80475647d6ec19ef042ee49527346d6f",            # no scheme
    "https:////gist.github.com/80475647d6ec19ef042ee49527346d6f",  # extra slashes
    "https://gist.github.com /80475647d6ec19ef042ee49527346d6f",   # embedded space
]):
    r = json.loads(json.dumps(f1))
    r["publisher"]["key_id"] = "edge-signals-2026-11-27"   # FINAL
    r["verification"] = {"verify_endpoint": "https://x402.org/verify", "certifier_jwks": "https://x402.org/jwks",
                         "payload_sha256": "a" * 64}
    r["scope"]["data_ref"] = _dr
    results.append(run("RB1-%d final record at normalized gist (%s) FAILS" % (_i, _dr[:40]), r, "RB1-%d" % _i,
                       expect_reject=True))
# v3.3.5 (romeoreynolds 2026-12-02): a FINAL record (real key_id) MUST carry data_sha256
# whatever the host — a host list can never be complete (gist.githubusercontent.com and
# raw.githubusercontent.com///main/... are both editable and both passed v3.3.4.3).
# So a FINAL record at a NON-editable host with NO data_sha256 now FAILS too (was RB1-x
# "not over-strict" in v3.3.4.3; the semantics changed to unconditional pinning).
r = json.loads(json.dumps(f1))
r["publisher"]["key_id"] = "edge-signals-2026-11-27"
r["verification"] = {"verify_endpoint": "https://x402.org/verify", "certifier_jwks": "https://x402.org/jwks"}
r["scope"]["data_ref"] = "https://x402.org/payments/2026-11.json"
r["verification"]["payload_sha256"] = real_hash(r)
results.append(run("RB1-x FINAL record at non-editable host no hash FAILS (v3.3.5 unconditional pin)", r, "RB1-x", expect_reject=True))

# ===== v3.3.5 finding 2 (romeoreynolds 2026-12-02): editable raw/gist.githubusercontent =====
# These two hosts were NOT in the v3.3.4.3 editable_hosts list, so a FINAL record pointing at
# them with no data_sha256 PASSED. The v3.3.5 unconditional-pin rule closes them.
for _i, _dr in enumerate([
    "https://gist.githubusercontent.com/romeoreynolds/80475647d6ec19ef042ee49527346d6f/raw/abc.json",
    "https://raw.githubusercontent.com/logout2login/x402-probe-workflow/main/v3343-schema/schema.json",
]):
    r = json.loads(json.dumps(f1))
    r["publisher"]["key_id"] = "edge-signals-2026-11-27"   # FINAL
    r["verification"] = {"verify_endpoint": "https://x402.org/verify", "certifier_jwks": "https://x402.org/jwks",
                         "payload_sha256": "a" * 64}
    r["scope"]["data_ref"] = _dr
    results.append(run("F2-%d FINAL record at %s no hash FAILS" % (_i, _dr.split("/")[2]), r, "F2-%d" % _i,
                       expect_reject=True))

# ===== Hermes R-BYPASS-2 (round-3): rule 13 must cover paid_call/permissioned =====
# v3.3.5 (romeoreynolds 2026-12-02): rule 13 is LIMITED to chain_read. A paid_call or
# permissioned record CAN measure delivery directly (paidfor.dev's non_delivery on 25,011
# paid x402 calls; a seller's own logs) — so delivery=true is now ACCEPTED for them (was
# RB2 "REJECTED" in v3.3.4.3; that rule was over-strict).
for _pl in ("paid_call", "permissioned"):
    r = json.loads(json.dumps(f1))
    r["scope"]["probe_level"] = _pl
    r["not_measured"]["delivery"] = True
    results.append(run("RB2 %s + delivery=true ACCEPTED (v3.3.5 rule 13 limited to chain_read)" % _pl, r, "RB2-" + _pl, expect_reject=False))
# and with delivery=false they are accepted (no false positive)
r = json.loads(json.dumps(f1))
r["scope"]["probe_level"] = "paid_call"
r["not_measured"]["delivery"] = False
results.append(run("RB2b paid_call + delivery=false ACCEPTED", r, "RB2b", expect_reject=False))

# ===== v3.3.4 signature_ref (round-8): every invalid form must be REJECTED =====
# A valid signature_ref needs: a verification block, a kid, a 64-hex payload_sha256 matching
# verification.payload_sha256, a known alg, and (if verifier given) impl@version pinned.
def _sigrec(verifier="full"):
    r = json.loads(json.dumps(f1))
    r["publisher"]["key_id"] = "nightshift-measure-1"
    sr = {"kid": "nightshift-measure-1", "alg": "Ed25519"}
    if verifier == "full":
        sr["verifier"] = {"impl": "@noble/curves", "version": "2.4.0"}
    elif verifier == "impl-only":
        sr["verifier"] = {"impl": "@noble/curves"}
    elif verifier == "version-only":
        sr["verifier"] = {"version": "2.4.0"}
    r["verification"] = {
        "verify_endpoint": "https://nightshift-agent.solaris-organization.workers.dev/verify/evidence/x",
        "certifier_jwks": "https://nightshift-agent.solaris-organization.workers.dev/certifier/jwks.json",
        "signature_ref": sr,
    }
    r["scope"]["data_sha256"] = "b" * 64
    r["verification"]["payload_sha256"] = real_hash(r)   # pinned bytes (Hermes M3)
    sr["payload_sha256"] = r["verification"]["payload_sha256"]
    return r

# SC1. signature_ref at the TOP level (not inside verification) — schema rejects it
#      (additionalProperties: false at the record root). signature_ref must live inside
#      verification; a bare one is malformed.
r = json.loads(json.dumps(f1))
r["publisher"]["key_id"] = "nightshift-measure-1"
r["verification"] = {"verify_endpoint": "https://x402.org/verify", "certifier_jwks": "https://x402.org/jwks",
                     "payload_sha256": "a" * 64}
r["signature_ref"] = {"kid": "k", "payload_sha256": "a" * 64, "alg": "Ed25519"}  # top-level, illegal
r["scope"]["data_sha256"] = "b" * 64
results.append(run("SC1 signature_ref at top level (not in verification)", r, "SC1",
                   expect_reject=True))

# SC2. signature_ref.payload_sha256 != verification.payload_sha256 (must pin the SAME bytes)
r = _sigrec()
r["verification"]["signature_ref"]["payload_sha256"] = "b" * 64   # differs from "a"*64
results.append(run("SC2 signature_ref payload_sha256 != verification payload_sha256", r, "SC2",
                   expect_reject=True))

# SC3. signature_ref with no kid (must be a non-empty key id)
r = _sigrec()
r["verification"]["signature_ref"].pop("kid")
results.append(run("SC3 signature_ref missing kid", r, "SC3", expect_reject=True))

# SC4. signature_ref with a bad alg
r = _sigrec()
r["verification"]["signature_ref"]["alg"] = "RSA1024"
results.append(run("SC4 signature_ref bad alg", r, "SC4", expect_reject=True))

# SC5. verifier pins impl but not version
r = _sigrec("impl-only")
results.append(run("SC5 verifier impl without version", r, "SC5", expect_reject=True))

# SC6. verifier pins version but not impl
r = _sigrec("version-only")
results.append(run("SC6 verifier version without impl", r, "SC6", expect_reject=True))

# SC7. signature_ref.payload_sha256 not 64 hex (a short hash)
r = _sigrec()
r["verification"]["signature_ref"]["payload_sha256"] = "a" * 63
results.append(run("SC7 signature_ref payload_sha256 short", r, "SC7", expect_reject=True))

# SC8. verifier impl+version present but empty strings
r = _sigrec()
r["verification"]["signature_ref"]["verifier"] = {"impl": "", "version": ""}
results.append(run("SC8 verifier empty impl/version", r, "SC8", expect_reject=True))

# SC9. A record with NO signature_ref but a real key still ACCEPTS (signature_ref is optional)
r = json.loads(json.dumps(f1))
r["publisher"]["key_id"] = "nightshift-measure-1"
r["verification"] = {"verify_endpoint": "https://x402.org/verify", "certifier_jwks": "https://x402.org/jwks"}
r["scope"]["data_sha256"] = "b" * 64
r["verification"]["payload_sha256"] = real_hash(r)
results.append(run("SC9 real key, no signature_ref ACCEPTED (optional)", r, "SC9", expect_reject=False))

# ===== v3.3.4.1 round-8 red-team fix verification (M1/M3/m5) =====
# M1: amount_cap_usd was a jsonschema float trap (multipleOf 1e-6 rejects $0.10/$0.33/$1.999999).
#     The schema dropped the float multipleOf; the checker enforces the exact micro-USDC multiple
#     with Decimal. $0.10 / $0.33 / $1.999999 are all whole micro-USDC -> ACCEPT (honest).
for name, cap in (("M1a", 0.1), ("M1b", 0.33), ("M1c", 1.999999)):
    r = json.loads(json.dumps(f1))
    r["scope"]["amount_cap_usd"] = cap
    results.append(run("%s amount_cap_usd %s (whole micro-USDC, ACCEPT)" % (name, cap), r, name,
                       expect_reject=False))
# M1d: 7-decimal cap is NOT a whole micro-USDC -> REJECT (checker rule 22)
r = json.loads(json.dumps(f1))
r["scope"]["amount_cap_usd"] = 0.1234567
results.append(run("M1d amount_cap_usd 0.1234567 (7 decimals, REJECT)", r, "M1d", expect_reject=True))

# M3: signature_ref.kid must reference the record's named key -> REJECT a fabricated/different kid
r = _sigrec()
r["verification"]["signature_ref"]["kid"] = "a-different-key-entirely"
results.append(run("M3 signature_ref.kid != publisher.key_id (REJECT)", r, "M3", expect_reject=True))
r = _sigrec()
r["verification"]["signature_ref"]["kid"] = "totally-fabricated-key-999"
results.append(run("M3b signature_ref.kid fabricated (REJECT)", r, "M3b", expect_reject=True))

# m3: signature_ref.kid cannot be the [to-be-published] placeholder (REJECT)
r = _sigrec()
r["verification"]["signature_ref"]["kid"] = "[to-be-published]"
results.append(run("m3 signature_ref.kid placeholder (REJECT)", r, "m3", expect_reject=True))

# m5: malformed types must not crash the checker -> REJECT (isinstance guards)
r = _sigrec()
r["verification"]["signature_ref"] = "string"   # not an object
results.append(run("m5a signature_ref as string (REJECT, no crash)", r, "m5a", expect_reject=True))
r = _sigrec()
r["verification"]["signature_ref"]["verifier"] = "string"   # not an object
results.append(run("m5b verifier as string (REJECT, no crash)", r, "m5b", expect_reject=True))
r = _sigrec()
r["verification"]["payload_sha256"] = 12345   # not a string
results.append(run("m5c verification.payload_sha256 as int (REJECT, no crash)", r, "m5c",
                   expect_reject=True))

# ===== Hermes round-8 M3/M4 (branch confusion + editable-host JWKS/verify endpoint) =====
# M3a: payload_sha256 is a PURE LIE ("f"*64, not the record's hash) -> REJECT (rule 11d recompute)
r = _sigrec()
r["verification"]["payload_sha256"] = "f" * 64
r["verification"]["signature_ref"]["payload_sha256"] = "f" * 64
results.append(run("HM3a payload_sha256 pure lie (REJECT, recompute)", r, "HM3a", expect_reject=True))
# M3b: payload_sha256 = sha256(JCS(record INCLUDING verification)) -> REJECT (branch confusion)
import hashlib as _h, rfc8785 as _jcs
r = _sigrec()
r["verification"].pop("payload_sha256")
r["verification"]["signature_ref"].pop("payload_sha256")
_branch_wrong = _h.sha256(_jcs.dumps(r)).hexdigest()   # includes the verification block
r["verification"]["payload_sha256"] = _branch_wrong
r["verification"]["signature_ref"]["payload_sha256"] = _branch_wrong
results.append(run("HM3b payload_sha256 wrong branch (INCLUDING verification) REJECT", r, "HM3b",
                   expect_reject=True))
# M3c: honest hash (EXCLUDING verification) ACCEPTS (the normative scope)
r = _sigrec()
results.append(run("HM3c payload_sha256 honest (EXCLUDING verification) ACCEPT", r, "HM3c",
                   expect_reject=False))
# M4a: certifier_jwks on an editable host (gist) -> REJECT (rule 11b2)
r = _sigrec()
r["verification"]["certifier_jwks"] = "https://gist.github.com/me/jwks.json"
results.append(run("HM4a certifier_jwks on editable gist (REJECT)", r, "HM4a", expect_reject=True))
# M4b: verify_endpoint on an editable host -> REJECT (rule 11b2)
r = _sigrec()
r["verification"]["verify_endpoint"] = "https://pastebin.com/xyz/verify"
results.append(run("HM4b verify_endpoint on editable pastebin (REJECT)", r, "HM4b", expect_reject=True))
# m2: EdDSA (RFC 8037 legacy alg) ACCEPTS alongside Ed25519
r = _sigrec()
r["verification"]["signature_ref"]["alg"] = "EdDSA"
results.append(run("hm2 EdDSA alg ACCEPT (legacy, RFC 8037)", r, "hm2", expect_reject=False))

# ===== v3.3.5 finding 3 (romeoreynolds 2026-12-02): fetch_coverage must touch the verdict =====
# A record reporting 6,082 missing records must NOT still pass with below_bar — the missing data
# could push the count over the bar, so the honest state is below_bar_incomplete (a stated lower
# bound, not a silent total).
r = json.loads(json.dumps(f1))
r["scope"]["fetch_coverage"] = {"missing_records": 6082, "failed_fetches": 0}
results.append(run("F3a missing_records=6082 + below_bar verdict REJECTED", r, "F3a", expect_reject=True))
# with the verdict honestly stated as below_bar_incomplete it ACCEPTS
r = json.loads(json.dumps(f1))
r["scope"]["fetch_coverage"] = {"missing_records": 6082, "failed_fetches": 0}
for _tv in r["evidence"]["threshold_verdicts"]:
    if _tv["verdict"] == "below_bar":
        _tv["verdict"] = "below_bar_incomplete"
results.append(run("F3b missing_records=6082 + below_bar_incomplete ACCEPTED", r, "F3b", expect_reject=False))
# below_bar_incomplete with a COMPLETE fetch (missing=0) is dishonest -> REJECT
r = json.loads(json.dumps(f1))
r["scope"]["fetch_coverage"] = {"missing_records": 0, "failed_fetches": 0}
for _tv in r["evidence"]["threshold_verdicts"]:
    if _tv["verdict"] == "below_bar":
        _tv["verdict"] = "below_bar_incomplete"
results.append(run("F3c missing_records=0 + below_bar_incomplete REJECTED (incomplete state needs missing>0)", r, "F3c", expect_reject=True))

# ===== v3.3.5 finding 4 (romeoreynolds 2026-12-02): Sepolia/Polygon USDC =====
# Base Sepolia and Polygon records with the RIGHT USDC address were wrongly rejected when the
# chain list was fixed at two. v3.3.5 grows the chain-to-USDC table; the fail-closed check stays.
r = json.loads(json.dumps(f1))
r["scope"]["chain"] = "eip155:84532"
r["scope"]["asset_contract"] = "0x036CbD53842c5426634e7929541eC2318f3dCF7e"
results.append(run("F4a Base Sepolia + correct USDC ACCEPTED", r, "F4a", expect_reject=False))
r = json.loads(json.dumps(f1))
r["scope"]["chain"] = "eip155:137"
r["scope"]["asset_contract"] = "0x3c499c542cEF5E3811e1192ce70d8cC03d5c3359"
results.append(run("F4b Polygon + correct USDC ACCEPTED", r, "F4b", expect_reject=False))
# a WRONG USDC address on a now-known chain is still rejected (fail-closed kept)
r = json.loads(json.dumps(f1))
r["scope"]["chain"] = "eip155:137"
r["scope"]["asset_contract"] = "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913"   # Base USDC on Polygon
results.append(run("F4c Polygon + WRONG USDC (Base address) REJECTED (fail-closed kept)", r, "F4c", expect_reject=True))

print()
fails = sum(1 for x in results if not x)
print("ADVERSARIAL round-7: %d/%d PASS%s" % (len(results) - fails, len(results),
      "" if fails == 0 else "  <-- %d FAILED" % fails))
sys.exit(0 if fails == 0 else 1)
