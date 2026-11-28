# x402 Sales Integrity Measurement — schema v3.3.3 + checker + tests

This gist carries the **exact bytes** the schema, companion checker, and test suite use, so both
sides of the x402 #4127 thread can validate against the **same** artifacts instead of retyping.
Nothing here is fabricated; every file is the live artifact (no hand-copied excerpts).

## Files

| File | What it is |
|------|-----------|
| `sales_integrity_schema_v3.3.3.json` | The JSON Schema (Draft 2020-12) for a Sales Integrity Measurement record. `$id` `https://x402.org/schema/sales-integrity-measurement-v3`. |
| `check_schema_v3.py` | The companion checker. Enforces every cross-field rule JSON Schema cannot express (rules 1–21). Run `python check_schema_v3.py <record.json> [...]`. |
| `fixture_ecosystem.json` | The honest ecosystem measurement example (llm-9-to-5 method-page averages, 14–20 Nov). |
| `fixture_per_seller.json` | The honest per-seller evidence example (Edge Signals case, 2026-08-09 → 2026-11-18). |
| `adversarial_round7.py` | 22 negative tests — every gap romeoreynolds flagged in v3.3.2 (7 unclosed gaps, 3 post-vs-schema mismatches, the new problems). Exit 0 = all gaps closed. |
| `acceptance_round7.py` | 8 acceptance/boundary tests — the new rules must NOT over-reject an honest record. Exit 0 = no false positive. |
| `regression_test.py` | 22 regression tests — the v3.2 bugs romeoreynolds caught must never recur. Exit 0 = no regression. |
| `validate.py` | Validates the schema itself + both examples + both fixtures. Exit 0 = all valid. |

## How to run (any of them)

```bash
python validate.py                 # schema + examples + fixtures valid
python adversarial_round7.py       # every round-7 gap must be CLOSED (22/22)
python acceptance_round7.py        # no honest record may be over-rejected (8/8)
python regression_test.py          # no v3.2 regression (22/22)
```

All four must exit 0. The schema `examples` array is the canonical pair; the fixtures are the
same records persisted as JSON so both sides can diff.

## What v3.3.3 changed vs v3.3.2 (closing the round-7 review + the red-team audit)

1. **amount cap decimals** — `amount_cap_usd` is now `multipleOf: 0.000001` (USDC has 6 decimals).
2. **`scope.data_sha256`** — a new optional field to pin the source bytes at `data_ref`. The
   checker **FAILS a FINAL record** (real key_id) that points at an editable host with no hash
   (profile requirement 2, pinned bytes) and only **WARNs a draft** (placeholder key_id).
3. **Checker rule 15** — every method threshold must have a corresponding verdict (gap A).
4. **Checker rule 17** — an `observed` cannot exceed `distinct_outside_wallets` for ANY window,
   `whole_series` AND `per_day` (gap B + red-team NEW-4).
5. **Checker rule 16** — `returning_wallets` cannot exceed `returning_payments` (gap C).
6. **Checker rule 18** — every numeric value anywhere in the record (recursive, incl.
   `classifier.params`) must be finite; NaN/Infinity rejected (gap D + red-team NEW-3).
7. **Checker rule 19** — a crawler share requires a complete `crawler_spec` (gap E).
8. **Checker rule 11a** — a `verification` block must carry `payload_sha256` (gaps F/G).
9. **Checker rule 14** — `probe_level` must be a chain-reading value (`chain_read` / `paid_call` /
   `permissioned`); `listing` and `unpaid_request` cannot produce on-chain volume figures
   (post-vs-schema mismatch 3, tuned by red-team NEW-1 so a paid/permissioned chain read is not
   wrongly rejected).
10. **Checker rule 13** — a `chain_read` record cannot claim `not_measured.delivery=true`.
11. **Checker rule 12** — window dates are validated as real calendar dates (not format-dependent).
12. **Checker rule 21** — `returning_wallets` cannot exceed `distinct_outside_wallets` (third-audit find).
13. **Placeholder key_id exact match** — `"[to-be-published]x"` is a real key, not a placeholder.
14. **Zero-address exclusion** — a zero address is never an honest exclusion (rule 20).
15. **Editable-host matching (normalized)** — the `data_ref` host is normalized (strip control
   chars/whitespace, `\`→`/`, prepend scheme if absent, collapse duplicate slashes, `rstrip('.')`)
   before matching, so `gist.github.com.`, `gist.github.com\path`, a scheme-less
   `gist.github.com/x`, `https:////gist.github.com/x`, and an embedded-space variant all resolve
   to the same editable gist and are caught (red-team R-BYPASS-1). `gist.github.com.evil.com`
   cannot spoof it.
16. **Rule 13 covers all chain-reading probes** — `paid_call` and `permissioned` read chain data
   just like `chain_read` and also cannot measure delivery, so `delivery=true` is rejected for all
   three (red-team R-BYPASS-2).

## Honest limits (stated, not hidden)

- **Excluded-wallet completeness** — the checker can prove a zero/duplicate/payTo address is not
  an honest exclusion, but cannot prove the list is complete without the payer data. That is
  exactly what `data_ref` + `data_sha256` are for: an outsider recomputes from the source. The
  list is issuer-asserted, documented as such in the schema.
- **Probe level** — this schema measures on-chain payment volume, so the probe must be a way of
  READING the chain: `chain_read` (public direct), `paid_call` (e.g. a Dune/API query), or
  `permissioned` (an authorized read). `listing` and `unpaid_request` do not read on-chain
  payment volume and are rejected (rule 14). The other enum values remain for other measurement
  kinds, not expressible with this schema's required `scope` fields.
- **Whole_series vs per_day** — an `observed` is a distinct-wallet count for any window and cannot
  exceed the distinct set (a single day's distinct set is a subset of the window's); that bound
  is enforced for both `whole_series` and `per_day` (rule 17).

## Provenance

Built for x402-foundation/x402#4127. Draft — not locked; the thread converges on it.
