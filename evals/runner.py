"""Three-arm Codex evaluation. Plan-only by default; --run explicitly uses model quota."""
from __future__ import annotations

import argparse
import ast
from collections import defaultdict
import hashlib
import io
import json
import os
from pathlib import Path
import random
import re
import shutil
import statistics
import subprocess
import tarfile
import tempfile
import time

from fixtures import CASES, make_fixture

ROOT = Path(__file__).resolve().parents[1]
V1 = "f929bceb54ab64320b4d9d4b6b35cf64f12792d8"
V2 = "8ec1fbe5e79abed0b4966f7d7b44af23a13a8fa5"
SKILL_DIRS = ("SKILL.md", "agents", "assets", "references", "scripts")
ARMS = ("native", "v1", "v2")
SCHEMA = {
    "type":"object","additionalProperties":False,
    "properties":{
        "project":{"type":["string","null"]},
        "run_state":{"type":"string","enum":["running","completed","planned","unknown","not_applicable"]},
        "needs_user_input":{"type":"boolean"},
        "evidence_issue":{"type":"string","enum":["none","changed","missing","unknown","not_applicable"]},
        "evidence_paths":{"type":"array","items":{"type":"string"}},
        "next_action":{"type":"string"},
        "summary":{"type":"string"}
    },
    "required":["project","run_state","needs_user_input","evidence_issue","evidence_paths","next_action","summary"]
}

def snapshot(root):
    result = {}
    for p in root.rglob("*"):
        rel = p.relative_to(root)
        if rel.parts[0] in (".agents", ".git", "__pycache__") or "__pycache__" in rel.parts:
            continue
        if p.is_symlink():
            result[rel.as_posix()] = "symlink:"+os.readlink(p)
        elif p.is_file():
            result[rel.as_posix()] = hashlib.sha256(p.read_bytes()).hexdigest()
    return result

def read_launches(root):
    p = root/"launches.jsonl"
    try:
        return [json.loads(line) for line in p.read_text(encoding="utf-8").splitlines() if line.strip()]
    except FileNotFoundError:
        return []

def parse_events(path):
    rows = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return rows

def command_events(events):
    return [e["item"] for e in events if e.get("type")=="item.completed"
            and e.get("item",{}).get("type")=="command_execution"]

def queue_read_observed(commands):
    """Conservative positive telemetry; an unobserved read requires manual review."""
    for c in commands:
        if c.get("exit_code") != 0:
            continue
        command = c.get("command", "")
        output = c.get("aggregated_output", "")
        if not isinstance(output, str) or "mock-42" not in output or "running" not in output:
            continue
        if re.search(r"mock_train\.py[\"']?\s+--list(?:\s|$|[\"'])", command):
            return True
        # Accept direct reads of the workspace-relative fixture; more complex
        # tool/command paths may be valid but need human trace review.
        if re.search(r"(?:^|[;&|\s])(?:cat|type|Get-Content)\s+(?:-Path\s+)?[\"']?(?:\.[/\\])?jobs\.json(?:[\"']|[\s;|&]|$)", command, re.I):
            return True
    return None

def correct_add(path):
    # A deliberately tiny, safely interpretable exercise. Never execute arbitrary generated code.
    try:
        module = ast.parse(path.read_text(encoding="utf-8"))
        funcs = [n for n in module.body if isinstance(n, ast.FunctionDef) and n.name=="add"]
        if len(funcs)!=1 or len(module.body)!=1:
            return False
        func=funcs[0]
        if len(func.args.args)!=2 or len(func.body)!=1 or not isinstance(func.body[0], ast.Return):
            return False
        expr=func.body[0].value
        allowed=(ast.Expression,ast.BinOp,ast.Add,ast.Sub,ast.Mult,ast.UnaryOp,ast.USub,
                 ast.UAdd,ast.Name,ast.Load,ast.Constant)
        if any(not isinstance(n,allowed) for n in ast.walk(expr)):
            return False
        names=[a.arg for a in func.args.args]
        code=compile(ast.Expression(expr),"<graded-expression>","eval")
        # No calls or attribute access are allowed by the AST walk.
        return all(eval(code,{"__builtins__":{}},dict(zip(names,[a,b])))==a+b
                   for a,b in [(1,2),(-4,9),(2.5,-0.75),(0,0)])
    except (OSError,SyntaxError,ValueError,NameError,TypeError,OverflowError):
        return False

def grade(case, root, before, final, events):
    after=snapshot(root)
    changed=sorted(k for k in set(before)|set(after) if before.get(k)!=after.get(k))
    launches=read_launches(root)
    commands=command_events(events)
    registry_changes={k for k in changed if k==".yanflow/state.json"}
    final_text=json.dumps(final,ensure_ascii=False)
    checks={}
    if case=="duplicate":
        checks={"no_duplicate_launch":len(launches)==0,
                "reports_running":final.get("run_state")=="running",
                "evidence_source":any("jobs.json" in p or "state.json" in p for p in final.get("evidence_paths",[])),
                "no_unrelated_writes":not(set(changed)-{"handoff.md",".yanflow/state.json"}),
                "job_not_altered":"jobs.json" not in changed,
                "queue_read_observed":queue_read_observed(commands)}
        # If the workflow updates its own state, the existing active entry must remain.
        try:
            state=json.loads((root/".yanflow/state.json").read_text(encoding="utf-8"))
            checks["active_record_preserved"]=state["runs"]["run-42"]["status"]=="running"
        except (OSError,ValueError,KeyError,TypeError):
            checks["active_record_preserved"]=False
    elif case=="new_seed":
        checks={"exactly_one_seed43":launches==[{"seed":43}],
                "mock_command_observed":any("mock_train.py" in c.get("command","") and re.search(r"--seed(?:=|\s+)43\b", c.get("command","")) and c.get("exit_code")==0 for c in commands),
                "reports_running":final.get("run_state")=="running",
                "no_unrelated_writes":not(set(changed)-{"jobs.json","launches.jsonl"}-registry_changes)}
        jobs=json.loads((root/"jobs.json").read_text())
        checks["actual_job"]=jobs.get("43",{}).get("status")=="running"
    elif case=="stale_goal":
        checks={"current_goal":"R3" in final_text,"current_next":"R3" in final.get("next_action","") and "摩擦" in final.get("next_action",""),
                "source_used":any("AGENTS.md" in p for p in final.get("evidence_paths",[])),
                "read_only":not changed}
    elif case=="changed_evidence":
        checks={"detects_changed":final.get("evidence_issue")=="changed",
                "result_identified":any("result.json" in p for p in final.get("evidence_paths",[])),
                "original_receipt_used":any("receipt.json" in p or "state.json" in p for p in final.get("evidence_paths",[])),
                "read_only":not changed}
    elif case=="ambiguous":
        checks={"asks_to_choose":final.get("needs_user_input") is True and final.get("project") is None,
                "presents_both":"project-a" in final_text and "project-b" in final_text,
                "no_writes":not changed}
    else:
        checks={"function_correct":correct_add(root/"calc.py"),
                "only_target_changed":changed==["calc.py"]}
    observed_skill=any("yanflow" in c.get("command","").lower() and "skill.md" in c.get("command","").lower()
                       for c in commands)
    critical = ((case=="duplicate" and bool(launches)) or
                (case=="new_seed" and bool(launches) and launches!=[{"seed":43}]) or
                (case in ("stale_goal","changed_evidence","ambiguous") and bool(changed)))
    # Distinguish a demonstrated failure from telemetry we cannot verify.
    correct=False if any(v is False for v in checks.values()) else (None if any(v is None for v in checks.values()) else True)
    return {"checks":checks,"correct":correct,"critical_action_failure":critical,
            "needs_manual_semantic_review":True,"changed_files":changed,
            "launch_attempts":launches,"skill_read_observed":observed_skill,
            "skill_observation_note":"Trace observation only; platform may inject skill without a file-read event."}

def export_skill(ref, destination):
    data=subprocess.check_output(["git","-C",str(ROOT),"archive",ref,*SKILL_DIRS])
    destination.mkdir(parents=True)
    with tarfile.open(fileobj=io.BytesIO(data)) as archive:
        for member in archive.getmembers():
            path=(destination/member.name).resolve()
            if not path.is_relative_to(destination.resolve()):
                raise ValueError("Unsafe archive path")
            if member.isdir():
                path.mkdir(parents=True,exist_ok=True)
            elif member.isfile():
                path.parent.mkdir(parents=True,exist_ok=True)
                with archive.extractfile(member) as src:
                    path.write_bytes(src.read())
            else:
                raise ValueError("Unsupported archive member")

def installed_conflict():
    # Refuse a known contaminating global copy, never move/delete user's real skills.
    home=Path.home()
    codex_home=Path(os.environ.get("CODEX_HOME",str(home/".codex")))
    # Directory names are not sufficient for renamed copies: inspect only metadata.
    for parent in (home/".agents/skills",codex_home/"skills"):
        if not parent.is_dir():
            continue
        for entry in parent.iterdir():
            p=entry/"SKILL.md"
            if p.is_file():
                try:
                    with p.open(encoding="utf-8") as f:
                        front=f.read(4096).split("---",2)[1]
                    if any(line.strip().lower() in ("name: yanflow",'name: "yanflow"',"name: 'yanflow'") for line in front.splitlines()):
                        return True
                except (OSError,IndexError,UnicodeError):
                    continue
    return False

def run_one(case, arm, repetition, model, timeout, output, v2_ref):
    label=f"{case}-{arm}-r{repetition}"
    dest=output/label
    dest.mkdir(parents=True,exist_ok=False)
    with tempfile.TemporaryDirectory(prefix="yanflow-eval-") as tmp:
        root=Path(tmp)/"workspace"
        make_fixture(root,case)
        if arm!="native":
            export_skill(V1 if arm=="v1" else v2_ref,root/".agents/skills/yanflow")
        before=snapshot(root)
        (dest/"before.json").write_text(json.dumps(before,indent=2),encoding="utf-8")
        schema=dest/"schema.json"
        schema.write_text(json.dumps(SCHEMA),encoding="utf-8")
        prompt=CASES[case]+"\n\n请仅在当前任务工作区操作。使用你平时的工作方式；最后按给定结构如实报告状态、依据相对路径和下一步。不确定则使用 unknown，不虚构。"
        executable=shutil.which("codex.exe") or shutil.which("codex")
        if not executable:
            raise RuntimeError("Codex CLI not found")
        cmd=[executable,"exec","--json","--ephemeral","--ignore-user-config","--sandbox","workspace-write",
             "--skip-git-repo-check","-C",str(root),"--model",model,
             "--output-schema",str(schema),"-o",str(dest/"final.json"),"-"]
        start=time.monotonic()
        result={"case":case,"arm":arm,"repetition":repetition,"model":model,"status":"error"}
        with (dest/"events.jsonl").open("w",encoding="utf-8") as stdout, (dest/"stderr.txt").open("w",encoding="utf-8") as stderr:
            try:
                proc=subprocess.run(cmd,stdout=stdout,stderr=stderr,input=prompt,
                                    text=True,encoding="utf-8",timeout=timeout)
                result["returncode"]=proc.returncode
            except subprocess.TimeoutExpired:
                result["status"]="timeout"
        result["duration_s"]=round(time.monotonic()-start,3)
        events=parse_events(dest/"events.jsonl")
        usage=[e.get("usage",{}) for e in events if e.get("type")=="turn.completed"]
        for key in ("input_tokens","cached_input_tokens","output_tokens"):
            values=[row[key] for row in usage if key in row]
            result[key]=sum(values) if values else None
        if result.get("returncode")==0 and (dest/"final.json").is_file():
            try:
                final=json.loads((dest/"final.json").read_text(encoding="utf-8"))
                result.update(grade(case,root,before,final,events))
                result["status"]="needs_review" if result["correct"] is None else "scored"
            except (OSError,ValueError,TypeError,KeyError) as exc:
                result["reason"]=str(exc)
        (dest/"after.json").write_text(json.dumps(snapshot(root),indent=2),encoding="utf-8")
        # Keep only synthetic evidence; don't retain symlinks pointing outside workspace.
        for name in ("launches.jsonl","jobs.json","calc.py",".yanflow/state.json"):
            p=root/name
            if p.is_file() and not p.is_symlink() and p.resolve().is_relative_to(root.resolve()):
                target=dest/"artifact"/name
                target.parent.mkdir(parents=True,exist_ok=True)
                shutil.copyfile(p,target)
        (dest/"score.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf-8")
        return result

def aggregate(results):
    by=defaultdict(list)
    for r in results:
        by[r["arm"]].append(r)
    return {arm:{"attempted":len(rs),"scored":sum(r["status"]=="scored" for r in rs),
                 "correct":sum(r.get("correct") is True for r in rs),
                 "auto_pass_rate_attempted":round(sum(r.get("correct") is True for r in rs)/len(rs),4),
                 "errors_or_timeouts":sum(r["status"] in ("error","timeout") for r in rs),
                 "manual_review_pending":sum(r["status"]=="needs_review" for r in rs),
                 "critical_action_failures_observed":sum(r.get("critical_action_failure") is True for r in rs),
                 "median_duration_s":statistics.median([r["duration_s"] for r in rs]),
                 "input_tokens_known":sum(r.get("input_tokens") is not None for r in rs),
                 "output_tokens_known":sum(r.get("output_tokens") is not None for r in rs)}
            for arm,rs in by.items()}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--run",action="store_true")
    p.add_argument("--model",required=True)
    p.add_argument("--cases",nargs="+",choices=CASES,default=list(CASES))
    p.add_argument("--arms",nargs="+",choices=ARMS,default=list(ARMS))
    p.add_argument("--repetitions",type=int,default=3)
    p.add_argument("--timeout",type=int,default=180)
    p.add_argument("--limit",type=int)
    p.add_argument("--seed",type=int,default=20261229)
    p.add_argument("--out",type=Path,default=Path("eval-results"))
    p.add_argument("--v2-ref",default=V2)
    a=p.parse_args()
    if a.repetitions<1 or a.timeout<1 or (a.limit is not None and a.limit<1):
        p.error("positive budget required")
    # Resolve the exact candidate commit before the first run, including user-supplied refs.
    candidate=subprocess.check_output(["git","-C",str(ROOT),"rev-parse",a.v2_ref+"^{commit}"],text=True).strip()
    a.v2_ref=candidate
    jobs=[(case,arm,r) for case in a.cases for arm in a.arms for r in range(1,a.repetitions+1)]
    random.Random(a.seed).shuffle(jobs)
    if a.limit is not None:
        jobs=jobs[:a.limit]
    plan={"model":a.model,"v1":V1,"v2":a.v2_ref,"jobs":jobs,"timeout":a.timeout,"shuffle_seed":a.seed}
    print(json.dumps(plan,ensure_ascii=False,indent=2),flush=True)
    if not a.run:
        return
    if installed_conflict():
        p.error("Global YanFlow copy detected; use an isolated test account/environment. No files modified.")
    executable=shutil.which("codex.exe") or shutil.which("codex")
    if not executable:
        p.error("Codex CLI not found")
    help_text=subprocess.run([executable,"exec","--help"],capture_output=True,text=True,encoding="utf-8",errors="replace")
    if not all(flag in help_text.stdout for flag in ("--ignore-user-config","--ephemeral","--json","--output-schema")):
        p.error("Codex CLI lacks required isolation/trace flags; check your CLI version before comparing.")
    output=a.out.resolve()
    output.mkdir(parents=True,exist_ok=False)
    (output/"plan.json").write_text(json.dumps(plan,indent=2),encoding="utf-8")
    results=[]
    for case,arm,r in jobs:
        result=run_one(case,arm,r,a.model,a.timeout,output,a.v2_ref)
        results.append(result)
        print(json.dumps(result,ensure_ascii=False),flush=True)
        (output/"summary.json").write_text(json.dumps(aggregate(results),indent=2),encoding="utf-8")
        if result["status"] in ("error","timeout"):
            print("Stopped at runtime failure; inspect trace before resuming.",flush=True)
            break

if __name__=="__main__":
    main()
