# 研流 YanFlow · V2 原型

**让 AI 带着真实研究证据推进长期科研，并在换对话、换 Agent 后仍能从当前进度继续。**

适合使用 Codex / Claude Code 等 Agent 开展机器学习实验的研究者。研流不是论文搜索引擎，也不是独立训练平台，而是运行在现有 Agent 上的科研协作 Skill：连接研究主线、实验状态、证据和下一步。

> V2 开发分支：已实现本地结构化状态、证据指纹及去重登记原型；真实 Agent 对比评测和外部用户访谈尚未执行。V1 稳定版仍在 [main](https://github.com/unno11/yanflow/tree/main)。

## 我们解决什么

| 真实工作场景 | 研流处理 |
|---|---|
| 新对话不知道项目做到了哪里 | 读取现行主纲、交接和实际状态，给出有据可查的下一步 |
| 不确定同样的实验是否已经运行 | 查询已有登记及实际进程；相同 spec 的本地重复登记被拒绝 |
| 报告中的指标或文件被改动 | 对照原始证据和版本，标记来源或文件变化 |
| 每个新对话又增加一条研究方向 | 将提案与当前主张关联，重要决策由用户确认 |

```mermaid
flowchart LR
  U[研究者] --> A[现有 AI Agent]
  A --> S[YanFlow Skill]
  S --> M[已有主纲与交接]
  S --> L[本地实验登记与证据]
  S --> T[Git / 日志 / 仿真工具]
  L --> A
  T --> A
  A --> R[进展、证据、下一步]
```

## 先体验

**不需要安装即可观看：** 下载并双击 [交互式工作台 HTML](demo/index.html)，体验项目接续、实验去重、证据核验及从问题到结论的完整科研闭环。界面为实际脚本回执的离线演示；[90 秒面试讲解顺序](docs/DEMO.md)。

克隆开发分支（需 Python 3.10+），无需模型 API、GPU 或服务端即可运行合成演示：

```bash
git clone --branch v2-mvp https://github.com/unno11/yanflow.git
cd yanflow
python examples/demo.py
```

演示依次展示：另一会话尝试重复登记 → 已登记结果可接续 → 主纲及证据改动被识别。示例不执行真实训练，也不代表 Agent 产品效果。

## 在现有 Agent 中使用

当前稳定 V1 可按 [原版安装说明](https://github.com/unno11/yanflow/blob/f929bceb54ab64320b4d9d4b6b35cf64f12792d8/README.md) 安装。要试 V2，在未存在同名安装或明确隔离测试的环境使用当前分支。例如：

```bash
# Codex：个人级安装（仅用于未存在同名目录的测试环境）
git clone --branch v2-mvp https://github.com/unno11/yanflow.git "$HOME/.agents/skills/yanflow"
```

Claude Code、Gemini CLI 等其他接入方式见 [工具接入说明](references/portability.md)。新会话确认当前发现的版本，再用自然语言：

> 使用研流，接着当前项目做。先告诉我已确认的主线、进行中任务和下一步。

> 这个实验之前可能跑过，帮我核查一下再执行已授权的方案。

> 看看这轮结果是否支持我们的研究目标。

旧项目无需迁移或重建；状态模块可选，尚未接入就读取原 Markdown。实际任务只能在现有工具与授权范围内执行。

## 实际科研闭环示例

```bash
python examples/research_loop_demo.py --out demo-research-project
```

无需模型或 GPU：真实运行三种子的一维合成动力学对照、复算数据、关联问题和计划并输出可接续交接。另可用 `--prepare` 创建未执行的初始项目，交给独立 Agent 实际接手。详见 [研究闭环案例](docs/RESEARCH_LOOP.md)。示例脚本是明确编排的实验证据，不是模型自主科研测试结果。

## 当前进度

| 模块 | 进度 |
|---|---|
| Skill 工作流 | 主入口精简，按需读取原有专业参考 |
| 本地项目状态 | 已实现，来源变更、版本及证据摘要核验 |
| 实验去重 | 已实现同一状态文件内的登记检查、锁和重试记录；非远端调度器 |
| 科研闭环 | 已实现可选问题—计划—实验—证据—结论关联，并以实际 CPU 合成实验验证 |
| 文献、复现、学习 | 保留 V1 功能指引，按需启用 |
| Agent 行为评测 | 24 个开发案例；6 个具备模拟夹具、自动判分与三组运行器，实际模型评测待运行 |
| 用户验证与跨工具运行效果 | 待验证 |

## 设计与开发

- [产品设计](docs/PRODUCT.md)：用户定位、使用流程、验收指标及访谈计划
- [主 Skill](SKILL.md)：如何理解和路由任务
- [项目状态](references/project-state.md)：状态模块的实用说明与限制
- [开发评测](evals/README.md)：如何比较原生 Agent、V1 和 V2
- [V1 历史文档](https://github.com/unno11/yanflow/blob/f929bceb54ab64320b4d9d4b6b35cf64f12792d8/README.md)：完整原始用途、初始化和项目结构说明

```bash
python scripts/check_skill.py
python -B -m unittest discover -s tests -v
python examples/demo.py
# 查看 54 次评测计划（无模型调用）
python evals/runner.py --model gpt-5.4
```

代码、规则与模板使用 MIT License。第三方研究材料仍遵循其自身许可。
