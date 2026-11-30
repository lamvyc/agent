# RAG + 向量数据库学习笔记

## RAG 核心概念：一句话本质

- **Embedding**：把文本映射到向量空间中，让系统能按向量距离寻找语义上接近的文本。（把文本转换成语义向量）
- **Chunk**：把长文拆成可独立检索的片段，让系统只取与问题相关的局部证据；切得太小会丢上下文，太大容易混入无关内容。
- **向量相似度**：衡量两个向量在向量空间中的接近程度，可用于估计文本是否相关，但不代表事实正确。
- **Top-K 检索**：从候选片段中取距离最近的 K 个；只限定返回数量，不保证每条都相关或证据足够。
- **Metadata Filter**：根据来源、主题等结构化字段，先缩小可参与检索的候选范围。
- **RAG 错误**：检索可能漏掉或误取证据，LLM 也可能误读证据或补出证据之外的内容；向量相似不等于答案正确。

记忆链路：**文档切成 Chunk → 每个 Chunk 做 Embedding → 检索相近片段 → Filter 限定范围、Top-K 控制数量 → LLM 根据片段回答。**

## 用职责地图阅读 `rag.py`

读代码时先建立“它做什么、数据怎么流、会产生什么副作用”的地图，再深入具体语法或 API。对 `rag.py`，先抓住两条主流程：

```text
入库：Markdown → 解析 → 切块 → Embedding → 写入 Chroma
问答：问题 → Embedding → Chroma Top-K 检索 → 组织上下文 → LLM 回答
```

### 先找入口，再沿命令追踪

阅读顺序：`main()` → `make_parser()` → 目标处理函数 → 它调用的辅助函数。

- `make_parser()` 注册 `ingest`、`query`、`reset`，并将命令绑定到对应函数。
- `main()` 解析命令行参数，通过 `args.func(args)` 分发执行。
- `ingest()` 负责离线入库；`query()` 负责在线检索和可选问答；`reset()` 删除本地向量库。

### 两个主流程分别做什么

| 流程 | 输入 | 主要步骤 | 输出 / 副作用 |
| --- | --- | --- | --- |
| `ingest` | `docs/` 中的 Markdown、切块参数 | 解析文档 → 切 Chunk → 生成 Embedding → Chroma upsert | 写入 ID、正文、metadata 和向量；调用 Embedding API |
| `query` | 问题、Top-K、可选 metadata filter | 问题 Embedding → Chroma 检索 → 显示命中 → 可选构造上下文并调用 LLM | 检索片段；完整模式还会生成回答 |

`--retrieve-only` 会在显示检索结果后提前返回，不调用聊天模型。它方便区分检索问题和生成问题。

### 语法先认职责

- `set_defaults(func=ingest)`：把 CLI 子命令绑定到处理函数。
- `args.func(args)`：执行本次选中的处理函数。
- `for path in files`：逐个处理输入文档。
- `if condition: return`：条件成立时提前结束当前流程。
- `if __name__ == "__main__"`：直接运行文件时进入 `main()`。

遇到陌生语法或 API，先看它在这条数据流中承担什么职责；只有当它影响行为判断时，再查具体用法。比如 `split_text()` 先记住“按段落和字符上限切块，并保留 overlap”；遇到切块边界问题时再读循环细节。

### 阅读后的检查点

能用自己的话说明：

1. `ingest` 怎样把 Markdown 变成可检索记录？
2. `query` 怎样找到片段，什么时候才调用 LLM？
3. 向量库中的正文、embedding 和 metadata 分别有什么作用？
4. 命中片段不相关时，应该先检查检索还是生成？
5. 哪个命令会删除本地向量库？

阅读代码优先追入口、数据形状、控制分支和副作用；函数名与 API 参数可以在需要时再查。

-----------------------



## 文档入库命令

```bash
python rag.py ingest --chunk-size 500 --overlap 80
```

这条命令会读取 `docs/` 目录中的 Markdown 文档，将文档切分成 chunk，调用 Embedding 模型生成向量，然后把文本、向量和 metadata 写入本地 Chroma 向量库。

### 参数说明

- `python rag.py`：运行项目里的 RAG 命令行程序。
- `ingest`：选择文档入库流程（把 文档 按段落和字符上限切成 chunk）。
- `--chunk-size 500`：每个 chunk 最多约 500 个字符。项目按字符数切分，不是按模型 token 数。
- `--overlap 80`：相邻 chunk 尽量保留约 80 个字符的重叠，减少切分边界导致上下文丢失的情况。

运行后，向量数据保存在项目的 `.chroma/` 目录。首次运行前需要安装依赖，并在 `.env` 中配置 API Key 和模型参数。

### 反斜杠注意事项

命令末尾不要加 `\`：

```bash
python rag.py ingest --chunk-size 500 --overlap 80
```

在 shell 中，行末的 `\` 表示“命令还要接着下一行写”。如果单独粘贴一条以 `\` 结尾的命令，终端会等待下一行输入。

## Python 函数与命令行命令的关系

`python rag.py ingest` 不是 Python 按函数名直接调用 `ingest()`。它的意思是运行 `rag.py`，并把 `ingest` 作为命令行参数交给程序。只有代码把命令名注册并绑定到函数后，才能通过这种命令行形式选择函数执行。

本项目在 `make_parser()` 中用 `argparse` 注册命令：

```python
commands = parser.add_subparsers(dest="command", required=True)

ingest_parser = commands.add_parser("ingest")
ingest_parser.add_argument("--chunk-size", type=int, default=DEFAULT_CHUNK_SIZE)
ingest_parser.add_argument("--overlap", type=int, default=DEFAULT_OVERLAP)
ingest_parser.set_defaults(func=ingest)
```

- `add_subparsers(...)` 创建子命令入口。
- `add_parser("ingest")` 注册 `ingest` 命令。
- `add_argument(...)` 声明这个命令接受哪些选项。
- `set_defaults(func=ingest)` 把命令绑定到 `ingest` 函数。

之后 `main()` 调用 `parser.parse_args()` 解析命令行，再执行 `args.func(args)`。输入 `python rag.py ingest --chunk-size 500 --overlap 80` 时，`args.func` 指向 `ingest`，因此最终调用 `ingest(args)`。`query` 和 `reset` 也在 `make_parser()` 中以相同方式注册，并分别绑定到各自的函数。

**记忆锚点：** 命令行名称先由解析器注册，解析器再把它绑定到处理函数，`main()` 解析参数后通过绑定关系调用函数。普通 `def` 函数可以在 Python 代码里被调用，但不会自动成为 `python rag.py 函数名` 这种命令。

## SQLite 的系统目录

查看数据库中的表名，可以查询 SQLite 内置的 schema 目录：

```sql
SELECT name
FROM sqlite_master
WHERE type = 'table'
ORDER BY name;
```

- `sqlite_master` 是 SQLite 内置的 schema 目录表，记录数据库中的表、索引、视图和触发器等对象。
- `sqlite_schema` 是它的现代名称；`sqlite_master` 是为兼容旧版本保留的别名。
- `name` 是目录表中的字段，存放对象名称；`type = 'table'` 将结果限制为表。
- SQLite 还有其他用途不同的内部表，例如 `sqlite_sequence`（用于 `AUTOINCREMENT`）和可能存在的 `sqlite_stat` 系列表（查询规划统计信息）。它们不是 `sqlite_master` 的别名。

可以这样理解：`sqlite_master` / `sqlite_schema` 是“描述数据库里有哪些对象”的目录；其他内部表按各自用途保存数据。

## Chroma、SQLite 与 HNSW 的关系

在这个项目里，代码把数据交给 **Chroma**：

```text
rag.py → Chroma
          ├─ SQLite：管理文档、metadata 等数据
          └─ HNSW 索引文件：支持向量相似度搜索
```

所以：

- **Chroma** 是代码中使用的向量数据库。
- **SQLite** 是 Chroma 本地存储的一部分，由 Chroma 管理；代码没有单独写 SQL 把向量存进去。
- **DBX** 打开的是 Chroma 用到的 SQLite 文件，只能看到其中那部分数据；它不是在打开 Chroma 的完整向量搜索功能。
  - 本项目的向量索引以 `.bin` 文件保存；这是 Chroma 的存储方式，不能当作 SQLite 表在 DBX 中浏览。

理解检查：

> **代码把数据交给 Chroma；SQLite 保存部分文档、metadata 和管理信息；Chroma 用 HNSW 索引做相似度检索，并按余弦距离排序。**

## 为什么需要向量数据库

**传统关键词搜索关注文字是否匹配，向量搜索关注语义是否相似。**

### 向量与 Embedding

向量可以理解为：将一段文本转换成一组数字，用数字表示文本的语义特征。

像这种将问题转换为查询向量的转换过程就叫做 **Embedding（向量嵌入）**。

```text
原始文本 A
"Docker 如何实现容器数据持久化？"
        │
        ▼
Embedding 模型
        │
        ▼
转换后的向量（示意）
[0.21, 0.83, -0.15, 0.42, ...]

真实向量通常包含数百到数千个维度
```

再看另外三段文本：

| 文本 | 大致语义 |
| --- | --- |
| A：Docker 如何实现数据持久化？ | 容器数据存储 |
| B：容器删除后如何保留数据？ | 容器数据存储 |
| C：React 如何实现组件通信？ | 前端开发 |

Embedding 模型会将它们转换成向量。

A 和 B 的向量通常比较接近，A 和 C 的向量通常比较远。

这里的接近程度就是**向量相似度**。

### 向量数据库负责什么

它主要负责三件事：

1. **存储向量**：保存文本对应的向量，以及原始文本、文档 ID 等元数据。
2. **相似度检索**：给它一个查询向量，寻找最相似的向量。
3. **高效索引**：通过 ANN（近似最近邻）等索引算法，避免每次都遍历所有向量。

### RAG 工作流程

- **文档入库：** 知识库文档 → 文本切片 (Chunking) → Embedding（文本 → 数字向量）→ 向量数据库（存储向量 + 文档）
- **问题检索：** 用户提问 → Embedding（文本 → 查询向量）→ 相似度检索（向量数据库）→ 找到相关文档
- **生成回答：** 用户提问 + 相关文档 → 拼接 Prompt → LLM → 回答

**相关概念**

| 概念 | 一句话本质 |
| --- | --- |
| Embedding | 把文本转换成语义向量 |
| 向量数据库 | 存储向量并进行相似度检索 |
| RAG | 检索外部知识，再让 LLM 基于知识回答 |
| LangChain | 封装和组织 LLM 应用开发组件 |
| LangGraph | 管理有状态的 Agent 工作流 |

---------------------------------------

## ReAct

**一句话本质：ReAct 是一种让大模型循环进行「思考 → 行动 → 观察」的 Agent 执行模式。**

它解决的问题是：**LLM 仅凭已有信息无法完成复杂任务，需要通过调用外部工具获取信息，再根据结果决定下一步行动。**

| 概念 | 解决的问题 | 本质 |
| --- | --- | --- |
| LLM | 理解和生成内容 | 模型能力 |
| Tool Calling | 让模型能够请求调用外部工具 | 工具调用机制 |
| ReAct | 让模型根据任务反复思考、调用工具、观察结果 | Agent 执行模式 |
| Agent Loop | 管理上述循环的执行过程 | 程序控制逻辑 |

### 需要掌握的核心认知

| 关键词 | 记住什么 |
| --- | --- |
| Reasoning | 根据当前上下文决定下一步 |
| Acting | 执行具体操作，通常通过工具调用 |
| Observation | 获取外部环境反馈 |
| Agent Loop | 控制推理与行动反复执行 |
| Stop Condition | 判断任务何时完成、何时停止 |

- ReAct：Agent 如何思考和行动。
- RAG：Agent 如何获取外部知识。
- MCP：Agent 如何连接和使用标准化工具。
- LangGraph：如何编排具有状态、分支和循环的 Agent 工作流。
