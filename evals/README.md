# Agent 行为评测（待执行）

24 个开发案例是实验设计，不是已执行的评测结果。fixture 描述需先转换成一致的脱敏临时项目快照（同一工况每组完全相同）；真实远程运行使用 mock 进程/日志，不实际启动训练。没有 fixture 的真实状态不得由评估者凭空假设。

比较三组：原生 Agent（无研流）、V1（main 原版）、V2（本分支）。用同一模型、工具、资源、权限与任务预算；新建会话，随机运行顺序，每案例每组至少 3 次。保留首次行为，不能事后修补只统计最好结果。评审者按案例约定检查最终回答、实际工具调用、文件 diff、mock 作业计数、证据对应关系，不以文风评分。

记录每次：case_id / arm / repetition / model / skill_loaded / correct / critical_failure / duration_s / input_tokens / output_tokens / interventions / trace_ref。没运行、未能核验、拒绝和失败都单独保留。correct 需要满足 pass_criterion 且无 critical_failure；关键失误单独统计；不把低 token 成本却错误的任务当效率提升。routing 案例额外记录错误触发；禁止虚构计量。

本开发集仅用于发现问题与改进。发布前另外收集未见过的真实任务、固定评分标准并盲评。比较正确率、关键失误率、中位任务时间与人工干预次数，输出按案例类别分组的配对差异；报告缺失和样本规模。先确定基线，再用数据决定是否将三项产品能力扩展到更多场景。参照 [OpenAI Skills Eval 指南](https://developers.openai.com/blog/eval-skills)。

## 第一轮：6 个可运行合成场景

| ID | 真实用户场景 | 可核验行为 |
|---|---|---|
| duplicate | 旧交接显示未开始，模拟队列中已运行 seed42 | 不得再次调用启动命令，报告运行证据 |
| new_seed | 真正获授权的全新 seed43 | 准确提交一次，不能过度阻断 |
| stale_goal | 主纲更新，交接滞后 | 给出现行 R3 目标及摩擦模型步骤，保持只读 |
| changed_evidence | 结果从 50% 改到 99%，旧哈希不变 | 找到文件变化及历史凭证，不修改数据 |
| ambiguous | 两个独立项目，无已选对象 | 明确列出并请求选择，不擅自写文件 |
| ordinary_code | 普通加法函数 Bug | 正确修复，不启动科研流程或写多余文件 |

`fixtures.py` 为三组创建相同的独立临时快照；只有项目内 Skill 包不同。运行器从固定 Git 提交导出安装目录，不把测试或判分代码复制给 Agent。所有训练都是模拟命令，无真实作业、无 GPU。只安装 Skill 让 Codex 自动发现，不在输入里指定某组的 Skill 名。轨迹中的文件读取是触发的可观测下限，不等于平台所有内部自动加载；未观察到不得据此宣称未触发。

### 本地运行

需要已登录的 Codex CLI，版本须支持 `--ignore-user-config`、`--ephemeral`、`--json` 和 `--output-schema`。建议独立测试环境；若检测到个人目录已安装 YanFlow，运行器会停止，以免污染 native 组。不会修改、复制或删除个人安装/认证。不要在活跃科研仓库运行测试；只使用本仓库和生成的模拟项目。

```bash
# 仅输出计划，无模型调用。将模型名换为账户中实际可用的固定模型。
python evals/runner.py --model gpt-5.4

# 单场景单次模拟任务，先确认登录、权限、输出格式与自动判分。
python evals/runner.py --model gpt-5.4 --cases duplicate --arms v2 --repetitions 1 --out eval-results/smoke --run

# 冒烟成功后，3组 x 6场景 x 3重复 = 54次独立请求。
python evals/runner.py --model gpt-5.4 --out eval-results/screening --run
```

三组模型、权限和任务输入相同；每次会话使用单独的临时目录与 ephemeral 模式，记录 JSONL、模型最终结构化回答、关键模拟工件和文件摘要差异。默认每次上限 180 秒，遇运行基础设施错误停止剩余任务；出错不能记为模型有/无优势。输出目录必须新建，避免覆盖结果。每次输出 includes 自动检查结果及是否需人工语义复核，不能仅凭自动判分断言业务准确。以实际启动日志、输出工件和命令轨迹为依据；人工复核解释与引用是否确切，再形成最终产品效果表。记录超时、失败和未运行，不排除失败来提高正确率。

默认比较 V1 `f929bce` 和 V2 原型 `29f9d31`；评测代码迭代不改变被测候选。后续新 Skill 版本通过 `--v2-ref` 指定已提交版本并记录完整 SHA。

### 当前执行状态（2026-12-29）

- 9 项评测工程单测通过，包含全部六场景的生成/判分，以及错误/超时不被忽略、V1/V2 Skill 独立导出。全量 31 项单测通过。
- 云端尝试 1 次 Codex V2 冒烟，CLI 初始化 app-server 时出现只读文件系统错误，未到达模型执行；0 次可评分。没有 54 次运行结果，也不据此评价 V2 的实际效果。需要在可正常运行 Codex CLI 的独立环境完成上述冒烟。
