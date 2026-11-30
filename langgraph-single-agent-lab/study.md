# 单 Agent StateGraph 学习笔记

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
