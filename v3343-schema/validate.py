# -*- coding: utf-8 -*-
"""Validate the v3.3.3 schema itself and its examples."""
import json, sys
import jsonschema

SCHEMA = "sales_integrity_schema_v3.3.5.json"
s = json.load(open(SCHEMA, encoding="utf-8"))
jsonschema.Draft202012Validator.check_schema(s)
print("schema is valid Draft 2020-12")
v = jsonschema.Draft202012Validator(s)

all_ok = True
for i, ex in enumerate(s.get("examples", [])):
    ex2 = {k: vv for k, vv in ex.items() if k != "summary"}
    errs = list(v.iter_errors(ex2))
    ok = not errs
    all_ok = all_ok and ok
    print("example %d (%s) validates: %s%s" % (
        i, ex.get("record_type"), "YES" if ok else "NO",
        "" if ok else " -> " + str(errs[0].message)[:160]))

# the two fixtures must also validate against the schema
import check_schema_v3 as ck
for f in ("fixture_ecosystem.json", "fixture_per_seller.json"):
    rec = json.load(open(f, encoding="utf-8"))
    errs = list(v.iter_errors(rec))
    ok = not errs
    all_ok = all_ok and ok
    print("fixture %s validates: %s%s" % (f, "YES" if ok else "NO",
          "" if ok else " -> " + str(errs[0].message)[:160]))

print("VALIDATE v3.3.4: %s" % ("ALL PASS" if all_ok else "FAILURES"))
sys.exit(0 if all_ok else 1)
