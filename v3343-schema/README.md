# x402 Sales Integrity Measurement — schema v3.3.5 + checker + tests

This carries the **exact bytes** the schema, companion checker, and test suite use, so both
sides of the x402 #4127 thread can validate against the **same** artifacts instead of retyping.
Nothing here is fabricated; every file is the live artifact (no hand-copied excerpts).

## Files

| File | What it is |
|------|-----------|
| `sales_integrity_schema_v3.3.5.json` | The JSON Schema (Draft 2020-12) for a Sales Integrity Measurement record. `$id` `https://x402.org/schema/sales-integrity-measurement-v3`. |
| `check_schema_v3.py` | The companion checker. Enforces every cross-field rule JSON Schema cannot express (rules 1–24). Run `python check_schema_v3.py <record.json> [...]`. |
| `fixture_ecosystem.json` | The honest ecosystem measurement example (llm-9-to-5 method-page averages, 14–20 Nov). |
| `fixture_per_seller.json` | The honest per-seller evidence example (Edge Signals case, 2026-08-09 → 2026-11-18). |
| `adversarial_round7.py` | 73 negative tests — every gap flagged in v3.3.2 PLUS the v3.3.4 `signature_ref` invalid forms (SC1–SC9) PLUS the round-8 red-team fix verifications (M1/M3/m5/m3 + Hermes M3/M4/m2) PLUS the v3.3.5 findings (F2 raw/gist.githubusercontent, F3 fetch_coverage-verdict, F4 Sepolia/Polygon) and the flipped RB1-x/RB2 semantics. Exit 0 = all gaps closed. |
| `acceptance_round7.py` | 13 acceptance/boundary tests — the new rules must NOT over-reject an honest record (incl. B9/B10 honest `signature_ref`, B11–B13 whole-micro-USDC caps). Exit 0 = no false positive. |
| `regression_test.py` | 22 regression tests — the v3.2 bugs romeoreynolds caught must never recur. Exit 0 = no regression. |
| `v3343_new_tests.py` | 21 v3.3.4.3/v3.3.5 tests — the two new optional fields (`verifier_absent` + `fetch_coverage`): 11 negative (V1–V6c: self-contradiction, malformed types, misplacement) + 4 honest acceptance (A1–A4, A1 now states `below_bar_incomplete` per the v3.3.5 verdict rule) + 3 fail-closed no-crash regression (V7–V9, Hermes P1-1) + 3 checker-only defense-in-depth (V10–V12, rule 23a). Exit 0 = all pass. |
| `validate.py` | Validates the schema itself + both examples + both fixtures. Exit 0 = all valid. |

## How to run (any of them)

```bash
python validate.py                 # schema + examples + fixtures valid
python adversarial_round7.py       # every round-7 gap must be CLOSED (65/65)
python acceptance_round7.py        # no honest record may be over-rejected (13/13)
python regression_test.py          # no v3.2 regression (22/22)
python v3343_new_tests.py          # v3.3.4.3 new fields (21/21)
```

All five must exit 0. The schema `examples` array is the canonical pair; the fixtures are the
same records persisted as JSON so both sides can diff.

## v3.3.5 — five findings closed (romeoreynolds, 2026-12-02)

1. **Rule 13 limited to `chain_read`** — a paid_call or permissioned record CAN measure delivery
   directly (paidfor.dev carries `non_delivery` on 25,011 paid x402 calls; a seller's own logs are
   the only source for Dimitri's 90 settled / 82 delivered), so v3.3.4.3's extension of rule 13 to
   all three chain-reading probe levels was over-strict. Now only a true `chain_read` record is
   barred from claiming delivery. (RB2 flipped: `paid_call`/`permissioned` + `delivery=true` ACCEPT.)
2. **FINAL record MUST carry `data_sha256`, whatever the host** — a host list can never be complete:
   `gist.githubusercontent.com` and `raw.githubusercontent.com/<user>/<repo>/main/...` are both
   editable and both passed v3.3.4.3 (rule 11b host heuristic). v3.3.5 requires the pin
   unconditionally for a FINAL record (real key_id); a DRAFT still gets a WARN. (RB1-x flipped.)
3. **`fetch_coverage.missing_records > 0` forbids a `below_bar` verdict** — the missing data could
   push the count over the bar, so the honest state is `below_bar_incomplete` (a stated lower
   bound, never a silent total). `below_bar_incomplete` requires `missing_records > 0`; a complete
   fetch (0 missing) cannot claim the incomplete state. (Schema `verdict` enum + checker rule 24/3.)
4. **Chain-to-USDC table grows** — Base Sepolia (`eip155:84532`, `0x036CbD...`) and Polygon
   (`eip155:137`, `0x3c499c...`) now validate with their correct USDC address. The fail-closed
   check is kept: a wrong USDC address on a known chain is still rejected. (F4a/F4b/F4c.)
5. **Nits** — `returning_wallets` now states its definition (wallets paying on ≥ 2 distinct UTC
   days), `not_measured.delivery` is clarified as the `delivery_measured` reading, and the schema
   description no longer references the removed `multipleOf` trap.

## v3.3.4.3 — two new optional fields (DSHCorrectover + llm-9-to-5, 11-28)

1. **`verification.verifier_absent`** (optional, `const: true`) — an honest state meaning the
   executing node has **no verifier** for this signature type. Measured (DSHCorrectover): mbedTLS
   3.6.2 / ESP-IDF has **no Ed25519 verifier at all** (EdDSA moved to TF-PSA-Crypto in the 3.x
   split; a PSA import of an Ed25519 key fails outright), so a default ESP-IDF build cannot verify
   an Ed25519 receipt at any confidence level. The three-tier failure taxonomy is divergent →
   partial-accept-divergent → **verifier-absent**, and at the last tier "signature-valid-vs-
   authorized" is irrelevant. A record carrying `true` **MUST NOT** imply a check happened and
   **MUST NOT** be combined with a pinned `signature_ref.verifier` (no verifier exists to pin
   impl@version). Enforced by the schema's `allOf` AND checker rule 23.
2. **`scope.fetch_coverage`** (optional object) — `{missing_records, failed_fetches, note?}`: how
   many source records could not be fetched, carried so a short count **announces itself** as a
   lower bound rather than silently reading as a total. Measured (llm-9-to-5): Solana RPC returns
   `"result": null` for many older txs and an empty `getSignaturesForAddress` page for some
   addresses, with **no error either way** (6,082 silent blanks out of 8,250 on one day before the
   fallback). Both counts are required (integer ≥ 0), `note` is free-form. Enforced by checker
   rule 24 (fail-closed: a malformed count is rejected, never a crash). v3.3.5: `missing_records > 0`
   forbids a `below_bar` verdict — the honest state is `below_bar_incomplete` (rule 24 + 3).

## v3.3.4.1 + v3.3.4.2 — round-8 red-team fixes (independent audit + Hermes, 5 major + 6 minor found and closed)

1. **M1 (MAJOR) — amount-cap float trap**: `multipleOf: 1e-6` is a jsonschema float trap that
   wrongly rejected $0.10 / $0.33 / $1.999999 ("not a multiple of 1e-06"). Dropped the float
   `multipleOf` from the schema; the checker now enforces the exact whole-micro-USDC multiple
   with `Decimal` (rule 22). $0.10, $0.33, $1.999999 all ACCEPT; 0.1234567 (7 decimals) REJECT.
2. **M2 (MAJOR) — version drift**: `schema_version` const was `v3.3.3-draft` while the title said
   v3.3.4. Bumped to `v3.3.4-draft` (fixtures + examples synced).
3. **M3 (MAJOR) — unbound kid**: `signature_ref.kid` was not tied to the record's named key; a
   fabricated/different kid passed. Rule 11c now requires `kid == publisher.key_id`.
4. **M4 (MAJOR) — payload_sha256 branch confusion** (Hermes): two hashes matching each other but
   neither matching the record passed; `sha256(JCS(incl. verification)) != sha256(JCS(excl.
   verification))` (rfc8785 measured). Rule 11d recomputes the JCS hash and rejects a mismatch
   (a pure lie, or the wrong branch, is now caught).
5. **M5 (MAJOR) — editable-host JWKS/verify endpoint** (Hermes): an editable-host `certifier_jwks`
   or `verify_endpoint` means the named key is not pinned. Rule 11b2 rejects a FINAL record whose
   JWKS or verify endpoint is on an editable host (gist/pastebin/amazonaws/supabase/ipfs).
6. **m1–m6 (MINOR)**: blank `kid`/`impl`/`version`, a `[to-be-published]` placeholder `kid`,
   `kid` with no `minLength: 1`, a non-object `signature_ref`/`verifier`, a non-string
   `payload_sha256`, and a malformed record crashing the checker — all fixed (type guards +
   schema `minLength` + `EdDSA` added to the accepted alg set).

## v3.3.4 — `signature_ref` + normative `payload_sha256` scope

1. **`verification.signature_ref`** (optional object) — `{kid, payload_sha256, alg, verifier?}`:
   a detached-signature reference. `kid` MUST equal `publisher.key_id`; `payload_sha256` MUST equal
   `verification.payload_sha256` (same pinned bytes); `alg` from `{Ed25519, EdDSA, ES256, ES384,
   ES512, RS256}` (EdDSA = RFC 8037 legacy name); `verifier` (optional) pins `{impl, version}` —
   strongly recommended, since the same signature can verify differently across 11 mainstream
   Ed25519 implementations (small-subgroup / mixed-coordinate). Checker rule 11c.
2. **`payload_sha256` scope is normative** — RFC 8785 JCS of the record **excluding the
   `verification` block**. The checker recomputes it (rule 11d): a hash that is not the actual JCS
   hash is rejected (a pure lie or the wrong branch is caught).
3. **Signature bytes are NOT in the schema** — the detached signature lives in a sibling
   `<record>.sig.json` or is returned by the verify endpoint.

## v3.3.3 (retained) — closed the round-7 review + the red-team audit

1. **amount cap decimals** — `amount_cap_usd` is a whole micro-USDC (6 decimals; rule 22).
2. **`scope.data_sha256`** — pins the source bytes at `data_ref`; a FINAL record pointing at an
   editable host with no hash FAILS, a draft WARNs.
3. **Checker rule 15** — every method threshold must have a corresponding verdict (gap A).
4. **Checker rule 17** — an `observed` cannot exceed `distinct_outside_wallets` for ANY window.
5. **Checker rule 16/21** — `returning_wallets ≤ returning_payments` and `≤ distinct`.
6. **Checker rule 18** — recursive finite walk (NaN/Infinity rejected, incl. `classifier.params`).
7. **Checker rule 19** — a crawler share requires a complete `crawler_spec`.
8. **Checker rule 11a/9** — a verification block must pin bytes; a real key_id requires it.
9. **Checker rule 14** — probe_level VALUE enforced (listing/unpaid_request rejected).
10. **Checker rule 13** — a chain_read record cannot claim delivery was measured (v3.3.4.3
    extended it to paid_call/permissioned; v3.3.5 limited it back to chain_read, since a paid
    call can measure delivery directly).
11. **Checker rule 12** — window dates are real dates (not format-dependent).
12. **Placeholder exact match** — `[to-be-published]x` is a real key, not a placeholder.
13. **Checker rule 11b** — editable-host `data_ref` normalized (gist.github.com., backslash,
    scheme-less, extra-slash, embedded space all caught; DNS-verified same host). v3.3.5: a FINAL
    record requires `data_sha256` whatever the host (a host list cannot be complete).

## Third-party evidence (llm-9-to-5, 11-28)

All **1,417** per-seller records published by llm-9-to-5 pass the v3.3.3 schema (jsonschema 4.26 +
FormatChecker) and `check_schema_v3.py` (sha256s matched the published table). The checker caught a
real error on the producer side (`observed == 20` must be `at_bar`), which is the point of a
validator that rejects an impossible figure.
