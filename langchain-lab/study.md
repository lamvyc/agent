# LangChain 实验学习笔记

## 用职责地图阅读 `lab.py`

先把文件看成一组可独立运行的 LangChain 小实验：CLI 命令选择实验，处理函数展示一个组件或一条组合链。

```text
命令行 → make_parser() 注册命令 → main() 分发到 run_*()
                                      ├─ llm / prompt / structured
                                      ├─ tool
                                      ├─ retrieve
                                      └─ rag
```

### 先从命令入口定位实验

阅读顺序：`make_parser()` → `main()` → 对应 `run_*()` → 其调用的模型、检索或格式化辅助函数。

- `make_parser()` 注册 `llm`、`prompt`、`structured`、`tool`、`retrieve`、`rag`，并绑定各自处理函数。
- `main()` 解析参数后通过 `args.func(args)` 分发；检索和 RAG 命令还接收问题文本。
- `load_settings()` 统一读取实验配置；`get_model()` 创建聊天模型；`get_retriever()` 连接复用的 Chroma 集合。

### 命令与数据流

| 命令 | 主要职责 | 关键数据流 / 可观察结果 |
| --- | --- | --- |
| `llm` | 展示直接模型调用 | Prompt → `AIMessage`；同时打印消息对象和 `.content` |
| `prompt` | 展示模板、Runnable 组合和字符串解析 | 输入字典 → Prompt → ChatModel → `StrOutputParser` → 字符串 |
| `structured` | 展示结构化解析 | Prompt + 格式指令 → 模型文本 → Pydantic 校验对象 |
| `tool` | 展示工具调用协议 | 模型请求 → 程序匹配并执行工具 → `ToolMessage` → 模型最终回答 |
| `retrieve` | 单独检查召回 | 问题 → Retriever → `Document` 列表及来源 |
| `rag` | 组合检索与生成 | 问题 → `documents` → `context` → `answer`；中间字段保留在结果中 |

`bind_tools()` 只让模型看到工具 schema；真正执行发生在 `run_tool()`。`retrieve` 则刻意与 `rag` 分开，便于先确认召回质量，再判断生成环节。

### 阅读后的检查点

1. 哪些命令返回 `AIMessage`，哪些会把它转换成字符串或 Pydantic 对象？
2. 工具调用请求和工具执行分别由谁负责？
3. `retrieve` 与 `rag` 的职责边界在哪里？
4. `rag` 中 `assign` 保留了哪些中间结果？

遇到 LangChain API 时，先沿输入输出类型读数据流；类型能否衔接，决定 Runnable 组合是否成立。

## 一、把 LangChain 放在技术栈中的位置

LangChain 位于应用代码和模型 / 检索后端之间，提供一组可组合的接口和适配器。它不是 LLM，也不是向量数据库，更不会自动让应用拥有 Agent 能力。

```text
应用逻辑
  └─ LangChain Runnable 组合
       ├─ ChatModel → 模型服务
       ├─ Retriever → Chroma / 其他检索后端
       ├─ Tool → 应用自己提供的函数
       └─ Parser → 应用需要的输出形态
```

实验 1 直接调用 OpenAI SDK 和 Chroma；实验 2 用 LangChain 包装模型、Chroma Retriever，并用 LCEL 描述调用链。底层仍是同一模型 API 和同一向量集合。

## 二、核心调用链

### 1. ChatModel

`ChatModel.invoke(...)` 通常返回 `AIMessage`，而不是裸字符串。消息文本在 `content` 中，工具调用请求在 `tool_calls` 等字段中，响应还可能携带用量和元数据。

理解锚点：**模型调用返回一条消息；下游要什么类型，由后续组件明确转换。**

### 2. Prompt Template

`ChatPromptTemplate` 描述系统消息和用户消息的结构，花括号变量由运行时字典填充。它解决的是“如何稳定组织输入”，并不负责检索事实或保证模型输出正确。

### 3. OutputParser

本实验用 `PydanticOutputParser`：

```text
模型文本 → JSON 解析 → Pydantic 字段 / 类型校验 → Python 对象
```

Parser 运行在生成之后。它可以发现格式错误或字段不满足 schema，但普通解析器不会自动修复模型回复。现代模型也常有原生 Structured Output 接口；选择 Parser 的理由是让“生成”和“解析”两个环节边界清楚。

`StrOutputParser` 做的事情更简单：从 `AIMessage` 提取文本，方便终端打印或交给字符串处理逻辑。

### 4. Tool 与 Tool Calling

```text
模型看到工具 schema
→ 模型返回工具名称 + 参数（请求）
→ 应用校验并执行对应函数
→ 应用把结果作为 ToolMessage 回传
→ 模型根据观察结果继续回答
```

工具定义让模型知道可用能力；`bind_tools` 把 schema 暴露给模型。它本身不执行函数。执行工具的代码、异常处理、授权和副作用控制仍属于应用。

本实验只有一轮工具调用来显示机制。多个工具、多轮决策和循环停止条件属于 Agent Loop / LangGraph 进一步处理的问题。

### 5. Retriever

Retriever 将检索实现收敛到 `invoke(query) -> list[Document]`。底层可以是向量库、关键词搜索、数据库查询或自定义逻辑。此项目的 Chroma Retriever 仍需 embedding 模型把问题转换成与入库时相同空间中的查询向量。

先独立运行 `retrieve`，是为了把“召回质量”从“回答质量”里拆开检查。

## 三、Runnable 与 LCEL

Runnable 提供统一调用方式，常用 `invoke`（单次）、`batch`（批量）和 `stream`（流式）。Runnable 可以通过 `|` 接成顺序数据流，也可以用映射和 `assign` 组合分支与字段。

```text
Runnable A 的输出类型 = Runnable B 接受的输入类型
A | B 才能正确组合
```

例如：

```python
chain = prompt | model | StrOutputParser()
answer = chain.invoke({"topic": "Retriever"})
```

RAG 命令用 `assign` 连续保留并增加状态字段：问题、检索文档、格式化上下文、最终答案。它让数据流在代码中可见；当链路更复杂时，可用 trace / callback 观察各 Runnable 的输入输出。

## 四、RAG 的职责边界

```text
文档入库（实验 1）
Markdown → chunk → embedding → Chroma

问题运行（实验 2）
question → Retriever → Documents → context Prompt → ChatModel → Parser → answer
```

- Chroma 存储并检索向量和文档。
- Retriever 提供统一检索调用。
- Prompt 把检索证据和问题放进模型输入。
- ChatModel 根据输入生成。
- Parser 把响应转换成应用需要的形态。
- LCEL 组合这些步骤，不替代任一底层职责。

检索到不相关内容时，调 Prompt 不一定能解决；先看 `retrieve`。证据正确但答案编造时，再看上下文组织和 Prompt，也要记住提示词不是强制约束。

## 五、常见问题定位

| 现象 | 优先检查 |
| --- | --- |
| API key / base URL 报错 | `.env` 是否加载、服务地址是否正确、聊天与 embedding 模型名是否被服务支持 |
| Retriever 返回空 / 报 collection 错误 | 实验 1 是否完成 ingest，collection 名是否仍为 `technical_docs` |
| Retriever 结果明显不对 | embedding 模型是否与入库一致、query 是否清楚、Top-K 和原始 chunk 是否合适 |
| Parser 抛格式错误 | 查看模型原始文本、格式指令和 Pydantic 字段；解析失败不代表 API 调用失败 |
| 没有 Tool Call | 当前模型 / 兼容服务是否支持工具调用，工具描述和问题是否明确 |
| Tool 调用了但回答没有用结果 | `ToolMessage.tool_call_id` 是否对应本次调用，工具结果是否追加到消息列表 |
| LCEL 类型报错 | 检查每一段 Runnable 的输入、输出类型，以及 `assign` 中传递的字段 |

## 六、二八法则：本实验的重点

优先掌握这条最小认知骨架：

```text
Prompt 定义输入
→ Model 生成 AIMessage
→ Tool 请求由应用执行 / Retriever 获取外部资料
→ Parser 转换输出
→ Runnable 把步骤组合成可执行数据流
```

暂时不需要遍历 LangChain 全部组件。出现记忆、复杂 Agent 状态、审批、分支循环等具体需求时，再判断是否引入 LangGraph 或其他组件。
