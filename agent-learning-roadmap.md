# AI Agent 工程实践实验路线

这组实验按“先理解单项机制，再把组件连成可恢复工作流”组织。

| 实验 | 项目 | 核心产出 |
| --- | --- | --- |
| 1 | [RAG + 向量数据库](rag-vector-lab/README.md) | 文档向量化、Chroma 检索与问答 |
| 2 | [LangChain](langchain-lab/README.md) | ChatModel、Prompt、OutputParser、Tool、Retriever、LCEL |
| 3 | [LangGraph](langgraph-lab/README.md) | State、Node、Edge、回路、SQLite Checkpoint、Interrupt |
| 4 | [向量数据库手动操作](vector-db-lab/README.md) | 直接操作 Chroma 的 Collection、向量和 metadata |
| 5 | [LangGraph 单 Agent 工作流](langgraph-single-agent-lab/README.md) | 用最小图理解单 Agent 节点和状态路由 |
| 6 | [RAG 接入 LangGraph](langgraph-rag-lab/README.md) | Retriever Node 将证据写入 State 并交给回答节点 |
| 7 | [编码工具与测试执行](coding-tools-lab/README.md) | allowlist 文件工具和 Docker 固定测试工具 |
| 8 | [最小 AI Coding 原型](ai-coding-prototype/README.md) | RAG、多 Agent、工具、测试、审核和 checkpoint 的端到端工作流 |

## 建议 7 天节奏

| 天 | 实践 | 目标 |
| --- | --- | --- |
| 1 | 实验 1：chunk、embedding、Chroma 入库 | 看见文本如何变成可检索记录 |
| 2 | 实验 1：检索、filter、RAG 回答；实验 4：原生 CRUD | 区分召回、过滤和生成 |
| 3 | 实验 2：Prompt、结构化输出、Tool Calling、RAG Chain | 看见 Runnable 如何组合模型组件 |
| 4 | 实验 5，再看实验 3 的 State / Node / Edge | 先掌握单 Agent 图，再进入多节点流程 |
| 5 | 实验 3：需求、设计、编码、测试 Agent 节点 | 看见多角色状态交接 |
| 6 | 实验 6、7：RAG Node、文件工具、测试工具 | 把知识检索和受限执行接到图里 |
| 7 | 实验 8：暂停审核、恢复、返工、完成最终审核 | 串起一个最小 AI Coding 原型 |

每个目录是独立的手动实验项目。先完成前置实验再运行后续项目；尤其是实验 6 和 8 需要实验 1 的本地 Chroma 索引，实验 7 和 8 的测试执行需要 Docker。
