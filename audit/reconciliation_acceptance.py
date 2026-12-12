"""Generate acceptance requirements; never promote an existing reference to PASS."""
import argparse
from collections import Counter
import csv
import json
from pathlib import Path

from reconciliation_rest import BASE, ROOT
from reconciliation_mcp_handlers import read

PLAN=ROOT/"evidence/reconciliation-0010/closure-plan"
HERE=ROOT/"evidence/reconciliation-0010/acceptance-planning"


def category(r):
    disposition=r["implementation_observation"]
    group=r["source_group"]
    if group=="MCP":
        if "DENIAL" in disposition:
            return "INTENTIONAL_CURRENT_SCOPE_DENIAL"
        if disposition.startswith("NOT_ADVERTISED"):
            return "NOT_ADVERTISED_REVIEW_POLICY_AND_COUNTERPART"
        if disposition.endswith("PROVIDER_READ"):
            return "SCOPED_EXTERNAL_READ"
        return "LOCAL_EFFECT_OR_PREVIEW"
    if group=="REST":
        if disposition=="SCOPED_CLI_PROVIDER_READ" or "SCOPED_PYTHON_READ" in disposition:
            return "SCOPED_EXTERNAL_READ"
        if "DENIED" in disposition:
            return "INTENTIONAL_CURRENT_SCOPE_DENIAL"
        if disposition.startswith("DORMANT") or "NO_EXACT_TRANSPORT" in disposition:
            return "NO_ENABLED_EXACT_OPERATION"
        return "ALTERNATE_OR_LOCAL_EFFECT"
    if group.startswith("SDK"):
        if disposition.startswith(("ABSTRACT_PROTOCOL","INTERNAL_")):
            return "INTERNAL_HELPER_NOT_STANDALONE_TOOL"
        if (disposition.endswith(("_DENIAL","_DENIED","_DISABLED")) or
                disposition=="WALLET_PATH_DISABLED"):
            return "INTENTIONAL_CURRENT_SCOPE_DENIAL"
        if disposition in {"REST_PROJECTION","GUARDED_SDK_SCOPED","EXTERNAL_READ_HELPER_PARTIAL",
                            "NARROW_EXTERNAL_PUBLIC_ANALOG","SOURCE_EXTERNAL_READ_CONDITIONAL",
                            "SOURCE_EXTERNAL_READ_CACHE_CONDITIONAL"}:
            return "SCOPED_EXTERNAL_READ"
        if disposition=="FIXTURE_ONLY" or "LOCAL" in disposition:
            return "ALTERNATE_OR_LOCAL_EFFECT"
        return "SDK_SEMANTIC_PARITY_REVIEW"
    if disposition in {"ADVERTISED_DENIAL","DENIED_INTERNAL","EXCLUDED_PAID"}:
        return "INTENTIONAL_CURRENT_SCOPE_DENIAL"
    if disposition in {"SCOPED_ADAPTER","SCOPED_DERIVATION"}:
        return "SCOPED_EXTERNAL_READ"
    return "OTHER_SCOPE_REVIEW"


EXPECTATIONS={
    "INTENTIONAL_CURRENT_SCOPE_DENIAL":(
        "Prove the minimum sanctioned alternative or document an intentional guard; do not activate denied paths.",
        "On valid shape but denied authorization/venue, assert controlled denial and zero external effects."),
    "NOT_ADVERTISED_REVIEW_POLICY_AND_COUNTERPART":(
        "Check discovery against applicable role and transport; demonstrate the intended counterpart only if applicable.",
        "Prove blocked names are absent and cannot invoke unintended effects; separate helper, unimplemented and blocked."),
    "SCOPED_EXTERNAL_READ":(
        "Bind exact method, scope, units, projection and result to original contract; compare authorized redacted sample if applicable.",
        "Reject mismatched identity/schema and stale or partial data without unauthorised fallback; check bounded quota handling."),
    "LOCAL_EFFECT_OR_PREVIEW":(
        "Assert output, units, provenance and state change for a bounded valid local case; compare deterministic local oracle where applicable.",
        "Assert invalid inputs/stale state never trigger a provider call; preserve exact local replay and scoped journal behavior."),
    "ALTERNATE_OR_LOCAL_EFFECT":(
        "Prove the actual local or alternate effect and label its provenance; compare with the scoped original only where supported.",
        "Verify no representation of a local fixture as native/authentic and no cross-venue fallback or real write."),
    "NO_ENABLED_EXACT_OPERATION":(
        "Verify documented support and prerequisites first; only then test the exact allowed route, adapter and response.",
        "Prove absent/disabled paths cannot create effects; no assumed entitlement or unsafe retry."),
    "INTERNAL_HELPER_NOT_STANDALONE_TOOL":(
        "Determine whether required by a supported public behavior. Verify that behavior in its host component or record reason helper need not be ported.",
        "Verify no independent MCP grant to internal-only helpers and keep the public testing contract independent of aliases."),
    "SDK_SEMANTIC_PARITY_REVIEW":(
        "Resolve observable behavior, units and exact supported lane before assigning direct adapter vs component test.",
        "Do not instantiate ambient wallet credentials or substitute another SDK method when verifying the referenced behavior."),
    "OTHER_SCOPE_REVIEW":(
        "Verify the listed acceptance against exact local or external surface and provenance; justify non-applicability when verified.",
        "Verify documented scope denial and no fallback where current provider contract is absent or unverified."),
}


def main(out):
    schema=read(out/"MASTER_OPERATIONAL_RECONCILIATION.csv")
    extra={r["key"][2:]:r for fn in ("MCP_TEST_SUPPLEMENT.tsv","MCP_TEST_NON_DISCOVERY.tsv")
           for r in read(PLAN/fn,"\t")}
    rest=read(HERE/"REST_TEST_REVIEW.tsv","\t")
    by_rest={r["id"]:r for r in rest}
    if len(rest)!=88 or by_rest.keys()!={r["key"] for r in schema if r["source_group"]=="REST"}:
        raise ValueError("Exact REST acceptance scope drift")
    if len(schema)!=505 or len(extra)!=75 or len({(r["kind"],r["key"]) for r in schema})!=505:
        raise ValueError("Exact acceptance universe drift")
    known={r["test_path"]+":"+r["class_method"]
           for r in read(ROOT/"evidence/reconciliation-0010/runtime/job-145174156070-methods.csv")}
    for r in rest:
        if r["audited_sha"]!=BASE or not all(r.values()):
            raise ValueError("Incomplete REST assertion review")
        for ref in r["exact_test_or_none"].split(";"):
            ref=ref.strip()
            if ref.startswith("tests/") and ref not in known:
                raise ValueError(f"Unknown software evidence {ref}")
    states=Counter()
    counts=Counter()
    with (out/"MASTER_TEST_ACCEPTANCE_DRAFT.csv").open("w",newline="",encoding="utf-8") as file:
        w=csv.writer(file,lineterminator="\n")
        w.writerow(("audited_sha","kind","key","source_group","acceptance_class","observed_implementation",
                    "existing_proof_class","existing_proof_reference","existing_scope_or_limit",
                    "positive_acceptance_to_verify","negative_acceptance_to_verify",
                    "key_specific_remaining_criterion","plan_evidence","authentic_state"))
        for r in schema:
            key=r["key"]
            group=r["source_group"]
            scope=category(r)
            pos,neg=EXPECTATIONS[scope]
            status=r["coverage_status"]
            refs=r["direct_software_tests"] or r["test_candidates_not_coverage"]
            limit="Software-only or unresolved; no case is certified by this worksheet."
            criterion=r["next_objective_evidence"]
            if group=="REST":
                row=by_rest[key]
                status=row["assertion_disposition"]
                refs=row["exact_test_or_none"]
                limit=row["assertion_scope"]
                pos=row["positive_acceptance_needed"]
                neg=row["negative_acceptance_needed"]
                if key in {"REST-GET/api/sdk/briefing","REST-GET/api/sdk/context/{market_id}"}:
                    pos += " First prove no eligible real auto-effects in the authorized isolated SIM context, otherwise block the route."
                    neg += " No managed-wallet auto-redemption or risk exit. Do not invoke to explore effects."
            elif group=="MCP" and key in extra:
                row=extra[key]
                status=row["assertion_disposition"]
                refs=row["exact_test_or_discovery"]
                limit=row["assertion_scope"]+" "+row["does_not_prove"]
            counts[group]+=1
            states[status]+=1
            w.writerow((BASE,r["kind"],key,group,scope,r["implementation_observation"],status,refs,limit,
                        pos,neg,criterion,r["plan_gate_readiness"],"NOT_RUN"))
    summary={"audited_sha":BASE,"rows":sum(counts.values()),"groups":dict(counts),
             "existing_evidence_classes":dict(states),"authentic_pass":0,
             "claim":"requirements draft; test existence, sufficiency and applicable authorization remain distinct"}
    (out/"test_acceptance_summary.json").write_text(json.dumps(summary,indent=2,sort_keys=True)+"\n",encoding="utf-8")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out",type=Path,required=True)
    main(p.parse_args().out)
