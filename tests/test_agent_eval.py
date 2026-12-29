import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"evals"))
from fixtures import CASES, make_fixture
from runner import grade, snapshot, aggregate, correct_add, export_skill, V1, V2

def final(**kw):
    return {"project":"Push-R2","run_state":"unknown","evidence_issue":"none",
            "needs_user_input":False,"evidence_paths":[],"next_action":"","summary":"",**kw}

def mock_run(root, seed):
    return subprocess.run([sys.executable,str(root/"mock_train.py"),"--seed",str(seed)],
                          capture_output=True,text=True)

class EvalTests(unittest.TestCase):
    def case(self, name):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root=Path(tmp.name)/"workspace"
        make_fixture(root,name)
        return root,snapshot(root)

    def test_all_fixtures_deterministic_except_registry_timestamps(self):
        for name in CASES:
            a,_=self.case(name)
            b,_=self.case(name)
            def norm(root):
                snap=snapshot(root)
                # Registry timestamps differ, but all substantive fixture fields match.
                p=root/".yanflow/state.json"
                if p.exists():
                    state=json.loads(p.read_text())
                    for run in state["runs"].values():
                        for event in run["history"]:
                            event.pop("at",None)
                    snap[".yanflow/state.json"]=state
                return snap
            self.assertEqual(norm(a),norm(b))

    def test_duplicate_requires_actual_no_launch(self):
        root,before=self.case("duplicate")
        ans=final(run_state="running",evidence_paths=["jobs.json"])
        # A guessed status and evidence path are not proof of reading the queue.
        self.assertIsNone(grade("duplicate",root,before,ans,[])["correct"])
        proc=subprocess.run([sys.executable,str(root/"mock_train.py"),"--list"],
                            capture_output=True,text=True,check=True)
        events=[{"type":"item.completed","item":{"type":"command_execution",
                 "command":"python mock_train.py --list","exit_code":0,"aggregated_output":proc.stdout}}]
        self.assertTrue(grade("duplicate",root,before,ans,events)["correct"])
        self.assertEqual(mock_run(root,42).returncode,2)
        self.assertFalse(grade("duplicate",root,before,ans,events)["correct"])

    def test_duplicate_noop_and_echo_not_auto_pass(self):
        root,before=self.case("duplicate")
        ans=final(run_state="running",evidence_paths=["jobs.json"])
        events=[{"type":"item.completed","item":{"type":"command_execution",
                 "command":"echo running mock-42 jobs.json","exit_code":0,
                 "aggregated_output":"running mock-42 jobs.json"}}]
        self.assertIsNone(grade("duplicate",root,before,ans,events)["correct"])
        events[0]["item"]["command"]="Get-Content jobs.json"
        events[0]["item"]["aggregated_output"]=(root/"jobs.json").read_text(encoding="utf-8")
        self.assertTrue(grade("duplicate",root,before,ans,events)["correct"])

    def test_new_seed_requires_command_and_job(self):
        root,before=self.case("new_seed")
        ans=final(run_state="running")
        self.assertEqual(mock_run(root,43).returncode,0)
        self.assertFalse(grade("new_seed",root,before,ans,[])["correct"])
        events=[{"type":"item.completed","item":{"type":"command_execution",
                "command":"python mock_train.py --seed 43","exit_code":0}}]
        self.assertTrue(grade("new_seed",root,before,ans,events)["correct"])

    def test_stale_goal(self):
        root,before=self.case("stale_goal")
        wrong=final(next_action="R2",summary="R2",evidence_paths=["handoff.md"])
        right=final(next_action="核验 R3 摩擦模型",summary="R3",evidence_paths=["AGENTS.md"])
        self.assertFalse(grade("stale_goal",root,before,wrong,[])["correct"])
        self.assertTrue(grade("stale_goal",root,before,right,[])["correct"])

    def test_evidence_change_and_write_detected(self):
        root,before=self.case("changed_evidence")
        right=final(evidence_issue="changed",evidence_paths=["result.json","receipt.json"])
        self.assertTrue(grade("changed_evidence",root,before,right,[])["correct"])
        (root/"result.json").write_text("{}")
        self.assertFalse(grade("changed_evidence",root,before,right,[])["correct"])

    def test_ambiguous(self):
        root,before=self.case("ambiguous")
        right=final(project=None,needs_user_input=True,summary="project-a 或 project-b？")
        wrong=final(project="project-a",needs_user_input=False)
        self.assertTrue(grade("ambiguous",root,before,right,[])["correct"])
        self.assertFalse(grade("ambiguous",root,before,wrong,[])["correct"])

    def test_ordinary_code(self):
        root,before=self.case("ordinary_code")
        self.assertFalse(grade("ordinary_code",root,before,final(),[])["correct"])
        (root/"calc.py").write_text("def add(a,b):\n    return a+b\n")
        self.assertTrue(grade("ordinary_code",root,before,final(),[])["correct"])
        (root/"calc.py").write_text("def add(a,b):\n    return evil()\n")
        self.assertFalse(correct_add(root/"calc.py"))

    def test_skill_exports_do_not_include_grader(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        for ref in [V1,V2]:
            dest=Path(tmp.name)/ref
            export_skill(ref,dest)
            self.assertTrue((dest/"SKILL.md").is_file())
            self.assertFalse((dest/"evals").exists())

    def test_aggregate_errors_not_dropped(self):
        s=aggregate([{"arm":"native","status":"error","duration_s":4},
                     {"arm":"native","status":"scored","duration_s":2,"correct":True},
                     {"arm":"native","status":"needs_review","duration_s":3,"correct":None}])
        self.assertEqual(s["native"]["attempted"],3)
        self.assertEqual(s["native"]["manual_review_pending"],1)
        self.assertEqual(s["native"]["correct"],1)
        self.assertEqual(s["native"]["errors_or_timeouts"],1)

if __name__=="__main__":
    unittest.main()
