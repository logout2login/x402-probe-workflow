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
import json, jsonschema, sys, io, contextlib, math

SCHEMA = "x402_sales_integrity_schema_v33.json"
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

f0 = json.load(open("fixture_v33_0.json", encoding="utf-8"))
f1 = json.load(open("fixture_v33_1.json", encoding="utf-8"))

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
r["verification"] = {"verify_endpoint": "https://x402.org/verify", "certifier_jwks": "https://x402.org/jwks",
                     "payload_sha256": "a" * 64}
r["scope"]["data_sha256"] = "b" * 64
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
# A NON-editable host (a permanent URL) without hash must still be allowed (not over-strict)
r = json.loads(json.dumps(f1))
r["publisher"]["key_id"] = "edge-signals-2026-11-27"
r["verification"] = {"verify_endpoint": "https://x402.org/verify", "certifier_jwks": "https://x402.org/jwks",
                     "payload_sha256": "a" * 64}
r["scope"]["data_ref"] = "https://x402.org/payments/2026-11.json"
results.append(run("RB1-x non-editable host no hash ACCEPTED (not over-strict)", r, "RB1-x", expect_reject=False))

# ===== Hermes R-BYPASS-2 (round-3): rule 13 must cover paid_call/permissioned =====
for _pl in ("paid_call", "permissioned"):
    r = json.loads(json.dumps(f1))
    r["scope"]["probe_level"] = _pl
    r["not_measured"]["delivery"] = True   # chain-only read cannot measure delivery
    results.append(run("RB2 %s + delivery=true REJECTED" % _pl, r, "RB2-" + _pl, expect_reject=True))
# and with delivery=false they are accepted (no false positive)
r = json.loads(json.dumps(f1))
r["scope"]["probe_level"] = "paid_call"
r["not_measured"]["delivery"] = False
results.append(run("RB2b paid_call + delivery=false ACCEPTED", r, "RB2b", expect_reject=False))

print()
fails = sum(1 for x in results if not x)
print("ADVERSARIAL round-7: %d/%d PASS%s" % (len(results) - fails, len(results),
      "" if fails == 0 else "  <-- %d FAILED" % fails))
sys.exit(0 if fails == 0 else 1)
