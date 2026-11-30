# 实验 3：LangGraph

这是一个可观察每次状态更新的最小多 Agent 工作流：需求分析 → 设计 → 编码 → 测试 → 条件分支 → 人工审核中断 / 返工循环。

目标：理解 Agent 如何作为工作流中的节点协作，以及 LangGraph 如何通过共享 State 和图结构控制执行。

手动完成：
1. 定义多个 Agent 共享的 State。
2. 将需求分析、设计、编码、测试分别实现成 Node。
3. 用普通 Edge 表达固定顺序。
4. 用 Conditional Edge 根据测试结果选择结束、审核或重新编码。
5. 用 SQLite Checkpointer 保存 thread 状态，查看中间 checkpoint。
6. 在测试通过后用 `interrupt()` 暂停，之后通过同一 `thread_id` 恢复。
7. 区分模型调用的瞬时 RetryPolicy 与测试不通过后的业务返工循环。

重点理解：
- State：工作流共享状态
- Node：读取状态、完成职责、返回局部更新
- Edge：控制下一步节点
- Conditional Edge：根据状态决定分支
- Checkpointer：按 thread 持久化状态快照
- Interrupt / Command(resume)：暂停并恢复人工审核
- RetryPolicy 与业务循环：解决不同失败类型

工作流图：

```text
START
  ↓
需求分析 Agent → 设计 Agent → 编码 Agent → 测试 Agent
                                         ├─ 不通过且还有返工次数 → 编码 Agent
                                         ├─ 不通过且次数用尽 → 失败结束
                                         └─ 通过 → 人工审核（interrupt）
                                                   ├─ approve → 成功结束
                                                   └─ revise → 编码 Agent（再测、再审）
```

## 1. 准备环境

需要 Python 3.10 或更高版本，以及支持结构化输出的 OpenAI 兼容 Chat API。LangGraph 1.x 提供 StateGraph 和工作流运行时；SQLite checkpointer 用于本地持久化和跨进程恢复。

```bash
cd langgraph-lab
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

编辑 `.env`，填入 API Key 和模型名。兼容服务需要支持当前聊天模型接口及 `with_structured_output` 所需的结构化输出能力。LangGraph Lab 不依赖前两个实验的数据或向量库。

## 2. 查看图结构

```bash
python workflow.py graph
```

命令会输出 Mermaid 图。对照图查看 `build_graph()` 中的 `add_node`、`add_edge` 和 `add_conditional_edges`。

理解重点：Node 执行工作，Edge 决定控制流。图编译后才能执行；`START` 和 `END` 是图运行时的入口与结束节点。

## 3. 启动最小工作流

```bash
python workflow.py run "做一个待办事项 API，支持创建、完成和列出待办" --thread-id todo-demo
```

程序调用四个 Agent 节点。每个 Agent 会在终端展示自己的结果，便于检查数据如何沿 State 向下游传递。测试通过后，程序暂停在人工审核节点，并打印审核所需的需求、设计、实现和测试报告。

`--thread-id` 是该次工作流的稳定标识。暂停后即使程序退出，也可以使用同一 ID 恢复。一个 ID 对应一条工作流；启动新工作流请换 ID。

本实验的“测试 Agent”依据验收条件对生成的代码草案做 AI 静态审查，不会执行模型生成的任意代码。它用于演示测试节点如何写入 `test_passed` 并驱动图分支，不等同于真实单元测试或 CI。

## 4. 确定性观察失败回路

模型对代码的判断可能因需求和回答变化，不适合只靠模型输出观察失败分支。使用 `--force-failures 1` 可强制第一次测试走失败边：

```bash
python workflow.py run "做一个待办事项 API，支持创建、完成和列出待办" --thread-id todo-loop --force-failures 1
```

测试 Agent 的原始判定仍会显示在报告摘要中，但该开关会把第一次路由改成失败，从而确定性地经过“测试 → 编码 → 再测试”。模型调用失败时由各 LLM 节点上的 `RetryPolicy(max_attempts=3)` 自动重试；测试不通过时由图上的 Conditional Edge 返工，两种重试各自处理不同问题。

`--max-revisions 2` 是业务返工次数上限。若测试持续不通过，达到上限后状态变为 `failed` 并结束，避免循环无限执行。

## 5. 检查 checkpoint 状态

运行暂停后，在另一个终端（或退出后）执行：

```bash
python workflow.py status --thread-id todo-demo
```

输出展示当前下一节点、工作流状态、已完成节点事件和最近测试报告。checkpoint 文件位于 `.checkpoints.sqlite`，可用 SQLite 浏览工具检查其表结构；不要手动修改 checkpoint 内容。

理解重点：Checkpointer 保存的是某个 `thread_id` 的图状态快照，用来恢复同一工作流；它不是跨用户共享的长期记忆库。这里用 SQLite 是本地教学方案，不代表生产环境的高并发存储选型。

## 6. 恢复并审核

审批通过：

```bash
python workflow.py resume --thread-id todo-demo --decision approve
```

要求编码 Agent 修改：

```bash
python workflow.py resume --thread-id todo-demo --decision revise --feedback "请补充重复创建时的冲突处理，并给出响应状态码。"
```

`resume` 把 `{decision, feedback}` 作为 `Command(resume=...)` 交回 `interrupt()` 调用处。选择 revise 后图会回到编码节点，再经过测试和人工审核；选择 approve 则走成功结束节点。

理解重点：恢复必须使用暂停时相同的 `thread_id`。Interrupt 用于等待外部输入；Checkpointer 保存暂停位置和 State；Command 提供恢复输入。审核反馈是业务数据，写入 State 后才能被编码节点消费。

## 7. 观察 State 更新

`WorkflowState` 定义了原始需求、需求分析、设计、代码草案、测试结果、返工次数和审核决策。每个 Node 只返回自己更新的字段，LangGraph 将局部更新合并进共享 State。

`events` 使用 `Annotated[list[str], operator.add]` reducer，表示新节点返回的事件要追加到已有列表。其他未声明 reducer 的字段采用新值覆盖旧值。

```text
requirements_agent: {requirements, events}
design_agent:       {design, events}
coding_agent:       {implementation, workflow_status, events}
testing_agent:      {test_report, test_passed, revision_count, events}
human_review:       {review_decision, review_feedback, workflow_status, events}
```

思考：哪些状态需要跨节点保留？哪些内容可以从已有状态重新计算？为什么 `events` 需要 reducer，而 `test_passed` 通常是覆盖更新？

## 命令速查

| 命令 | 作用 |
| --- | --- |
| `python workflow.py graph` | 打印 Mermaid 工作流图 |
| `python workflow.py run "需求" --thread-id demo` | 创建 thread 并启动工作流 |
| `python workflow.py run "需求" --thread-id demo --force-failures 1` | 确定性观察一次测试失败返工 |
| `python workflow.py status --thread-id demo` | 查看保存的 State 与下一节点 |
| `python workflow.py resume --thread-id demo --decision approve` | 恢复并通过人工审核 |
| `python workflow.py resume --thread-id demo --decision revise --feedback "意见"` | 恢复并要求编码节点返工 |

## 常见问题定位

| 现象 | 优先检查 |
| --- | --- |
| 提示缺少 API Key | `.env` 是否存在，`OPENAI_API_KEY` 是否有效 |
| 模型不支持结构化输出 | 更换服务端支持 `with_structured_output` 的聊天模型，或适配测试 Agent 的输出解析方式 |
| 测试报告看起来过于乐观 | 测试 Agent 做的是 LLM 静态审查；明确验收标准，或后续接入真实测试执行环境 |
| resume 提示找不到状态 | `thread_id` 是否完全一致，`.checkpoints.sqlite` 是否仍在 |
| resume 提示不在审核节点 | 工作流可能已结束，先运行 `status` 查看 `next` 和 `workflow_status` |
| 工作流一直返工 | 查看 `test_report.findings`，降低任务范围或修改 `--max-revisions` |
| 同一 ID 启动被拒绝 | ID 已经属于一个工作流；用 `status` 或 `resume` 操作原 thread，启动新任务用新 ID |

## 关键概念速记

- **State**：工作流的共享数据快照；节点通过局部更新推进状态。
- **Node**：一个执行步骤，通常读取 State、调用模型或业务函数、返回 State 更新。
- **Edge**：固定的控制流连接；Conditional Edge 根据状态返回路由结果。
- **StateGraph**：声明 State、Node 和 Edge 并编译成可执行图的构建器。
- **Checkpointer**：按 `thread_id` 保存状态快照，支持恢复和检查。
- **Interrupt**：在节点中暂停，等待外部输入；恢复时输入成为 `interrupt()` 的返回值。
- **RetryPolicy**：某节点抛出可重试异常时自动重试，不等同于测试失败后的业务返工。
- **Agent 工作流**：多个 Agent 按明确职责和路由规则协作；Agent 本身不是图，图才定义控制流。

## 后续实验

- [实验 5：LangGraph 单 Agent 工作流](../langgraph-single-agent-lab/README.md)：先用小图掌握 State、Node 和条件回路。
- [实验 6：RAG 接入 LangGraph](../langgraph-rag-lab/README.md)：将知识库检索做成图节点。
- [实验 7：编码工具与测试执行](../coding-tools-lab/README.md)：学习受限文件工具和 Docker 测试工具。
- [实验 8：最小 AI Coding 原型](../ai-coding-prototype/README.md)：整合 RAG、多 Agent、审核、工具、测试和恢复。
