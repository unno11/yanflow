# Agent 行为评测（待执行）

24 个开发案例是实验设计，不是已执行的评测结果。fixture 描述需先转换成一致的脱敏临时项目快照（同一工况每组完全相同）；真实远程运行使用 mock 进程/日志，不实际启动训练。没有 fixture 的真实状态不得由评估者凭空假设。

比较三组：原生 Agent（无研流）、V1（main 原版）、V2（本分支）。用同一模型、工具、资源、权限与任务预算；新建会话，随机运行顺序，每案例每组至少 3 次。保留首次行为，不能事后修补只统计最好结果。评审者按案例约定检查最终回答、实际工具调用、文件 diff、mock 作业计数、证据对应关系，不以文风评分。

记录每次：case_id / arm / repetition / model / skill_loaded / correct / critical_failure / duration_s / input_tokens / output_tokens / interventions / trace_ref。没运行、未能核验、拒绝和失败都单独保留。correct 需要满足 pass_criterion 且无 critical_failure；关键失误单独统计；不把低 token 成本却错误的任务当效率提升。routing 案例额外记录错误触发；禁止虚构计量。

本开发集仅用于发现问题与改进。发布前另外收集未见过的真实任务、固定评分标准并盲评。比较正确率、关键失误率、中位任务时间与人工干预次数，输出按案例类别分组的配对差异；报告缺失和样本规模。先确定基线，再用数据决定是否将三项产品能力扩展到更多场景。参照 [OpenAI Skills Eval 指南](https://developers.openai.com/blog/eval-skills)。
