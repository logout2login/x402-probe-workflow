# -*- coding: utf-8 -*-
"""Companion checker for x402_sales_integrity_schema_v3_draft.json.

Enforces the cross-field rules that JSON Schema cannot express, per the review on
x402-foundation/x402#4127 (comment 7180400728):
  1. buckets sum to 1.0 (ecosystem record)
  2. headline.outside_open_market_share == identified_non_organic_share + unclassified_share
  3. each threshold_verdict's verdict is consistent with observed vs the threshold value
  4. each threshold's classifier.applied_to == that threshold's window
  5. window_end >= window_start
  6. returning_wallet_share_* are consistent with the carried counts

Usage: python check_schema_v3.py <record.json> [record2.json ...]
Exit 0 = all checks pass; 1 = a check failed.
"""
import json, sys, math

EPS = 1e-6

def err(msg):
    print("  FAIL:", msg)

def check(rec, label):
    print("== %s ==" % label)
    ok = True
    rt = rec.get("record_type")
    # 18. ALL numeric values must be finite (round-7 gap D: "NaN as a bucket value").
    #     JSON Schema's number type accepts NaN and Infinity (they are 'number' per the spec);
    #     the checker rejects any non-finite numeric anywhere in the record.
    #     v3.3.3 + Hermes NEW-3: the check is now RECURSIVE over the whole record, so a NaN
    #     hidden in classifier.params (a free-form object) is caught, not just top-level fields.
    def _finite(x):
        return not (isinstance(x, float) and (math.isnan(x) or math.isinf(x)))
    def _walk_nonfinite(node, path):
        nonlocal ok
        if isinstance(node, (int, float)):
            if not _finite(node):
                ok = False; err("non-finite value at %s: %r (NaN/Infinity not allowed)" % (path, node))
        elif isinstance(node, dict):
            for k, vv in node.items():
                _walk_nonfinite(vv, "%s.%s" % (path, k) if path else str(k))
        elif isinstance(node, list):
            for i, vv in enumerate(node):
                _walk_nonfinite(vv, "%s[%d]" % (path, i) if path else "[%d]" % i)
    _walk_nonfinite(rec, "$")
    # 18b. FAIL-FAST (Hermes round-3 P1-1): rule 18 found a non-finite value -> ok is already
    #     False, but the checker must NOT keep running (rule 11d's rfc8785.dumps would crash on
    #     NaN/Infinity with FloatDomainError, turning a "record invalid" into a checker crash).
    #     Return False immediately so an invalid record is rejected cleanly (fail-closed).
    if not ok:
        print("  -> FAIL")
        return False
    # 0. threshold names must be unique (a duplicate makes verdict references ambiguous)
    names = [t["name"] for t in rec["method"]["thresholds"]]
    if len(names) != len(set(names)):
        ok = False; err("duplicate method threshold name(s): %s" % sorted({n for n in names if names.count(n) > 1}))
    # 0b. each threshold_verdict's referenced threshold name must resolve to exactly one threshold
    tvs = rec.get("evidence", {}).get("threshold_verdicts", []) if rec.get("record_type") == "per_seller_evidence" else []
    refs = [tv["threshold"] for tv in tvs]
    if len(refs) != len(set(refs)):
        ok = False; err("duplicate threshold_verdict reference(s): %s" % sorted({r for r in refs if refs.count(r) > 1}))
    # 5. window order (v3.3.1: strict, empty window rejected)
    ws, we = rec["scope"]["window_start"], rec["scope"]["window_end"]
    if we <= ws:
        ok = err("window_end (%s) must be strictly after window_start (%s)" % (we, ws)); ok = False
    # 12. window dates must be REAL dates. JSON Schema's format check is only on when the
    #     validator enables format:; without it 2026-02-31 is accepted. The checker validates
    #     the calendar date itself so a record cannot slip a non-date through.
    from datetime import date as _date
    for _k, _v in (("window_start", ws), ("window_end", we)):
        try:
            _y, _m, _d = map(int, _v.split("-"))
            _date(_y, _m, _d)
        except Exception:
            ok = False; err("%s %r is not a real calendar date" % (_k, _v))
    # 13. a chain-ONLY record cannot claim delivery was measured: chain data carries no delivery
    #     information. not_measured.delivery MUST be false.
    #     Hermes R-BYPASS-2 (round-3) extended this to paid_call and permissioned because they
    #     ALSO read chain data — but that was OVER-STRICT. romeoreynolds (2026-12-02) is right: a
    #     paid_call or permissioned record can measure delivery DIRECTLY (paidfor.dev carries
    #     non_delivery on 25,011 paid x402 calls; a seller's own logs are the only source for
    #     Dimitri's 90 settled / 82 delivered). So v3.3.5 limits the rule to chain_read — a true
    #     chain-only read can never measure delivery, a paid_call/permissioned record may.
    if rec["scope"].get("probe_level") == "chain_read" and rec.get("not_measured", {}).get("delivery") is True:
        ok = False; err("probe_level=chain_read (chain-only read) but not_measured.delivery=true: chain data cannot measure delivery")
    # 14. probe_level VALUE, not just the field (round-7 gap): "chain_read is now required.
    #     The field is required, not the value. A chain-derived record that says listing passes."
    #     Hermes NEW-1 (over-strict): requiring EXACTLY chain_read would make the other four enum
    #     values dead — an honest record that reads chain data via a paid API (paid_call) or an
    #     authorized source (permissioned) would be wrongly rejected. This schema measures ON-CHAIN
    #     payment volume, so the probe must be a way of READING the chain: chain_read (public
    #     direct), paid_call (e.g. a Dune/API query), or permissioned (an authorized read).
    #     listing and unpaid_request do NOT read on-chain payment volume and are rejected.
    _pl = rec["scope"].get("probe_level")
    if _pl in ("listing", "unpaid_request"):
        ok = False; err("probe_level=%r cannot produce on-chain payment volume figures (chain=%s); use chain_read, paid_call, or permissioned" % (
            _pl, rec["scope"].get("chain")))
    # 5b. window_end is END-EXCLUSIVE by convention (v3.3 standard, per review 7218282834 item 2).
    #     proof.json uses end-exclusive 2026-11-19T00:00:00Z. The convention is documented in the
    #     schema description; we do NOT infer it from the date string (that was a false-positive
    #     heuristic in v3.3 — removed in v3.3.1).
    # 7. asset_contract MUST be the USDC address on the named chain.
    #    This is the cross-field rule romeoreynolds flagged (comment 7218282834, item 1):
    #    "No checker catches these two; only a recompute does." The checker now does.
    chain = rec["scope"]["chain"]
    ac = rec["scope"]["asset_contract"].lower()
    USDC = {
        "eip155:8453":  "0x833589fcd6edb6e08f4c7c32d4f71b54bda02913",  # Base
        "eip155:84532": "0x036cbd53842c5426634e7929541ec2318f3dcf7e",  # Base Sepolia
        "eip155:1":     "0xa0b86991c6218b36c1d19d4a2e9eb0ce3606eb48",  # Ethereum mainnet
        "eip155:137":   "0x3c499c542cef5e3811e1192ce70d8cc03d5c3359",  # Polygon
    }
    if chain not in USDC:
        ok = False; err("chain %s is not a known chain (Base/mainnet); fail-closed" % chain)
    elif ac != USDC[chain]:
        ok = False; err("asset_contract %s is not USDC on %s (expected %s)" % (rec["scope"]["asset_contract"], chain, USDC[chain]))
    # 22. amount_cap_usd must be a whole number of micro-USDC (1e-6). The schema dropped the
    #     float multipleOf (1e-6) because jsonschema 4.26 rejects $0.10 / $0.33 / $1.999999 as
    #     "not a multiple of 1e-06" (IEEE-754 float trap). Decimal does the exact integer check:
    #     cap * 1e6 must be an integer (round-trip exact).
    import decimal as _dec
    cap = rec["scope"].get("amount_cap_usd")
    if cap is not None and isinstance(cap, (int, float)) and not isinstance(cap, bool):
        d = _dec.Decimal(str(cap))
        micro = d * _dec.Decimal("1000000")
        if micro != micro.to_integral_value():
            ok = False; err("amount_cap_usd %s is not a whole number of micro-USDC (USDC has 6 decimals)" % cap)
    # 8. excluded_wallets hygiene: unique, and must NOT include the seller's own payTo
    if rt == "per_seller_evidence":
        ew = rec["evidence"].get("excluded_wallets", [])
        if len(ew) != len(set(w.lower() for w in ew)):
            ok = False; err("excluded_wallets contains duplicate address(es)")
        payto = rec["evidence"]["payTo"].lower()
        if any(w.lower() == payto for w in ew):
            ok = False; err("excluded_wallets must not include the seller's own payTo %s" % rec["evidence"]["payTo"])
    # 9. key_id resolution: a record pinned to a REAL key MUST carry a verification block.
    #    A [to-be-published] placeholder is a legitimate DRAFT (not yet signed); once a real
    #    key_id is asserted the record must bind to pinned bytes (the four profile requirements).
    #    v3.3.3: the placeholder match is EXACT (a key_id of "[to-be-published]x" is a real key
    #    with a placeholder-looking name, not a placeholder — the old prefix match let it slip).
    kid = rec.get("publisher", {}).get("key_id", "")
    is_placeholder = (kid == "[to-be-published]")
    if kid and not is_placeholder and "verification" not in rec:
        ok = False; err("publisher.key_id %s is a real key but the record has no verification block (must pin bytes)" % kid)
    # 11a. a verification block MUST pin bytes (payload_sha256) — the block "still needs no hash"
    #      was the round-7 gap F/G. Without a hash the verification block binds a named key to
    #      nothing, which fails the second profile requirement (pinned bytes).
    ver = rec.get("verification")
    if ver is not None and "payload_sha256" not in ver:
        ok = False; err("verification block is present but has no payload_sha256 (must pin bytes)")
    if kid and not is_placeholder and "payload_sha256" not in (ver or {}):
        ok = False; err("real key_id %s requires verification.payload_sha256 (pinned bytes)" % kid)
    # 11b. data_ref on an editable host (gist, S3, pastebin) is NOT pinned without data_sha256.
    #      Hermes NEW-2 (BLOCKER): a FINAL record (real key_id) pointing at an editable host with
    #      no data_sha256 violates profile requirement 2 (pinned bytes) — the gist author can edit
    #      the source while the URL stays the same. So a final record FAILS; only a DRAFT
    #      ([to-be-published] placeholder key_id) gets a WARN (it may legitimately point at a
    #      not-yet-final source).
    #      Hermes R-BYPASS-1 (round-3): the hostname match must be NORMALIZED. urlparse does not
    #      normalize, so "gist.github.com." (same IP, verified), "gist.github.com\evil.com" (a
    #      backslash a browser treats as '/'), "gist.github.com /x" (trailing space), a scheme-less
    #      "gist.github.com/x", and "https:////gist.github.com/x" (extra slashes) all resolve to
    #      the editable gist but were missed. We normalize: strip control chars/whitespace, treat
    #      '\' as '/', prepend a scheme if absent, collapse duplicate slashes, then rstrip('.').
    import urllib.parse as _up, re as _re
    dr = rec["scope"].get("data_ref", "")
    dsha = rec["scope"].get("data_sha256")
    editable_hosts = ("gist.github.com", "gist.githubusercontent.com", "raw.githubusercontent.com", "pastebin.com", "amazonaws.com", "supabase.co", "ipfs.io")
    def _norm_host(url):
        u = _re.sub(r"[\x00-\x20\x7f]+", "", url).replace("\\", "/")
        if not _re.match(r"^[a-zA-Z][a-zA-Z0-9+.\-]*://", u):
            u = "https://" + u
        u = _re.sub(r"//+", "/", u)   # collapse duplicate slashes (keep the "https://")
        u = u.replace("https:/", "https://").replace("http:/", "http://")
        h = (_up.urlparse(u).hostname or "").lower().rstrip(".")
        return h
    if dr and not dr.startswith("https://[to-be-published]") and not dsha:
        # v3.3.5 (romeoreynolds 2026-12-02): a FINAL record (real key_id) MUST pin its source
        # whatever the host. The host-list heuristic can never be complete — a gist edit that
        # rewrites the content keeps the same URL, and gist.githubusercontent.com /
        # raw.githubusercontent.com///main/... (both editable) both passed v3.3.4.3. So the pin
        # is required unconditionally for a FINAL record; a DRAFT ([to-be-published] placeholder
        # key) may point at a not-yet-final source, and only gets a WARN on a known-editable host.
        if is_placeholder:
            _host = _norm_host(dr)
            if _host in editable_hosts:
                print("  WARN: data_ref %s is on an editable host but has no data_sha256 (DRAFT: source not yet pinned)" % dr)
        else:
            ok = False; err("FINAL record (key_id %s) has no data_sha256 for data_ref %s (pinned bytes required per profile requirement 2; a host list cannot be complete)" % (kid, dr))
    # 11b2. certifier_jwks / verify_endpoint on an editable host is the SAME threat as data_ref:
    #      an editable JWKS means the "named key" is not pinned (the host can swap the key without
    #      changing the URL). Hermes round-8 M4: an editable-host JWKS/verify_endpoint passed. A
    #      FINAL record must not point its JWKS or verify endpoint at an editable host.
    if ver is not None and not is_placeholder:
        for _field in ("certifier_jwks", "verify_endpoint"):
            _u = ver.get(_field)
            if isinstance(_u, str) and _u:
                _h = _norm_host(_u)
                if _h in editable_hosts:
                    ok = False; err("FINAL record (key_id %s) points verification.%s at editable host %s (a mutable JWKS/verify endpoint cannot pin a named key)" % (kid, _field, _h))
    # 11c. signature_ref (v3.3.4): an optional detached-signature reference. If present it must
    #      reference the record's named key (kid == publisher.key_id), pin the SAME payload bytes
    #      as verification.payload_sha256, use a known alg, and (if verifier is given) pin
    #      impl@version. Without a verification block the kid has no certifier JWKS to resolve
    #      against, so signature_ref alone is rejected. Round-8 red-team fixes (M3/m1/m2/m3/m5/m6):
    #      kid MUST equal publisher.key_id (a fabricated/blank/placeholder kid is rejected), and
    #      all values are type-checked so a malformed record cannot crash the checker.
    #      HONEST LIMIT: the checker does NOT parse certifier_jwks; the kid<->JWKS binding and the
    #      content-hash comparison (JCS recompute) are the verify endpoint's job.
    sig = (ver or {}).get("signature_ref")
    if sig is not None:
        if ver is None:
            ok = False; err("signature_ref is present but there is no verification block (kid resolves against verification.certifier_jwks)")
        else:
            if not isinstance(sig, dict):
                ok = False; err("signature_ref must be an object, got %s" % type(sig).__name__)
            else:
                skid = sig.get("kid")
                if not isinstance(skid, str) or not skid.strip():
                    ok = False; err("signature_ref.kid must be a non-empty string key id")
                else:
                    if skid == "[to-be-published]":
                        ok = False; err("signature_ref.kid cannot be the [to-be-published] placeholder (a signature must be bound to a real key)")
                    if kid and skid != kid:
                        ok = False; err("signature_ref.kid %s != publisher.key_id %s (must reference the record's named key)" % (skid, kid))
                ph = sig.get("payload_sha256")
                if not isinstance(ph, str) or not ph or len(ph) != 64 or any(c not in "0123456789abcdefABCDEF" for c in ph):
                    ok = False; err("signature_ref.payload_sha256 must be exactly 64 hex chars")
                vph = ver.get("payload_sha256")
                if ph and isinstance(vph, str) and ph.lower() != vph.lower():
                    ok = False; err("signature_ref.payload_sha256 %s != verification.payload_sha256 %s (must pin the same bytes)" % (ph, vph))
                if sig.get("alg") not in ("Ed25519", "EdDSA", "ES256", "ES384", "ES512", "RS256"):
                    ok = False; err("signature_ref.alg %s is not a known alg (Ed25519/EdDSA/ES256/ES384/ES512/RS256)" % sig.get("alg"))
                vf = sig.get("verifier")
                if vf is not None:
                    if not isinstance(vf, dict):
                        ok = False; err("signature_ref.verifier must be an object, got %s" % type(vf).__name__)
                    elif not vf.get("impl") or not str(vf.get("impl")).strip() or not vf.get("version") or not str(vf.get("version")).strip():
                        ok = False; err("signature_ref.verifier must pin impl@version (impl and version non-empty)")
    # 11d. payload_sha256 MUST be the actual sha256 of the canonical (RFC 8785 JCS) record
    #      EXCLUDING the verification block. Hermes round-8 M3: two hashes matching each other but
    #      neither matching the record is a real branch-confusion bypass (rfc8785 measured
    #      sha256(JCS(excl. verification)) != sha256(JCS(incl. verification))), and a pure lie
    #      ("f"*64) passed. The checker now recomputes. If rfc8785 is not installed the check is
    #      skipped with a WARN (the schema's normative scope still stands; the verify endpoint
    #      recomputes too, but a local checker should not silently pass a wrong hash).
    import hashlib as _hashlib
    if ver is not None and isinstance(ver.get("payload_sha256"), str) and ver["payload_sha256"]:
        try:
            import rfc8785 as _jcs
            rec_excl = {k: vv for k, vv in rec.items() if k != "verification"}
            _actual = _hashlib.sha256(_jcs.dumps(rec_excl)).hexdigest()   # rfc8785.dumps -> bytes
            if _actual.lower() != ver["payload_sha256"].lower():
                ok = False; err("verification.payload_sha256 %s != sha256(JCS(record excluding verification)) %s" % (ver["payload_sha256"], _actual))
        except ImportError:
            print("  WARN: rfc8785 not installed; payload_sha256 content-hash check skipped (schema scope still normative)")
        except Exception as _e:
            # 11d-B. FAIL-CLOSED (Hermes round-3 P1-1 backstop): rfc8785.dumps can raise on a
            #     non-finite value (FloatDomainError: nan is not representable in JCS). A record
            #     the checker cannot canonicalize is NOT a valid record -> reject cleanly, never
            #     crash the checker.
            ok = False; err("cannot canonicalize record for payload_sha256 recompute (%s: %s) -> record invalid" % (type(_e).__name__, _e))
    # 23. verifier_absent (v3.3.4.3, DSHCorrectover 11-28): true means the executing node has
    #     no verifier for this signature type (measured: mbedTLS 3.6.2 / ESP-IDF has no Ed25519
    #     verifier at all). A record that says verifier_absent:true AND pins a signature_ref.verifier
    #     impl@version is self-contradictory (no verifier exists to pin) -> reject. The schema's
    #     allOf catches the schema-level case; this is the checker-level fail-closed guard (the
    #     schema allOf only fires when both branches validate, so a malformed signature_ref that
    #     fails schema validation for another reason still gets an explicit rejection here).
    if ver is not None:
        _va = ver.get("verifier_absent")
        # 23a. DEFENSE-IN-DEPTH (subagent round-3 P2): rule 23 only fires on _va is True; a
        #     checker run ALONE (without schema validation first) would ACCEPT verifier_absent
        #     = false / 'yes' / a non-true value. The schema's const true catches them, but the
        #     checker should not silently pass a value it cannot interpret — fail-closed.
        if "verifier_absent" in ver and _va is not True:
            ok = False; err("verification.verifier_absent must be true (const), got %r" % (_va,))
        if _va is True:
            _sr = ver.get("signature_ref")
            if isinstance(_sr, dict) and _sr.get("verifier") is not None:
                ok = False; err("verification.verifier_absent=true but signature_ref.verifier is present (self-contradictory: no verifier exists to pin impl@version)")
    # 24. fetch_coverage (v3.3.4.3, llm-9-to-5 11-28): if present it MUST be honest — both counts
    #     present, integer >= 0, and a non-string note. The schema enforces type/minimum; this is
    #     the fail-closed guard against a malformed record crashing the checker (a count must
    #     announce itself, not silently read as a total).
    _fc = rec["scope"].get("fetch_coverage")
    if _fc is not None:
        if not isinstance(_fc, dict):
            ok = False; err("scope.fetch_coverage must be an object, got %s" % type(_fc).__name__)
        else:
            for _f in ("missing_records", "failed_fetches"):
                if _f not in _fc:
                    ok = False; err("scope.fetch_coverage missing %s (a count must carry its own missing/failed-fetch figure)" % _f)
                elif not isinstance(_fc[_f], int) or isinstance(_fc[_f], bool) or _fc[_f] < 0:
                    ok = False; err("scope.fetch_coverage.%s must be an integer >= 0, got %r" % (_f, _fc.get(_f)))
            if "note" in _fc and _fc["note"] is not None and not isinstance(_fc["note"], str):
                ok = False; err("scope.fetch_coverage.note must be a string")
            # v3.3.5 (romeoreynolds 2026-12-02): missing_records > 0 means the source fetch was
            # incomplete, so the count is a LOWER BOUND — a below_bar verdict could flip to
            # above_bar once the missing records arrive. Stating below_bar on incomplete data is
            # dishonest (it silently reads as a total); the record must say below_bar_incomplete.
            _miss = _fc.get("missing_records")
            if isinstance(_miss, int) and not isinstance(_miss, bool) and _miss > 0 and rt == "per_seller_evidence":
                for _tv in rec["evidence"]["threshold_verdicts"]:
                    if _tv.get("verdict") == "below_bar":
                        ok = False; err("threshold_verdict '%s' says below_bar but fetch_coverage.missing_records=%d > 0: incomplete data is a lower bound, state below_bar_incomplete" % (_tv.get("threshold"), _miss))
    # 4. classifier window == threshold window
    for t in rec["method"]["thresholds"]:
        cl = t.get("classifier")
        if cl and cl.get("applied_to") != t["window"]:
            ok = False; err("threshold '%s': classifier.applied_to %s != threshold.window %s" % (t["name"], cl.get("applied_to"), t["window"]))
    if rt == "ecosystem_measurement":
        if "evidence" in rec:
            ok = False; err("ecosystem_measurement record must not carry per-seller evidence")
        if "result" not in rec:
            ok = False; err("ecosystem_measurement record is missing result")
            print("  -> %s" % ("PASS" if ok else "FAIL"))
            return ok
        b = rec["result"]["buckets"]
        s = b["open_market_share"] + b["identified_non_organic_share"] + b["unclassified_share"]
        if abs(s - 1.0) > EPS:
            ok = False; err("buckets sum = %.6f != 1.0" % s)
        h = rec["result"]["headline"]["outside_open_market_share"]
        expected = b["identified_non_organic_share"] + b["unclassified_share"]
        if abs(h - expected) > EPS:
            ok = False; err("headline.outside_open_market_share %.6f != identified+unclassified %.6f" % (h, expected))
    if rt == "per_seller_evidence":
        if "result" in rec:
            ok = False; err("per_seller_evidence record must not carry ecosystem result (buckets)")
        if "evidence" not in rec:
            ok = False; err("per_seller_evidence record is missing evidence")
            print("  -> %s" % ("PASS" if ok else "FAIL"))
            return ok
        ev = rec["evidence"]
        # 15. EVERY method threshold must have a corresponding verdict. round-7 gap A:
        #     "A verdict left out for a threshold the method defines" — the method says a
        #     threshold exists, so the evidence must rule on it. A missing verdict is an
        #     incomplete evidence record, not a valid one.
        meth_names = [t["name"] for t in rec["method"]["thresholds"]]
        verdict_names = [tv["threshold"] for tv in ev["threshold_verdicts"]]
        for mn in meth_names:
            if mn not in verdict_names:
                ok = False; err("method threshold '%s' has no corresponding threshold_verdict (evidence is incomplete)" % mn)
        # 19. a crawler share needs a complete crawler_spec to be recomputed. round-7 gap E:
        #     "A crawler share with no reference to the crawler list" — carrying a share without
        #     the mark rule / population / recompute method makes the figure unverifiable.
        if ("crawler_payer_share_by_payments" in ev) or ("crawler_payer_share_by_payers" in ev):
            cs = rec["method"].get("crawler_spec", {})
            missing = [k for k in ("mark_rule", "population_ref", "recompute_method") if k not in cs]
            if missing:
                ok = False; err("crawler share carried but crawler_spec missing/incomplete: %s" % missing)
            elif "mark_if" not in cs.get("mark_rule", {}):
                ok = False; err("crawler_spec.mark_rule.mark_if missing (no mark rule -> share not recomputable)")
        # 20. excluded_wallets hygiene (round-7 gap on made-up addresses): a zero address is
        #     never a real payer. We cannot test "is a real payer" without the data (that is
        #     exactly what data_ref + data_sha256 are for), but a zero/duplicate/payTo address
        #     is provably not an honest exclusion.
        ZERO = "0x0000000000000000000000000000000000000000"
        for w in ev.get("excluded_wallets", []):
            if w.lower() == ZERO:
                ok = False; err("excluded_wallets contains the zero address %s (not a real payer)" % w)
        # 6. returning shares consistent with counts
        #    NOTE: counts.payments == 0 is HONEST (a "no sales" record) and must be ACCEPTED;
        #    the v3.2 checker wrongly rejected it (fixed in v3.3 per review 7218282834).
        c = ev["counts"]
        if c["payments"] < 0:
            ok = False; err("counts.payments must be >= 0")
        else:
            if c["payments"] > 0:
                rp = ev["returning_wallet_share_by_payments"]
                exp_rp = c["returning_payments"] / c["payments"]
                if abs(rp - exp_rp) > EPS:
                    ok = False; err("returning_wallet_share_by_payments %.6f != returning_payments/payments %.6f" % (rp, exp_rp))
                rw = ev["returning_wallet_share_by_wallets"]
                if c["distinct_outside_wallets"] > 0:
                    exp_rw = c["returning_wallets"] / c["distinct_outside_wallets"]
                    if abs(rw - exp_rw) > EPS:
                        ok = False; err("returning_wallet_share_by_wallets %.6f != returning_wallets/distinct %.6f" % (rw, exp_rw))
            else:
                # zero-payments: NO sales at all — every count MUST be 0 (a record claiming
                # 0 payments but 37 distinct wallets is self-contradictory). Shares are 0.
                for k in ("distinct_outside_wallets", "returning_wallets", "returning_payments"):
                    if c[k] != 0:
                        ok = False; err("zero-payments record has %s = %d, must be 0" % (k, c[k]))
                if ev["returning_wallet_share_by_payments"] != 0:
                    ok = False; err("zero-payments record has returning_wallet_share_by_payments %.6f != 0" % ev["returning_wallet_share_by_payments"])
                if ev["returning_wallet_share_by_wallets"] != 0:
                    ok = False; err("zero-payments record has returning_wallet_share_by_wallets %.6f != 0" % ev["returning_wallet_share_by_wallets"])
            # 16. returning_wallets CANNOT exceed returning_payments: each returning wallet
            #     contributes at least one returning payment (a wallet can't return 0 payments).
            #     round-7 gap C: "37 returning wallets with 10 returning payments" is impossible.
            if c["returning_wallets"] > c["returning_payments"]:
                ok = False; err("returning_wallets (%d) > returning_payments (%d): impossible (each returning wallet needs >=1 payment)" % (c["returning_wallets"], c["returning_payments"]))
            # 21. returning_wallets CANNOT exceed distinct_outside_wallets (found by the
            #     third audit round): a returning wallet is a member of the distinct set, so
            #     there can never be more returning wallets than distinct wallets.
            if c["returning_wallets"] > c["distinct_outside_wallets"]:
                ok = False; err("returning_wallets (%d) > distinct_outside_wallets (%d): impossible (a returning wallet is a distinct wallet)" % (c["returning_wallets"], c["distinct_outside_wallets"]))
            # 17. observed cannot exceed distinct_outside_wallets for ANY window (Hermes NEW-4):
            #     the distinct wallet count over the whole window is the MAXIMUM possible for a
            #     whole_series verdict AND for a per_day verdict (a single day's distinct set is
            #     a subset of the window's distinct set). round-7 gap B caught whole_series only;
            #     a per_day observed=99>37 would have slipped. The only exception is an
            #     'each_day' aggregate (an array of per-day values, each element must be <= the
            #     distinct count, but the array itself is not a single count) — handled below.
            for tv in ev["threshold_verdicts"]:
                if isinstance(tv.get("observed"), (int, float)):
                    if tv["observed"] > c["distinct_outside_wallets"]:
                        ok = False; err("%s verdict '%s' observed=%s > distinct_outside_wallets=%d: impossible (a day/series distinct set is a subset of the window's)" % (
                            tv.get("window"), tv["threshold"], tv["observed"], c["distinct_outside_wallets"]))
            # 4b. distinct_outside_wallets == 0: returning_wallets, returning_payments and both shares MUST be 0
            if c["distinct_outside_wallets"] == 0:
                if c["returning_wallets"] != 0:
                    ok = False; err("distinct_outside_wallets=0 but returning_wallets=%d, must be 0" % c["returning_wallets"])
                if c["returning_payments"] != 0:
                    ok = False; err("distinct_outside_wallets=0 but returning_payments=%d, must be 0" % c["returning_payments"])
                if ev["returning_wallet_share_by_wallets"] != 0:
                    ok = False; err("distinct_outside_wallets=0 but share_by_wallets=%.6f, must be 0" % ev["returning_wallet_share_by_wallets"])
                if ev["returning_wallet_share_by_payments"] != 0:
                    ok = False; err("distinct_outside_wallets=0 but share_by_payments=%.6f, must be 0" % ev["returning_wallet_share_by_payments"])
        # 3. verdict consistency
        for tv in ev["threshold_verdicts"]:
            name = tv["threshold"]
            val = next((t["value"] for t in rec["method"]["thresholds"] if t["name"] == name), None)
            if val is None:
                ok = False; err("threshold_verdict references unknown threshold '%s'" % name); continue
            # 3b. per_day verdict MUST carry an aggregation rule
            if tv["window"] == "per_day" and "aggregate" not in tv:
                ok = False; err("per_day verdict '%s' missing aggregate rule" % name)
            # 3c. verdict aggregate must match the method threshold's aggregate (if both present)
            tdef = next((t for t in rec["method"]["thresholds"] if t["name"] == name), None)
            if tdef and "aggregate" in tv and "aggregate" in tdef and tv["aggregate"] != tdef["aggregate"]:
                ok = False; err("verdict '%s' aggregate %s != method threshold aggregate %s" % (name, tv["aggregate"], tdef["aggregate"]))
            obs, v = tv["observed"], tv["verdict"]
            # v3.3.5 (romeoreynolds 2026-12-02): below_bar_incomplete is valid ONLY when the
            # fetch was incomplete (missing_records > 0). In that state the observed-vs-value
            # comparison is NOT decisive (more data could push the count over the bar), so it is
            # not forced to match the at_bar/above_bar/below_bar expectation.
            if v == "below_bar_incomplete":
                _miss = (rec["scope"].get("fetch_coverage") or {}).get("missing_records")
                if not isinstance(_miss, int) or isinstance(_miss, bool) or _miss <= 0:
                    ok = False; err("verdict '%s' says below_bar_incomplete but fetch_coverage.missing_records=%r (must be > 0 to justify an incomplete state)" % (name, _miss))
            else:
                expect = "at_bar" if abs(obs - val) <= EPS else ("above_bar" if obs > val else "below_bar")
                if v != expect:
                    ok = False; err("verdict '%s' observed=%.4f value=%.4f -> expected '%s'" % (name, obs, val, expect))
    # 4b. also check per_seller evidence threshold_verdicts windows match method thresholds
    if rt == "per_seller_evidence":
        for tv in rec["evidence"]["threshold_verdicts"]:
            name = tv["threshold"]
            t = next((t for t in rec["method"]["thresholds"] if t["name"] == name), None)
            if t and t.get("window") != tv["window"]:
                ok = False; err("verdict window %s != method threshold window %s for '%s'" % (tv["window"], t["window"], name))
    print("  -> %s" % ("PASS" if ok else "FAIL"))
    return ok

def main():
    files = sys.argv[1:]
    if not files:
        print("usage: check_schema_v3.py <record.json> [...]"); return 1
    all_ok = True
    for f in files:
        rec = json.load(open(f, encoding="utf-8"))
        label = rec.get("summary", rec.get("record_type", f))
        all_ok = check(rec, label) and all_ok
    return 0 if all_ok else 1

if __name__ == "__main__":
    sys.exit(main())
