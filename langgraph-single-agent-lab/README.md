# 实验 5：LangGraph 单 Agent 工作流

先用一个 Agent 节点看清 StateGraph 的基础控制流，再进入实验 3 的多 Agent 工作流。

目标：理解一个 LLM Agent 如何成为图中的 Node，如何读写共享 State，以及 Conditional Edge 如何控制一次最小返工循环。

手动完成：
1. 定义单 Agent 工作流的 State，并观察节点如何返回局部更新。
2. 将 Agent 和质量检查分别实现为 Node。
3. 用普通 Edge 连接固定执行顺序。
4. 用 Conditional Edge 根据检查结果选择结束或返回 Agent。
5. 设置最大尝试次数，观察如何限制业务循环。
6. 用 `--force-failures` 确定性触发一次失败，追踪 State 和节点轨迹。

重点理解：
- State：节点共享的数据，默认字段更新会覆盖旧值。
- Node：读取 State、完成一项工作、返回字段更新。
- Edge：声明下一步执行哪个节点。
- Conditional Edge：根据 State 的当前值选择分支。
- Reducer：定义同一 State 字段的新旧值如何合并。
- 业务循环上限：避免质量判断失败时无限重跑。
- Agent 与 Graph：Agent 执行模型任务，Graph 控制执行次序和路由。

## 准备环境

```bash
cd langgraph-single-agent-lab
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

在 `.env` 中配置 API Key 和模型名。

## 运行单 Agent 图

```bash
python workflow.py "设计一个待办事项 API 的最小数据结构" --show-graph
```

图结构：

```text
START → agent → quality_check
                   ├─ 未通过且还有尝试次数 → agent
                   └─ 通过或达到上限 → END
```

`agent` 调用 ChatModel 并更新 `answer`、`attempts`；`quality_check` 更新 `quality_passed`；路由函数读取 State 决定回到 `agent` 还是结束。`history` 使用 reducer 追加事件。

质量节点这里使用简单规则加教学开关，只演示条件流转；它不是生产质量评估。

## 确定性观察回路

```bash
python workflow.py "列出 API 的主要字段" --force-failures 1 --max-attempts 3
```

第一次检查被强制判失败，第二次检查按回答非空判通过。对照终端轨迹和最终 State，观察 Edge 如何决定下一节点。

再试：

```bash
python workflow.py "写一个功能方案" --force-failures 5 --max-attempts 2
```

图应在达到最大调用次数时结束，说明业务循环必须有上限。

## 理解重点

- State 是图共享数据；节点返回局部字段更新。
- Node 做工作，Edge 决定下一步。
- Conditional Edge 是一个基于当前 State 的路由函数。
- Agent 是执行 LLM 推理的节点角色；图负责控制 Agent 如何接续。
- 本实验不配置 Checkpointer / Interrupt；在掌握基本图结构后，再看实验 3 的持久化和审核机制。
