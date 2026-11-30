# LangGraph RAG 学习笔记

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
