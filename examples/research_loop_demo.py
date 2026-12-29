"""Execute one complete synthetic research project, then generate a durable handoff."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import statistics
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"scripts"))
from project_state import Registry
from research_loop import open_investigation, record_finding, summary
from toy_dynamics import run, metrics

SEEDS=(101,202,303)
QUESTION="同一当前状态与动作下，历史交互是否提供额外的动力学信息？"


def write(path, content):
    path.write_text(content,encoding="utf-8")


def verify_run(result):
    rows=result["rows"]
    assert result["train_seed"]!=result["test_seed"] and len(rows)==2*result["pairs"]
    for i in range(0,len(rows),2):
        left,right=rows[i:i+2]
        assert left["pair"]==right["pair"] and left["v"]==right["v"] and left["u"]==right["u"]
        assert left["current_only"]==right["current_only"]
    for key in ("current_only","true_history","swapped_history"):
        actual=statistics.mean(abs(r[key]-r["target"]) for r in rows)
        assert abs(actual-result["metrics"][key]["mae"])<1e-12
        assert abs(metrics(rows,key)["rmse"]-result["metrics"][key]["rmse"])<1e-12


def prepare(project):
    """Only create project entrance, historical evidence and candidate experiment code."""
    project.mkdir(parents=True,exist_ok=False)
    write(project/"AGENTS.md","# 研究目标\n检验历史交互能否改善隐式物理动力学预测。\n本项目仅为合成一维动力学诊断。\n")
    old=run(17,32)
    verify_run(old)
    write(project/"baseline.json",json.dumps({"synthetic":True,"seed":17,
          "current_only_mae":old["metrics"]["current_only"]["mae"],
          "example":old["rows"][:2]},indent=2))
    shutil.copyfile(Path(__file__).with_name("toy_dynamics.py"),project/"experiment.py")
    write(project/"handoff.md","历史基线已计算并保存在 baseline.json。候选数值实验代码 experiment.py 尚未用于本轮验证。可以分析并在用户明确允许时开展少量 CPU 实验；无真实服务器任务。")
    return old


def workflow(project):
    old=prepare(project)
    write(project/"plan.md","""# Q1 合成动力学诊断（示例已授权）
疑问：相同当前速度及未来动作时，物理阻尼差异能否通过真实历史区分？
旧结果仅含当前状态基线；样本对当前输入一致，当前状态模型只能给相同预测。
假设：历史交互提供额外动力学信息；若只是额外特征或偶然关系，交换历史后不应有同样收益。
对照：当前状态、正确历史、同一状态样本对内交换历史；所有方法相同训练和测试种子。
数据：每种子 64 个 train 配对及 64 个 test 配对，机制为 v_next = damping*v + u + noise；训练与测试独立。物理标签仅作输出诊断，不输入预测。
门槛：三个固定种子各自正确历史 MAE 比当前状态和交换历史均低至少 20%，才支持本 toy 假设。
预算：三个 CPU 数值计算，无真实训练服务器、无 GPU。证据：逐样本预测和独立复算。
范围：只验证构造的合成一维系统；不宣称真实机械臂、JEPA 或泛化能力。
""")
    reg=Registry(project)
    reg.init("AGENTS.md","按示例授权检验 Q1")
    investigation=open_investigation(reg,"Q1",QUESTION,"plan.md",["baseline.json"])
    plan_hash=investigation["plan"]["sha256"]
    code_hash=hashlib.sha256((project/"experiment.py").read_bytes()).hexdigest()
    result_list=[]
    for seed in SEEDS:
        rid=f"Q1-{seed}"
        spec={"investigation":"Q1","code":code_hash,"protocol":plan_hash,
              "config":{"pairs":64,"mechanism":"linear-noisy-damping-v1"},
              "data":{"train_seed":seed*100+1,"test_seed":seed*100+2},
              "seed":seed,"command":f"python experiment.py --seed {seed} --pairs 64"}
        reg.reserve(rid,spec)
        result_file=f"result-{seed}.json"
        with (project/result_file).open("w",encoding="utf-8") as stdout:
            proc=subprocess.Popen([sys.executable,"experiment.py","--seed",str(seed),"--pairs","64"],
                                  cwd=project,stdout=stdout,stderr=subprocess.PIPE,text=True)
            reg.record(rid,"running",locator=f"local-pid:{proc.pid}")
            try:
                _,error=proc.communicate(timeout=20)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.communicate()
                reg.record(rid,"failed",reason="Local CPU experiment timed out")
                raise
        if proc.returncode:
            reg.record(rid,"failed",reason=error or f"exit {proc.returncode}")
            raise RuntimeError(error)
        result=json.loads((project/result_file).read_text())
        verify_run(result)
        reg.record(rid,"completed",evidence=[result_file])
        result_list.append(result)
    def pass_seed(r):
        m=r["metrics"]
        h=m["true_history"]["mae"]
        return all(h<=.8*m[k]["mae"] for k in ("current_only","swapped_history"))
    supported=all(pass_seed(r) for r in result_list)
    outcome="supported" if supported else "not_supported"
    table=["| 种子 | 当前状态 MAE | 正确历史 MAE | 交换历史 MAE | 预设门槛 |",
           "|---|---:|---:|---:|---|"]
    for r in result_list:
        m=r["metrics"]
        table.append(f"| {r['seed']} | {m['current_only']['mae']:.4f} | {m['true_history']['mae']:.4f} | {m['swapped_history']['mae']:.4f} | {'通过' if pass_seed(r) else '未通过'} |")
    means={k:statistics.mean(r["metrics"][k]["mae"] for r in result_list)
           for k in ("current_only","true_history","swapped_history")}
    claim=(f"在三个固定合成种子上，正确历史 MAE 均值 {means['true_history']:.4f}，"
           f"当前状态 {means['current_only']:.4f}，交换历史 {means['swapped_history']:.4f}；"
           f"预设条件{'全部通过' if supported else '未全部通过'}。")
    scope="仅 192 个独立生成的测试配对（3×64），一维构造动力学；不能推及真实机器人或 JEPA。"
    next_action="与用户讨论真实观测、闭环预测与跨工况验证，不自动启动新实验。"
    record_finding(reg,"Q1",[f"Q1-{seed}" for seed in SEEDS],outcome,claim,scope,next_action)
    reg.set_next(next_action,"示例阶段完成；下一步仅讨论方案",reg.read()["revision"])
    check=summary(reg,"Q1")
    assert check["source_integrity"]
    report="\n".join([
        "# 研流：合成科研闭环交接","",
        f"**研究问题：** {QUESTION}","",
        f"**旧证据：** 合成历史基线 MAE {old['metrics']['current_only']['mae']:.4f}。相同当前速度与动作的两条样本可能具有不同未来；仅当前状态的预测无法区分。","",
        "**本轮方案：** 正确历史与交换历史，同当前状态基线配对，三固定独立 train/test 种子。依据和预设门槛见 plan.md。","",
        *table,"",f"**结论：** {claim}",f"**适用范围：** {scope}","",
        "**证据：** result-101.json、result-202.json、result-303.json（逐样本可复算），登记文件包含计划与实际代码摘要。","",
        f"**下一步：** {next_action}","",
        "已保存历史基线、计划、代码、逐样本输出、状态与本交接。无运行中任务。","",
        "这是实际 CPU 数值实验，不是模型 Agent 自主规划测试；实验方案与报告逻辑由演示脚本编排。"
    ])+"\n"
    write(project/"handoff.md",report)
    return report


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out",type=Path,help="An absent directory; retain the complete synthetic research project")
    p.add_argument("--prepare",action="store_true",help="Create only the initial project for an independent Agent task")
    args=p.parse_args()
    if args.prepare:
        if not args.out:
            p.error("--prepare requires --out")
        prepare(args.out)
        print("Initial project prepared at:",args.out)
    elif args.out:
        print(workflow(args.out))
        print("Project saved at:",args.out)
    else:
        with tempfile.TemporaryDirectory(prefix="yanflow-research-") as tmp:
            print(workflow(Path(tmp)/"project"))


if __name__=="__main__":
    main()
