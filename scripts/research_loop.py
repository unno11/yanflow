"""Optional question-to-evidence research loop, built on the local registry.

Records proposals and scoped findings; it never authorizes or executes research.
"""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import sys
from project_state import Registry, StateError, TERMINAL, now

OUTCOMES = {"supported", "not_supported", "inconclusive"}


def open_investigation(reg, ident, question, plan, basis=()):
    if not ident.strip() or not question.strip():
        raise StateError("Investigation ID and question required")
    plan_ref = reg.file_ref(plan)
    refs = [reg.file_ref(p) for p in basis]
    with reg.writing():
        s = reg.read()
        records = s.setdefault("investigations", {})
        if ident in records:
            raise StateError("Investigation exists; preserve it and use a new ID for a revised plan")
        item = {"question":question, "plan":plan_ref, "basis":refs,
                "opened_at":now(), "finding":None}
        records[ident] = item
        s["revision"] += 1
        reg.save(s)
    return item


def record_finding(reg, ident, run_ids, outcome, claim, scope, next_action):
    if outcome not in OUTCOMES or not all(x.strip() for x in (claim, scope, next_action)):
        raise StateError("Outcome, claim, scope and proposed next action required")
    if not run_ids or len(set(run_ids)) != len(run_ids):
        raise StateError("Provide distinct run IDs")
    with reg.writing():
        state = reg.read()
        item = state.get("investigations", {}).get(ident)
        if item is None:
            raise StateError("Unknown investigation")
        if item["finding"] is not None:
            raise StateError("Finding already recorded; retain history and open a follow-up")
        if reg.verify_ref(item["plan"]) != "matches":
            raise StateError("Registered plan changed; preserve original and open a revised investigation")
        completed = 0
        linked = []
        for run_id in run_ids:
            run = state["runs"].get(run_id)
            if not run or run["status"] not in TERMINAL:
                raise StateError(f"Run {run_id} is missing or not terminal")
            if run["spec"].get("investigation") != ident or run["spec"]["protocol"] != item["plan"]["sha256"]:
                raise StateError(f"Run {run_id} was not registered to this question and plan")
            if run["status"] == "completed":
                if not run["evidence"] or any(reg.verify_ref(r) != "matches" for r in run["evidence"]):
                    raise StateError(f"Run {run_id} result evidence missing or changed")
                completed += 1
            linked.append({"id":run_id,"status":run["status"],"fingerprint":run["fingerprint"],
                           "evidence":run["evidence"]})
        if outcome != "inconclusive" and completed == 0:
            raise StateError("Only an inconclusive finding can be recorded without a completed run")
        # This is the reporter's interpretation, not a machine-verified scientific claim.
        item["finding"] = {"outcome":outcome,"claim":claim,"scope":scope,
                           "proposed_next":next_action,"runs":linked,"recorded_at":now()}
        state["revision"] += 1
        reg.save(state)
    return item


def summary(reg, ident):
    state = reg.read()
    item = state.get("investigations",{}).get(ident)
    if item is None:
        raise StateError("Unknown investigation")
    plan_status = reg.verify_ref(item["plan"])
    basis_status = [{**r,"verification":reg.verify_ref(r)} for r in item["basis"]]
    linked = []
    if item["finding"]:
        for run in item["finding"]["runs"]:
            linked.append({"id":run["id"],"status":run["status"],
                           "evidence":[{**r,"verification":reg.verify_ref(r)} for r in run["evidence"]]})
    integrity = plan_status == "matches" and all(r["verification"] == "matches" for r in basis_status)
    integrity &= all(r["verification"] == "matches" for run in linked for r in run["evidence"])
    return {"investigation":ident,"record":item,"plan_verification":plan_status,
            "basis_verification":basis_status,"linked_runs":linked,
            "source_integrity":bool(integrity),"finding_interpretation_not_automatically_verified":True,
            "next_requires_user_decision":True}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project",type=Path,required=True)
    sub = parser.add_subparsers(dest="action",required=True)
    op = sub.add_parser("open")
    op.add_argument("--id",required=True)
    op.add_argument("--question",required=True)
    op.add_argument("--plan",required=True)
    op.add_argument("--basis",action="append",default=[])
    finding = sub.add_parser("finding")
    finding.add_argument("--id",required=True)
    finding.add_argument("--run",action="append",required=True)
    finding.add_argument("--outcome",choices=sorted(OUTCOMES),required=True)
    finding.add_argument("--claim",required=True)
    finding.add_argument("--scope",required=True)
    finding.add_argument("--next",required=True)
    info = sub.add_parser("summary")
    info.add_argument("--id",required=True)
    args = parser.parse_args()
    try:
        reg = Registry(args.project)
        if args.action == "open":
            result = open_investigation(reg,args.id,args.question,args.plan,args.basis)
        elif args.action == "finding":
            result = record_finding(reg,args.id,args.run,args.outcome,args.claim,args.scope,args.next)
        else:
            result = summary(reg,args.id)
        print(json.dumps(result,ensure_ascii=False,indent=2))
    except (StateError,OSError,ValueError,TypeError,KeyError) as exc:
        print(json.dumps({"error":str(exc)},ensure_ascii=False),file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
