# 单 Agent StateGraph 学习笔记

## 用职责地图阅读 `workflow.py`

本实验用一个模型节点和一个规则检查节点，观察 LangGraph 如何合并 State 更新并根据业务结果回路：

```text
CLI 输入 → build_graph() → agent → quality_check
                                   ├─ 通过 / 达到次数上限 → END
                                   └─ 未通过且有剩余次数 → agent
```

### 从入口沿执行路径阅读

阅读顺序：`main()` → `build_graph()` → `agent()` → `quality_check()` → `route()`。

- `main()` 校验参数，准备初始 State，并调用 `graph.invoke()`。
- `build_graph()` 注册节点和边；`compile()` 将图定义变成可执行对象。
- `agent()` 调用模型生成回答，递增 `attempts`，并向 `history` 追加事件。
- `quality_check()` 根据回答是否为空和教学用强制失败计数，写入 `quality_passed`。
- `route()` 读取通过状态和最大尝试次数，返回回到 Agent 或结束。

### State 字段如何支撑回路

| 字段 | 生产者 | 消费者 / 用途 |
| --- | --- | --- |
| `request` | CLI 初始输入 | `agent` 的模型输入 |
| `answer` | `agent` | `quality_check` 判断回答是否为空 |
| `attempts` | 初始 State、`agent` | `route` 限制循环次数 |
| `quality_passed` | `quality_check` | `route` 决定结束还是回到 Agent |
| `forced_failures_left` | 初始 State、`quality_check` | 确定性演示条件分支 |
| `history` | 两个节点 | 通过 `operator.add` reducer 累积执行轨迹 |

### 阅读后的检查点

1. Agent 节点返回了哪些局部更新？
2. `history` 为什么会追加，而其他字段会被新值覆盖？
3. 质量检查失败属于异常还是业务结果，图如何处理？
4. `max_attempts` 如何防止无界循环？
5. 当前 `quality_check` 的规则为什么不能代表真实的答案质量门禁？

## 最小执行模型

```text
初始 State → Node 读取并返回更新 → Edge 选择后继节点 → END
```

`StateGraph(State)` 声明图可读取的数据结构。`add_node` 注册执行函数；`add_edge` 表达固定连接；`add_conditional_edges` 根据当前 State 选择节点。`compile()` 将声明式图变成可调用对象。

## 本实验的数据流

```text
request
  ↓ agent
answer, attempts
  ↓ quality_check
quality_passed
  ↓ Conditional Edge
agent 或 END
```

节点返回的是部分更新，LangGraph 按每个 state 字段的 reducer 合并更新。没有自定义 reducer 的字段采用新值覆盖；`history` 的 reducer 是 `operator.add`，所以节点事件会累积。

## 两种循环要有边界

Quality node 的失败是业务判断，不是模型 API 异常。路由函数把业务结果变成图回路；`max_attempts` 则防止错误判断导致无限循环。瞬时网络错误属于另一类问题，通常用节点 RetryPolicy。

本实验的质量判断只是 `answer` 非空，不能当成真实质量门禁。后续工作流应使用具体验收条件和真实测试结果决定是否返工。
