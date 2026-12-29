from pathlib import Path
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"scripts"))
sys.path.insert(0,str(ROOT/"examples"))
from project_state import Registry, StateError
from research_loop import open_investigation, record_finding, summary
from research_loop_demo import workflow, prepare, verify_run
from toy_dynamics import run


class LoopTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)/"project"
        self.root.mkdir()
        (self.root/"AGENTS.md").write_text("Question",encoding="utf-8")
        (self.root/"plan.md").write_text("Plan A",encoding="utf-8")
        (self.root/"baseline.json").write_text("{}",encoding="utf-8")
        self.reg=Registry(self.root)
        self.reg.init("AGENTS.md","Run planned diagnostic")
        opened=open_investigation(self.reg,"q","Does it improve?","plan.md",["baseline.json"])
        self.spec={"investigation":"q","protocol":opened["plan"]["sha256"],"code":"x",
                   "config":"x","data":"d","seed":1,"command":"python train.py"}

    def completed(self):
        self.reg.reserve("r",self.spec)
        (self.root/"result.json").write_text('{"error":1}',encoding="utf-8")
        self.reg.record("r","completed",evidence=["result.json"])

    def finding(self,outcome="supported"):
        return record_finding(self.reg,"q",["r"],outcome,"Observed result","Limited domain","Discuss next")

    def test_duplicate_question_preserved(self):
        with self.assertRaises(StateError):
            open_investigation(self.reg,"q","New question","plan.md")
        self.assertEqual(self.reg.read()["investigations"]["q"]["question"],"Does it improve?")

    def test_complete_chain_and_change_detection(self):
        self.completed()
        self.finding()
        info=summary(self.reg,"q")
        self.assertTrue(info["source_integrity"])
        self.assertTrue(info["next_requires_user_decision"])
        self.assertTrue(info["finding_interpretation_not_automatically_verified"])
        self.assertEqual(self.reg.read()["next_action"],"Run planned diagnostic")
        (self.root/"result.json").write_text("changed",encoding="utf-8")
        self.assertFalse(summary(self.reg,"q")["source_integrity"])
        with self.assertRaises(StateError):
            self.finding()

    def test_plan_change_before_finding_rejected(self):
        self.completed()
        (self.root/"plan.md").write_text("altered",encoding="utf-8")
        with self.assertRaises(StateError):
            self.finding()

    def test_unrelated_run_cannot_support_question(self):
        self.reg.reserve("r",{**self.spec,"protocol":"different"})
        (self.root/"result.json").write_text("{}",encoding="utf-8")
        self.reg.record("r","completed",evidence=["result.json"])
        with self.assertRaises(StateError):
            self.finding()

    def test_failed_is_inconclusive_not_support(self):
        self.reg.reserve("r",self.spec)
        self.reg.record("r","failed",reason="error")
        with self.assertRaises(StateError):
            self.finding()
        self.finding("inconclusive")
        self.assertEqual(summary(self.reg,"q")["record"]["finding"]["outcome"],"inconclusive")

    def test_changed_result_rejected_before_finding(self):
        self.completed()
        (self.root/"result.json").write_text("changed",encoding="utf-8")
        with self.assertRaises(StateError):
            self.finding()

    def test_prepare_is_unexecuted(self):
        p=self.root/"prepared"
        prepare(p)
        self.assertTrue((p/"baseline.json").is_file())
        self.assertFalse((p/"plan.md").exists())
        self.assertFalse((p/".yanflow").exists())
        self.assertFalse(list(p.glob("result-*.json")))

    def test_toy_reproducible_and_pair_matched(self):
        r1,r2=run(101),run(101)
        self.assertEqual(r1,r2)
        verify_run(r1)

    def test_real_cpu_workflow(self):
        p=self.root/"demo"
        report=workflow(p)
        self.assertIn("0.0294",report)
        self.assertTrue((p/"handoff.md").is_file())
        state=Registry(p).read()
        self.assertEqual(len(state["runs"]),3)
        self.assertTrue(all(x["status"]=="completed" for x in state["runs"].values()))
        self.assertTrue(summary(Registry(p),"Q1")["source_integrity"])
        self.assertEqual(len(list(p.glob("result-*.json"))),3)

if __name__=="__main__":
    unittest.main()
