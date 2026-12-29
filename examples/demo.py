"""Run a deterministic, synthetic workflow demo without any model/API or real training."""
from pathlib import Path
import json
import subprocess
import sys
import tempfile

CLI = Path(__file__).resolve().parents[1] / "scripts" / "project_state.py"


def main():
    with tempfile.TemporaryDirectory(prefix="yanflow-demo-") as tmp:
        project = Path(tmp)
        (project / "AGENTS.md").write_text(
            "# 研究目标\n验证新模型能否改善受扰推物恢复。\n下一步：复核固定基线。\n",
            encoding="utf-8")
        spec = project / "spec.json"
        spec.write_text(json.dumps({
            "code": "synthetic-fixture-v1", "protocol": "push-dev-v1",
            "config": {"controller": "baseline"}, "data": "synthetic-dev-01",
            "seed": 42, "command": "illustrative only: python train.py --seed 42"
        }), encoding="utf-8")

        def call(*args, expected=0):
            proc = subprocess.run([sys.executable, str(CLI), "--project", str(project), *args],
                                  capture_output=True, text=True, encoding="utf-8")
            assert proc.returncode == expected, proc.stderr
            return json.loads(proc.stdout if expected == 0 else proc.stderr)

        call("init", "--source", "AGENTS.md", "--next", "复核固定基线")
        call("reserve", "--id", "baseline-42", "--spec", str(spec))
        duplicate = call("reserve", "--id", "agent-b-42", "--spec", str(spec), expected=2)
        print("01 换会话后，重复登记被识别：", duplicate["error"])
        call("record", "--id", "baseline-42", "--status", "running", "--locator",
             "synthetic-fixture:job-42")
        (project / "result.json").write_text('{"synthetic":true,"success":0.5}', encoding="utf-8")
        call("record", "--id", "baseline-42", "--status", "completed", "--evidence", "result.json")
        fresh = call("status")
        print("02 接续：", fresh["state"]["next_action"],
              "；登记状态：", fresh["state"]["runs"]["baseline-42"]["status"],
              "；证据：", fresh["evidence_status"]["baseline-42"][0]["verification"])
        (project / "result.json").write_text('{"synthetic":true,"success":0.99}', encoding="utf-8")
        (project / "AGENTS.md").write_text("# 研究目标\n新目标待人工确认\n", encoding="utf-8")
        changed = call("status")
        print("03 发现来源变化：", changed["source_status"],
              "；证据变化：", changed["evidence_status"]["baseline-42"][0]["verification"])
        assert changed["next_requires_review"]
        print("PASS：合成数据演示，不涉及真实训练、在线 Agent 或产品效果测量。")


if __name__ == "__main__":
    main()
