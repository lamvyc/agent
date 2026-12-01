# LangGraph 实验学习笔记

## 用职责地图阅读 `workflow.py`

先从 StateGraph 看清节点交接和循环，再读单个 Agent 的提示词与状态更新：

```text
CLI run → requirements_agent → design_agent → coding_agent → testing_agent
                                                            ├─ 失败且有预算 → coding_agent
                                                            ├─ 失败且耗尽 → finish_failed → END
                                                            └─ 通过 → human_review
                                                                  ├─ revise → coding_agent
                                                                  └─ approve → finish_approved → END
```

### 入口、图构建与运行时

阅读顺序：`make_parser()` → `run_workflow()` / `resume_workflow()` / `show_status()` → `build_graph()` → 节点和路由函数。

- CLI 命令负责启动、恢复、查看 checkpoint 状态或输出 Mermaid 图。
- `WorkflowState` 定义节点共享字段；每个节点只返回局部更新，`events` 用 reducer 累积。
- `build_graph()` 注册 Agent 节点、固定边、条件边和 RetryPolicy。
- `open_graph()` 在图运行期间保持 SQLite Checkpointer 打开；`thread_config()` 用 `thread_id` 选择一条持久化执行。

### 按职责阅读节点

| 节点 / 函数 | 负责什么 | 关键 State 输出 |
| --- | --- | --- |
| `requirements_agent` | 把自然语言整理为验收条件 | `requirements` |
| `design_agent` | 提供最小设计和数据流 | `design` |
| `coding_agent` | 根据要求、设计和反馈生成实现草案 | `implementation`、状态 |
| `testing_agent` | 对草案做结构化静态审查，并更新返工计数 | `test_report`、`test_passed`、`revision_count` |
| `human_review` | interrupt 等待人工 approve / revise | 审核决定和反馈 |
| `route_after_test` / `route_after_review` | 按业务状态选择下一个节点 | 控制流，不做业务生成 |
| `finish_*` | 记录成功或失败结束状态 | `workflow_status`、事件 |

### 读图时区分异常重试与业务回路

`RetryPolicy` 处理节点抛出的暂时性异常；测试 Agent 返回 `passed=False` 是正常业务结果，由 Conditional Edge 回到编码节点。`human_review` 的 interrupt 是外部暂停点，恢复时用同一 `thread_id` 和 `resume` 命令继续。

### 阅读后的检查点

1. 哪个 State 字段驱动测试后的条件分支？
2. RetryPolicy 和测试失败回路分别响应什么？
3. 人工审核如何把决定和反馈交回 State？
4. Checkpointer 保存什么，为什么恢复时必须使用相同 thread ID？
5. 本实验的测试节点执行了真实代码吗？

## 一、最小心智模型

**State + Node + Edge 定义一个可执行工作流。**

- State 是各节点共享的当前数据。
- Node 读取 State，完成一项职责，然后返回局部更新。
- Edge 决定下一个执行哪个 Node；Conditional Edge 根据 State 的值选择分支。

```text
State（共享数据）
  ├─ Node A 读取 → 返回增量更新
  ├─ Node B 读取新 State → 返回增量更新
  └─ Edge / Conditional Edge 决定 B、C 或 END
```

LangGraph 不是“把 Agent 名称排成列表”。图明确规定了数据如何传递、下一步如何选择、失败时如何回到上游，以及何时暂停或结束。

## 二、沿本实验工作流看执行

```text
START
→ 需求分析 Agent
→ 设计 Agent
→ 编码 Agent
→ 测试 Agent
   ├─ test_passed=False 且还有返工预算 → 编码 Agent
   ├─ test_passed=False 且预算用尽 → END（failed）
   └─ test_passed=True → 人工审核 interrupt
                         ├─ approve → END（approved）
                         └─ revise → 编码 Agent → 测试 → 再审核
```

一个节点只更新自己负责的字段。例如需求分析节点返回 `{requirements, events}`，不会重新返回整份 State。LangGraph 将这些更新并回共享状态，再交给后继节点。

## 三、State：节点之间共享的工作记忆

`WorkflowState` 用 TypedDict 声明，内容按生命周期分三类：

| 状态字段 | 用途 | 主要生产者 / 消费者 |
| --- | --- | --- |
| `user_request` | 原始输入，保留上下文 | 初始输入 / 所有 Agent |
| `requirements` | 可检查的验收条件 | 需求分析 / 设计、编码、测试 |
| `design` | 模块职责和数据流 | 设计 / 编码、测试、人工审核 |
| `implementation` | 编码 Agent 的实现草案 | 编码 / 测试、人工审核 |
| `test_report`, `test_passed` | 测试结论和分支条件 | 测试 / 路由、返工、人工审核 |
| `revision_count` | 限制业务返工次数 | 测试、审核 / 条件路由 |
| `review_decision`, `review_feedback` | 保存人的决定与意见 | 人工审核 / 编码、路由 |
| `events` | 观察节点执行轨迹 | 所有节点 / status 命令 |

默认字段更新采用覆盖；`events` 使用 reducer 将节点更新追加到旧列表。Reducer 的本质是定义“同一字段的新旧值如何合并”。

状态设计判断：跨节点需要继续使用、恢复时不能丢失的内容放入 State；能从已有值便宜推导出来的临时展示文本可在节点内格式化。

## 四、Node：按职责划分工作

节点是普通函数，可以调用模型、数据库、工具或纯 Python 逻辑。框架不要求“每个 Node 都必须是一个 AI Agent”，但本实验将需求、设计、编码和测试分别做成模型节点，便于看出交接过程。

每个 Agent 的交接通过 State 字段，而不是共享 Python 局部变量：

```text
需求分析 Agent 写 requirements
→ 设计 Agent 读 requirements，写 design
→ 编码 Agent 读 requirements + design，写 implementation
→ 测试 Agent 读 requirements + design + implementation，写 test_report + test_passed
```

节点边界会影响可观察性、checkpoint 粒度、错误重试粒度和重复执行成本。把所有逻辑塞进一个 Node，虽然代码看似少，但难以单独观察和恢复中间结果。

## 五、Edge：控制流，不负责业务工作

固定 Edge 适合固定顺序：

```python
builder.add_edge("requirements_agent", "design_agent")
```

Conditional Edge 读取 State 并返回路由名称：

```python
def route_after_test(state):
    if state["test_passed"]:
        return "human_review"
    if state["revision_count"] > state["max_revisions"]:
        return "finish_failed"
    return "coding_agent"
```

然后在图构建时将返回名称映射到真实节点。路由函数决定“去哪”，节点负责“做什么”，这两个职责分离后更容易定位问题。

## 六、测试失败返工与 RetryPolicy 的区别

两者都可能让代码再执行一次，但含义不同：

| 机制 | 触发原因 | 处理对象 | 本实验示例 |
| --- | --- | --- | --- |
| RetryPolicy | 节点抛出暂时性异常，如短暂 API 故障 | 同一个节点的一次执行 | 模型节点最多尝试三次 |
| Conditional Edge 回路 | 业务结果不合格，但节点正常返回 | 工作流继续到另一个节点 | 测试失败 → 编码 Agent → 再测试 |

测试不通过不是 API 异常，所以不应依赖异常重试机制处理。它是一个有效业务结果，应写进 State 并通过图的路由表达。

`--force-failures 1` 是观察回路的确定性教学开关：它保留测试 Agent 的原判定，但强制首次路由走失败边。它不是生产系统的测试逻辑。

## 七、Checkpointer：状态快照与 thread_id

编译图时传入 SQLite Checkpointer 后，LangGraph 可以按 `thread_id` 持久化每个线程的执行状态。运行时配置里的 `thread_id` 是找到这组 checkpoint 的键：

```python
config = {"configurable": {"thread_id": "todo-demo"}}
result = graph.invoke(input_state, config=config)
```

- 相同 `thread_id`：读取或继续同一工作流。
- 新的 `thread_id`：开始全新工作流。
- `get_state(config)`：读取当前状态和下一步计划。

Checkpointer 服务于某个 thread 的执行状态和恢复。它不同于跨 thread 的长期 Store，也不是通用业务数据库。

## 八、Interrupt：动态暂停与恢复

审核节点调用 `interrupt(payload)` 后，图将 payload 暴露给调用方，并借助 Checkpointer 保存 State。CLI 退出后仍可在另一个进程里恢复：

```text
首次运行：graph.invoke(initial_state, config)
                     ↓ interrupt
SQLite 保存 thread 状态，CLI 结束
                     ↓ 稍后使用相同 thread_id
恢复运行：graph.invoke(Command(resume={...}), config)
                     ↓
人工审核节点从 interrupt 返回位置继续
```

注意：恢复时必须用相同 `thread_id`。`interrupt()` 所在节点会从节点开始重新执行，因此中断前不要做不可重复的外部副作用。本实验审核节点在 interrupt 前只构造只读审核内容。

人的意见必须写入 State（`review_decision`、`review_feedback`），否则后续编码节点无法使用它。

## 九、为什么人工审核是单独的图节点

审核不是普通的打印输出，而是外部控制输入。把它建成节点后，可以明确看到：

1. 哪些数据要给审核者看。
2. 工作流暂停在哪里。
3. 审核输入如何进入 State。
4. approve 和 revise 如何分流。
5. 进程退出后如何恢复。

生产项目中的审核通常还需用户身份、权限校验、审核记录、超时策略和 API 层；本地 CLI 仅演示图运行时机制。

## 十、这个实验的边界

此实验的 Test Agent 对生成的代码草案做 LLM 静态审查，不执行模型生成的代码。真实项目应把“测试 Agent 的结论”和实际测试运行结果区分开：可以新增受控测试节点，在隔离环境中运行固定测试集，再把退出码、日志和覆盖率写入 State。

本实验优先训练的工程判断是：

```text
把工作拆成可观察 Node
→ 把交接数据建模成 State
→ 把正常和异常分支写成 Edge
→ 把可恢复状态交给 Checkpointer
→ 把需要外部决定的位置做成 Interrupt
```
