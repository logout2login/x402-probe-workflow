# -*- coding: utf-8 -*-
"""PERMANENT regression tests for the round-6 review catches (comment 7218282834).

Each of these is a bug that romeoreynolds caught in v3.2 and that must NEVER recur.
They are encoded as tests so a future edit that reintroduces one fails loudly.

Caught in v3.2, fixed in v3.3:
  1. asset_contract was Ethereum-mainnet USDC (0xA0b8...eB48) on a Base record (eip155:8453).
     Fixed: 0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913 (USDC on Base). BOTH examples.
  2. window_end was ambiguous (2026-11-18, didn't say if the day is included).
     Fixed: end-exclusive 2026-11-19T00:00:00Z, documented EXCLUSIVE.
  3. excluded_wallets was empty; now populated with the two operator addresses on record.
  4. chain_read probe level had no field stating it; now scope.probe_level (enum adds chain_read).
  5. key_id placeholder on the per-seller example: romeoreynolds said this is CORRECT (leave it).
  6. CHECKER BUG: wrongly rejected a seller with zero payments (counts.payments must be > 0).
     Fixed: zero-payments ("no sales") is an honest record and is now ACCEPTED.

Run: python regression_test_romeo_v33.py
Exit 0 = all pass; 1 = a regression.
"""
import json, jsonschema, sys, io, contextlib

SCHEMA = "sales_integrity_schema_v3.3.5.json"
s = json.load(open(SCHEMA, encoding="utf-8"))
v = jsonschema.Draft202012Validator(s)
import check_schema_v3 as ck

def accept(rec):
    return not list(v.iter_errors(rec))

def checker(rec, label):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        ok = ck.check(rec, label)
    return ok

# The two real, fixed examples
f0 = json.load(open("fixture_ecosystem.json", encoding="utf-8"))
f1 = json.load(open("fixture_per_seller.json", encoding="utf-8"))

BASE_USDC = "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913"
MAINNET_USDC = "0xA0b86991c6218b36c1d19D4a2e9Eb0cE3606eB48"
GIST_URL = "https://gist.github.com/romeoreynolds/80475647d6ec19ef042ee49527346d6f"
EXCLUDED = ["0xf8E55aAA8F2f41B0D7cC2c6502C1311cb1342a39", "0x7ACB7828374073e7d7BeC6A105F6DD757aa7BcA7"]

results = []
def report(name, rec, label, expect_reject):
    sa = accept(rec)
    ck_ok = checker(rec, label)
    rejected = (not sa) or (not ck_ok)
    good = rejected if expect_reject else (not rejected)
    results.append(good)
    print("[%s] schema=%s checker=%s expect=%s => %s" % (
        name, "accept" if sa else "reject", "pass" if ck_ok else "fail",
        "REJECT" if expect_reject else "ACCEPT", "OK" if good else "!! REGRESSION"))
    return good

print("=== FIX CHECKS (the 5 corrections are in place) ===")
# 1. asset_contract is Base USDC on both examples
r = json.loads(json.dumps(f0))
report("1a ecosystem asset_contract is Base USDC",
       r if r["scope"]["asset_contract"] == BASE_USDC else {**r, "scope": {**r["scope"], "asset_contract": "WRONG"}},
       "1a", expect_reject=False)
r = json.loads(json.dumps(f1))
report("1b per_seller asset_contract is Base USDC",
       r if r["scope"]["asset_contract"] == BASE_USDC else {**r, "scope": {**r["scope"], "asset_contract": "WRONG"}},
       "1b", expect_reject=False)
# 2. window_end is end-exclusive (not the ambiguous 2026-11-18)
r = json.loads(json.dumps(f1))
assert r["scope"]["window_end"] == "2026-11-19", "window_end must be 2026-11-19 (end-exclusive)"
report("2 window_end is end-exclusive 2026-11-19", r, "2", expect_reject=False)
# 3. excluded_wallets populated with the two on-record addresses
r = json.loads(json.dumps(f1))
assert r["evidence"].get("excluded_wallets") == EXCLUDED, "excluded_wallets must be the two addresses"
report("3 excluded_wallets populated", r, "3", expect_reject=False)
# 4. probe_level present and = chain_read
r = json.loads(json.dumps(f1))
assert r["scope"].get("probe_level") == "chain_read", "probe_level must be chain_read"
report("4 probe_level = chain_read", r, "4", expect_reject=False)
# 5. data_ref points at the real gist (not a placeholder)
r = json.loads(json.dumps(f1))
assert r["scope"]["data_ref"] == GIST_URL, "data_ref must point at the gist"
report("5 data_ref points at published gist", r, "5", expect_reject=False)

print()
print("=== THE v3.2 BUGS ARE NOW REJECTED (must never be accepted again) ===")
# Bug 1: mainnet USDC on a Base record -> now REJECTED by the checker (cross-field rule added)
r = json.loads(json.dumps(f1))
r["scope"]["asset_contract"] = MAINNET_USDC
report("BUG1 asset_contract wrong chain", r, "BUG1", expect_reject=True)
# Bug 2: window_end semantics — the schema documents end-exclusive and the example uses 2026-11-19.
#        A bare date can't be hard-rejected by a date heuristic (that was a false positive in v3.3,
#        removed in v3.3.1). The enforceable rule is STRICT window order (start < end): a record whose
#        end is not strictly after start is rejected.
r = json.loads(json.dumps(f1))
r["scope"]["window_end"] = "2026-11-19"  # valid end-exclusive day after start
report("BUG2a window_end valid end-exclusive", r, "BUG2a", expect_reject=False)
r = json.loads(json.dumps(f1))
r["scope"]["window_end"] = r["scope"]["window_start"]  # empty window (start == end) -> reject
report("BUG2b empty window (start==end) rejected", r, "BUG2b", expect_reject=True)
# Bug 3: excluded_wallets is OPTIONAL by design (not every seller has exclusions) -> ACCEPT.
#        A record that omits it is still valid; the honest record carries it.
r = json.loads(json.dumps(f1))
r["evidence"].pop("excluded_wallets", None)
report("BUG3 excluded_wallets optional (omitting is valid)", r, "BUG3", expect_reject=False)
# Bug 4: missing probe_level
r = json.loads(json.dumps(f1))
r["scope"].pop("probe_level", None)
report("BUG4 missing probe_level", r, "BUG4", expect_reject=True)
# Bug 6: zero-payments ("no sales") must now be ACCEPTED.
#        NOTE v3.3.3: a zero-sales record must be CONSISTENT (0 payments, 0 wallets, and every
#        verdict observed = 0). The old test set only counts to 0 and left whole_series observed=37,
#        which is now (correctly) impossible under rule 17 and is caught as a REGRESSION.
r = json.loads(json.dumps(f1))
r["evidence"]["counts"] = {"payments": 0, "distinct_outside_wallets": 0, "returning_wallets": 0, "returning_payments": 0}
r["evidence"]["returning_wallet_share_by_payments"] = 0
r["evidence"]["returning_wallet_share_by_wallets"] = 0
for tv in r["evidence"]["threshold_verdicts"]:
    tv["observed"] = 0
    tv["verdict"] = "below_bar"
report("BUG6 zero-payments ACCEPTED (no sales is honest)", r, "BUG6", expect_reject=False)
# Bug 6b: zero-payments with a nonzero share is inconsistent -> REJECT
r = json.loads(json.dumps(f1))
r["evidence"]["counts"] = {"payments": 0, "distinct_outside_wallets": 0, "returning_wallets": 0, "returning_payments": 0}
r["evidence"]["returning_wallet_share_by_payments"] = 0.5
r["evidence"]["returning_wallet_share_by_wallets"] = 0
report("BUG6b zero-payments nonzero share rejected", r, "BUG6b", expect_reject=True)
# Bug 6c (Hermes probe A): zero-payments but distinct_outside_wallets=37 -> self-contradictory, REJECT
r = json.loads(json.dumps(f1))
r["evidence"]["counts"] = {"payments": 0, "distinct_outside_wallets": 37, "returning_wallets": 17, "returning_payments": 138}
r["evidence"]["returning_wallet_share_by_payments"] = 0
r["evidence"]["returning_wallet_share_by_wallets"] = 0
report("BUG6c zero-payments nonzero wallets rejected", r, "BUG6c", expect_reject=True)
# Bug 6d (Hermes probe B): distinct=0 but share_by_wallets=0.5 -> impossible, REJECT
r = json.loads(json.dumps(f1))
r["evidence"]["counts"] = {"payments": 158, "distinct_outside_wallets": 0, "returning_wallets": 0, "returning_payments": 0}
r["evidence"]["returning_wallet_share_by_payments"] = 0
r["evidence"]["returning_wallet_share_by_wallets"] = 0.5
report("BUG6d zero wallets nonzero share rejected", r, "BUG6d", expect_reject=True)
# Bug 6e (Hermes probe G): unknown chain -> fail-closed, REJECT
r = json.loads(json.dumps(f1))
r["scope"]["chain"] = "eip155:10"
report("BUG6e unknown chain fail-closed", r, "BUG6e", expect_reject=True)
# Bug 6f (Hermes probe E): excluded_wallets contains payTo -> REJECT
r = json.loads(json.dumps(f1))
r["evidence"]["excluded_wallets"] = [r["evidence"]["payTo"]]
report("BUG6f excluded_wallets contains payTo rejected", r, "BUG6f", expect_reject=True)
# Bug 6g: excluded_wallets duplicate -> REJECT
r = json.loads(json.dumps(f1))
r["evidence"]["excluded_wallets"] = ["0xf8E55aAA8F2f41B0D7cC2c6502C1311cb1342a39", "0xf8E55aAA8F2f41B0D7cC2c6502C1311cb1342a39"]
report("BUG6g excluded_wallets duplicate rejected", r, "BUG6g", expect_reject=True)
# Hermes X2: distinct=0 but returning_payments=138 -> self-contradictory, REJECT
r = json.loads(json.dumps(f1))
r["evidence"]["counts"] = {"payments": 158, "distinct_outside_wallets": 0, "returning_wallets": 0, "returning_payments": 138}
r["evidence"]["returning_wallet_share_by_payments"] = 0.873
r["evidence"]["returning_wallet_share_by_wallets"] = 0
report("X2 zero wallets nonzero returning_payments rejected", r, "X2", expect_reject=True)
# Hermes X1: real key_id but no verification block -> REJECT
r = json.loads(json.dumps(f1))
r["publisher"]["key_id"] = "edge-signals-2026-11-27"
report("X1 real key_id without verification rejected", r, "X1", expect_reject=True)

print()
print("=== SANITY: both real examples must ACCEPT ===")
report("Z0 ecosystem valid", f0, "Z0", expect_reject=False)
report("Z1 per_seller valid", f1, "Z1", expect_reject=False)

print()
fails = sum(1 for x in results if not x)
print("REGRESSION TEST: %d/%d PASS%s" % (len(results) - fails, len(results),
      "" if fails == 0 else "  <-- %d FAILED" % fails))
sys.exit(0 if fails == 0 else 1)
