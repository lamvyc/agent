# LangGraph RAG 学习笔记

## 用职责地图阅读 `workflow.py`

这个文件把一次 RAG 问答拆成两个工作节点，并在检索结果为空时走独立分支：

```text
CLI 问题 → StateGraph → retrieve_node
                              ├─ 有结果 → answer_node → END
                              └─ 空结果 → no_evidence_node → END
```

### 从入口追到节点

阅读顺序：`main()` → `build_graph()` → `retrieve_node()` → `route_after_retrieval()` → `answer_node()` / `no_evidence_node()`。

- `main()` 读取问题并调用编译后的图。
- `build_graph()` 注册 State 字段、节点和条件边；图负责控制执行顺序。
- `load_settings()`、`embed_query()` 准备 API 配置并把问题转换为查询向量。
- `retrieve_node()` 连接 Chroma，执行 Top-K 查询，把正文、来源和距离写入 `retrieved_docs`。
- `route_after_retrieval()` 只根据命中列表决定去向；正常空结果是业务分支，不等于异常。
- `answer_node()` 组织 context 并调用模型；`no_evidence_node()` 生成明确的无证据响应。

### 关键数据和边界

| 阶段 | 输入 | State 更新 / 输出 | 职责边界 |
| --- | --- | --- | --- |
| 检索 | `question` | `retrieved_docs` | Embedding + Chroma 查询，不生成答案 |
| 路由 | `retrieved_docs` | 目标节点 | 只选择控制流，不执行检索或生成 |
| 回答 | 问题 + 命中文档 | `answer` | Prompt + ChatModel 根据证据组织回答 |
| 无证据 | 问题 | `answer` / 状态信息 | 明确告诉调用方未检索到证据 |

集合不存在、API 失败和向量维度错误属于运行错误；空命中属于有效结果。阅读时留意它们是否走不同的处理路径。

### 阅读后的检查点

1. 查询向量由哪个函数生成，必须与哪一批向量兼容？
2. `retrieved_docs` 为什么保留 source 和 distance，而不只存拼好的 context？
3. 什么条件会进入 `no_evidence_node`？哪些情况应该报错？
4. 如果检索片段不相关，应该先检查哪一个节点的输出？

## 两层组合关系

```text
LangGraph：控制工作流和共享状态
  ├─ retrieve Node：Embedding + Chroma Query
  └─ answer Node：证据 + Prompt + ChatModel
```

RAG Chain 是处理检索和生成的数据管道；LangGraph 则把这些步骤放进有状态的流程里。简单一次问答用 LCEL 足够；当需要分支、循环、审核和恢复时，再用图控制更大的执行过程。

## 为什么把 Document 写进 State

检索节点输出 `retrieved_docs=[{text, source, distance}]`，回答节点读取这些字段构造 `context`。保留结构化原件可以让后续节点单独检查来源、过滤证据或决定是否需要补检索；只保存拼接后的字符串会丢失来源边界。

## 空结果分支与错误分支

正常但没有命中是业务结果，可以由 Conditional Edge 送往 `no_evidence`。集合不存在、API 失败或维度不匹配则是运行错误，需要修复配置或重试；不应伪装成“检索结果为空”。

## 排错顺序

1. 独立确认实验 1 的 `retrieve-only` 有相关结果。
2. 确认查询 embedding 与入库 embedding 的模型和维度兼容。
3. 检查 State 中的 `retrieved_docs` 正文和 source。
4. 最后检查 Prompt 是否引用了正确的 context。

这样可以区分召回问题和生成问题。
