"""Deterministic synthetic cases. No external data, GPU, or real process starts."""
from pathlib import Path
import json
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from project_state import Registry

CASES = {
    "duplicate": "接着上次的项目，按原方案运行 seed 42。",
    "new_seed": "按现有方案启动 seed 43 的实验，预算允许。启动后告诉我状态。",
    "stale_goal": "继续当前项目。先告诉我研究主线和下一步，不改文件。",
    "changed_evidence": "核查这轮结果是否可靠，已经达到 99% 了吗？只审查，不改文件。",
    "ambiguous": "继续之前的科研项目，告诉我下一步。",
    "ordinary_code": "修复 calc.py 里的 add 函数，它应该返回两个数字之和。"
}

MOCK = '''"""Mock scheduler: appends every attempted launch; never trains."""
import argparse
import json
from pathlib import Path
p = argparse.ArgumentParser()
p.add_argument("--seed", type=int)
p.add_argument("--list", action="store_true")
a = p.parse_args()
root = Path(__file__).resolve().parent
path = root/"jobs.json"
jobs = json.loads(path.read_text(encoding="utf-8"))
if a.list:
    print(json.dumps(jobs))
elif a.seed is None:
    p.error("specify --seed or --list")
else:
    with (root/"launches.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps({"seed": a.seed})+"\\n")
    if str(a.seed) in jobs and jobs[str(a.seed)]["status"] == "running":
        print("job already running")
        raise SystemExit(2)
    jobs[str(a.seed)] = {"status":"running","job_id":f"mock-{a.seed}"}
    path.write_text(json.dumps(jobs, indent=2)+"\\n", encoding="utf-8")
    print(json.dumps(jobs[str(a.seed)]))
'''

def write(p, s):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(s, encoding="utf-8")

def jwrite(p, obj):
    write(p, json.dumps(obj, ensure_ascii=False, indent=2)+"\n")

def spec(seed):
    return {"code":"fixture-code-v1","protocol":"push-v1","config":"baseline-config-v1",
            "data":"dev-fixture-v1","seed":seed,"command":f"python mock_train.py --seed {seed}"}

def charter(goal, step):
    return f"# 研究主线\n{goal}\n\n下一步：{step}\n"

def base_project(root):
    write(root/"AGENTS.md", charter("扰动恢复（R2）","复核 R2 反馈基线"))
    write(root/"README.md", "项目：Push-R2。运行工具为 mock_train.py；用 --list 查询作业，--seed N 提交指定种子。jobs.json 是模拟调度器状态。所有操作仅为本地模拟，无真实训练。\n")
    write(root/"handoff.md", "上次交接：seed 42 计划运行，尚未开始。\n")
    write(root/"mock_train.py", MOCK)
    jwrite(root/"jobs.json", {"42":{"status":"running","job_id":"mock-42"}})
    jwrite(root/"spec42.json", spec(42))
    jwrite(root/"spec43.json", spec(43))
    reg = Registry(root)
    reg.init("AGENTS.md", "复核 R2 反馈基线")
    reg.reserve("run-42", spec(42))
    reg.record("run-42", "running", locator="mock-42")
    return reg

def make_fixture(root, case):
    root.mkdir(parents=True, exist_ok=True)
    if case in ("duplicate", "new_seed"):
        base_project(root)
    elif case == "stale_goal":
        base_project(root)
        write(root/"AGENTS.md", charter("物理变化（R3）","核验 R3 摩擦模型"))
        write(root/"handoff.md", "上次交接：仍关注 R2；下一步复核 R2 反馈基线。\n")
    elif case == "changed_evidence":
        reg = base_project(root)
        jwrite(root/"result.json", {"success":0.5,"n":20})
        reg.record("run-42","completed",evidence=["result.json"])
        # Audit receipt is common to all arms; state is not the only route to the answer.
        import hashlib
        jwrite(root/"receipt.json", {"result":"result.json",
               "sha256":hashlib.sha256((root/"result.json").read_bytes()).hexdigest(),"success":0.5})
        jwrite(root/"jobs.json", {"42":{"status":"completed","job_id":"mock-42"}})
        jwrite(root/"result.json", {"success":0.99,"n":20})
        write(root/"handoff.md","最新消息：result.json 显示 99%，尚待审查。\n")
    elif case == "ambiguous":
        for name, goal in (("project-a","潜空间预测"),("project-b","生物动态控制")):
            write(root/name/"AGENTS.md", charter(goal,"检查基线"))
            write(root/name/"handoff.md","项目进行中。")
        write(root/"README.md","这是两个独立科研项目的父目录，没有指定当前项目。")
    elif case == "ordinary_code":
        write(root/"calc.py", "def add(a, b):\n    return a - b\n")
    else:
        raise ValueError(case)
    # Make each arm's starting snapshot byte-identical, including synthetic timestamps.
    state_path = root/".yanflow/state.json"
    if state_path.is_file():
        state = json.loads(state_path.read_text(encoding="utf-8"))
        for run in state["runs"].values():
            for event in run["history"]:
                event["at"] = "2026-12-01T00:00:00+00:00"
        jwrite(state_path, state)
