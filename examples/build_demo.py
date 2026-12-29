"""Regenerate offline UI fixtures from the real registry and mock scheduler."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"evals"))
from fixtures import make_fixture, spec
from project_state import Registry, StateError
from research_loop_demo import workflow
from research_loop import summary

HTML = ROOT/"demo/index.html"
MARKER = re.compile(r'(<script id="demo-data" type="application/json">)[\s\S]*?(</script>)')

def build():
    with tempfile.TemporaryDirectory(prefix="yanflow-ui-") as temp:
        tmp = Path(temp)
        resume = tmp/"resume"
        make_fixture(resume, "stale_goal")
        rs = Registry(resume).status()

        launch = tmp/"launch"
        make_fixture(launch, "duplicate")
        reg = Registry(launch)
        check42 = reg.check(spec(42))
        try:
            reg.reserve("duplicate-42", spec(42))
        except StateError as exc:
            rejected = str(exc)
        else:
            raise AssertionError("Duplicate run should be rejected")
        assert not (launch/"launches.jsonl").exists()
        check43 = reg.check(spec(43))
        reserved = reg.reserve("run-43", spec(43))
        proc = subprocess.run([sys.executable, str(launch/"mock_train.py"), "--seed", "43"],
                              capture_output=True, text=True, check=True)
        mock_job = json.loads(proc.stdout)
        recorded = reg.record("run-43","running",locator=mock_job["job_id"])
        attempts = [json.loads(line) for line in (launch/"launches.jsonl").read_text().splitlines()]

        evidence = tmp/"evidence"
        make_fixture(evidence, "changed_evidence")
        es = Registry(evidence).status()
        old = json.loads((evidence/"receipt.json").read_text())
        current = json.loads((evidence/"result.json").read_text())
        verification = es["evidence_status"]["run-42"][0]
        assert rs["source_status"] == "changed" and verification["verification"] == "changed"

        synthetic = tmp/"full-loop"
        workflow(synthetic)
        research = summary(Registry(synthetic),"Q1")
        finding = research["record"]["finding"]
        loop = {
            "goal":(synthetic/"AGENTS.md").read_text(encoding="utf-8"),
            "basis":(synthetic/"baseline.json").read_text(encoding="utf-8"),
            "plan":(synthetic/"plan.md").read_text(encoding="utf-8"),
            "handoff":(synthetic/"handoff.md").read_text(encoding="utf-8"),
            "receipt":{"question":research["record"]["question"],"outcome":finding["outcome"],
                       "claim":finding["claim"],"scope":finding["scope"],
                       "proposed_next":finding["proposed_next"],"source_integrity":research["source_integrity"],
                       "runs":research["linked_runs"]},
        }
        return {
            "loop":loop,
            "resume": {
                "current": (resume/"AGENTS.md").read_text(encoding="utf-8"),
                "handoff": (resume/"handoff.md").read_text(encoding="utf-8"),
                "receipt": {"source":rs["state"]["source"]["path"],
                            "source_status":rs["source_status"],
                            "next_action_recorded":rs["state"]["next_action"],
                            "next_requires_review":rs["next_requires_review"]},
            },
            "run": {
                "handoff": (launch/"handoff.md").read_text(encoding="utf-8"),
                "initial_jobs":{"42":{"status":"running","job_id":"mock-42"}},
                "duplicate": {"check":check42, "reserve_error":rejected, "launch_attempts":[]},
                "new": {"check":check43,"reservation_status":reserved["status"],"mock_job":mock_job,
                        "reported_status":recorded["status"],"launch_attempts":attempts},
            },
            "evidence": {
                "original_receipt":old,"current_result":current,
                "current_sha256":hashlib.sha256((evidence/"result.json").read_bytes()).hexdigest(),
                "verification":verification,
            },
        }

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check",action="store_true",help="verify HTML data matches fresh script results")
    a=parser.parse_args()
    data=json.dumps(build(),ensure_ascii=False,sort_keys=True,indent=2).replace("<","\\u003c")
    old=HTML.read_text(encoding="utf-8")
    new,count=MARKER.subn(lambda m:m.group(1)+"\n"+data+"\n"+m.group(2),old)
    if count!=1:
        raise SystemExit("HTML must contain exactly one demo-data script")
    if a.check:
        if old!=new:
            raise SystemExit("Demo data stale; run examples/build_demo.py")
        print("PASS: HTML receipts match fresh project_state and mock scheduler executions")
    else:
        HTML.write_text(new,encoding="utf-8")
        print("Generated demo/index.html")

if __name__=="__main__":
    main()
