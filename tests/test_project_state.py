import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from project_state import Registry, StateError, fingerprint
from init_project import initialize

SPEC = {"code":"commit-42","protocol":"v1","config":{"lr":0.01},
        "data":"train-manifest-1","seed":42,"command":"python train.py --seed 42"}


class StateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "研究项目"
        self.root.mkdir()
        (self.root/"AGENTS.md").write_text("研究目标", encoding="utf-8")
        self.reg = Registry(self.root)

    def setup_registry(self):
        self.reg.init("AGENTS.md", "核验实验")

    def test_status_missing_is_read_only(self):
        with self.assertRaises(StateError):
            self.reg.status()
        self.assertFalse((self.root/".yanflow").exists())

    def test_init_preserves_existing_and_detects_source_change(self):
        self.setup_registry()
        original = self.reg.path.read_bytes()
        with self.assertRaises(StateError):
            self.reg.init("AGENTS.md", "覆盖")
        self.assertEqual(original, self.reg.path.read_bytes())
        (self.root/"AGENTS.md").write_text("更新", encoding="utf-8")
        self.assertTrue(self.reg.status()["next_requires_review"])
        self.reg.set_next("核验新实验", "确认新方案", 0)
        self.assertFalse(self.reg.status()["next_requires_review"])
        with self.assertRaises(StateError):
            self.reg.set_next("旧写入", "过时", 0)

    def test_fingerprint_is_order_invariant_and_seed_sensitive(self):
        self.assertEqual(fingerprint(SPEC), fingerprint(dict(reversed(list(SPEC.items())))))
        self.assertNotEqual(fingerprint(SPEC), fingerprint({**SPEC, "seed":43}))
        with self.assertRaises(StateError):
            fingerprint({"code":"x"})

    def test_duplicate_active_and_intentional_repeat(self):
        self.setup_registry()
        self.reg.reserve("a", SPEC)
        self.assertEqual(self.reg.check(SPEC)["matching"][0]["id"], "a")
        with self.assertRaises(StateError):
            self.reg.reserve("b", SPEC, "a", "重复")
        self.reg.record("a", "failed", reason="退出")
        with self.assertRaises(StateError):
            self.reg.reserve("b", SPEC)
        self.reg.reserve("b", SPEC, "a", "授权复测")
        self.reg.reserve("c", {**SPEC, "seed":43})
        self.assertEqual(self.reg.read()["runs"]["a"]["status"], "failed")

    def test_running_and_completion_require_evidence(self):
        self.setup_registry()
        self.reg.reserve("a", SPEC)
        with self.assertRaises(StateError):
            self.reg.record("a", "running")
        self.reg.record("a", "running", locator="host:test-job")
        with self.assertRaises(StateError):
            self.reg.record("a", "completed")
        result = self.root/"result.json"
        result.write_text('{"accuracy":0.5}')
        self.reg.record("a", "completed", evidence=["result.json"])
        self.assertEqual(self.reg.status()["evidence_status"]["a"][0]["verification"], "matches")
        result.write_text('{"accuracy":0.6}')
        self.assertEqual(self.reg.status()["evidence_status"]["a"][0]["verification"], "changed")
        result.unlink()
        self.assertEqual(self.reg.status()["evidence_status"]["a"][0]["verification"], "missing")
        with self.assertRaises(StateError):
            self.reg.record("a", "failed", reason="覆盖")

    def test_external_evidence_rejected(self):
        self.setup_registry()
        self.reg.reserve("a", SPEC)
        external = self.root.parent/"external.json"
        external.write_text("{}")
        with self.assertRaises((StateError, OSError)):
            self.reg.record("a", "completed", evidence=[str(external)])
        self.assertEqual(self.reg.read()["runs"]["a"]["status"], "reserved")

    def test_concurrent_reservation_only_one_succeeds(self):
        self.setup_registry()
        def claim(i):
            try:
                Registry(self.root).reserve(str(i), SPEC)
                return True
            except StateError:
                return False
        with ThreadPoolExecutor(max_workers=8) as ex:
            result = list(ex.map(claim, range(8)))
        self.assertEqual(sum(result), 1)
        self.assertEqual(len(self.reg.read()["runs"]), 1)

    def test_busy_lock_keeps_state(self):
        self.setup_registry()
        before = self.reg.path.read_bytes()
        self.reg.lock.mkdir()
        with self.assertRaises(StateError):
            self.reg.reserve("a", SPEC)
        self.assertEqual(before, self.reg.path.read_bytes())

    def test_cli_workflow(self):
        script = Path(__file__).resolve().parents[1]/"scripts/project_state.py"
        def cli(*args):
            return subprocess.run([sys.executable, str(script), "--project", str(self.root), *args],
                                  text=True, capture_output=True)
        self.assertEqual(cli("init", "--source", "AGENTS.md", "--next", "接续").returncode, 0)
        spec = self.root/"spec.json"
        spec.write_text(json.dumps(SPEC))
        self.assertEqual(cli("reserve", "--id", "a", "--spec", str(spec)).returncode, 0)
        self.assertNotEqual(cli("reserve", "--id", "b", "--spec", str(spec)).returncode, 0)
        self.assertTrue(json.loads(cli("status").stdout)["run_status_is_recorded_not_live"])

    def test_init_parallel_directories_rejected(self):
        (self.root/"experiment").mkdir()
        (self.root/"experiments").mkdir()
        with self.assertRaises(ValueError):
            initialize(project_dir=self.root)
        self.assertFalse((self.root/"handoff.md").exists())

    def test_init_nested_symlink_rejected_without_writing(self):
        external = self.root.parent/"external"
        external.mkdir()
        try:
            (self.root/"experiment").symlink_to(external, target_is_directory=True)
        except OSError:
            self.skipTest("Symlink creation unavailable")
        with self.assertRaises(ValueError):
            initialize(project_dir=self.root)
        self.assertFalse((external/"results.md").exists())
        self.assertFalse((self.root/"handoff.md").exists())


if __name__ == "__main__":
    unittest.main()
