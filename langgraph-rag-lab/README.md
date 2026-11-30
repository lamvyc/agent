# 实验 6：把 RAG 接入 LangGraph

把实验 1 的 Chroma 知识库和 LangGraph 工作流连接起来：检索 Node 把来源片段写入 State，回答 Node 将它们作为上下文交给 ChatModel。

```text
问题 → retrieve_node → {retrieved_docs} → answer_node → {context, answer}
                              └─ 无结果 → no_evidence_node
```

手动完成：
1. 使用实验 1 的向量库和相同 Embedding 配置。
2. 将向量查询实现为 LangGraph 的 Retriever Node。
3. 把正文、来源和距离保存到 State。
4. 将检索文档格式化为回答节点使用的上下文。
5. 用 Conditional Edge 区分有证据和无证据的处理路径。
6. 对照原始命中片段，检查回答是否引用了正确来源。

重点理解：
- Retriever Node：把向量数据库检索接入图的一个工作步骤。
- State：在检索节点和回答节点之间传递结构化证据。
- `retrieved_docs` 与 `context`：原始检索记录和为 Prompt 拼接的文本。
- 召回与生成：分别判断检索是否找对、模型是否用好证据。
- 向量维度与模型空间：查询向量必须与入库向量兼容。
- Conditional Edge：将“没有证据”作为明确业务分支处理。

## 准备环境

先完成 `rag-vector-lab` 的向量入库，然后配置本实验环境：

```bash
cd rag-vector-lab
python rag.py ingest
cd ../langgraph-rag-lab
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

配置 `.env` 的聊天模型和 Embedding 参数。也可复用 `rag-vector-lab/.env`。查询 embedding 必须与文档入库使用的模型和维度兼容。

## 运行工作流

```bash
python workflow.py "为什么需要把文档切成 chunk？" --top-k 3
```

先检查终端打印的命中片段、来源和距离，再检查回答及来源列表。这里的 `retrieve_node` 直接调用 Chroma 和 Embedding API，方便观察 LangGraph State 中的文档形状；`answer_node` 负责把检索结果格式化进 Prompt。

## 实验对比

1. 更换问题，观察检索片段是否变化。
2. 调整 `--top-k`，观察更多片段是否补全答案还是引入噪声。
3. 问知识库没有覆盖的问题，观察是否走 `no_evidence`，或模型是否承认资料不足。
4. 临时把集合名改错，观察检索节点错误与工作流错误的区别；恢复后再运行。

## 理解重点

- RAG Chain（实验 2）把检索、Prompt 和模型组合为 Runnable；本实验将检索和回答分别做成 LangGraph Node。
- `retrieved_docs` 是结构化证据，`context` 是为 Prompt 临时格式化后的字符串。
- 来源 metadata 必须随内容写入 State，回答引用才能回溯到真实片段。
- 本实验是一次图运行，没有 SQLite Checkpointer；多 Agent、人工中断与恢复继续看实验 3 和实验 8。
