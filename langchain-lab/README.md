# 实验 2：LangChain

一个可以手动观察每一步的最小 LangChain 项目：单次 ChatModel 调用 → Prompt Template → Structured Output → Tool Calling → Chroma Retriever → RAG Chain。

目标：理解 LangChain 如何用统一的 Runnable 接口，把模型、提示词、工具、检索器和解析器连接起来。

手动完成：
1. 调用一次 LLM，观察 ChatModel 返回的 `AIMessage`。
2. 使用 Prompt Template 填充变量，并把文本解析器接到模型后面。
3. 使用 Pydantic OutputParser 得到带类型和校验的结构化结果。
4. 让模型请求调用工具，由程序执行工具，再把工具结果交回模型。
5. 把实验 1 的 Chroma 向量库包装成 Retriever，单独检查返回的 Document。
6. 用 LCEL 把 Retriever、Prompt、ChatModel 和 OutputParser 组合成 RAG Chain。

重点理解：
- ChatModel
- PromptTemplate
- OutputParser
- Tool 与 Tool Calling 的职责边界
- Retriever
- Runnable / LCEL

本实验复用 `../rag-vector-lab/.chroma` 和其中的文档。先完成实验 1 的入库；LangChain 实验不会再次切块或生成文档向量。

## 1. 准备环境

需要 Python 3.10 或更高版本，以及可调用的 OpenAI 兼容 API。此实验使用 LangChain 1.x 的拆分包：`langchain-core` 放通用接口与 LCEL，`langchain-openai` 提供 OpenAI 兼容模型，`langchain-chroma` 提供 Chroma 适配。

```bash
cd langchain-lab
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

编辑 `.env`，填写 `OPENAI_API_KEY`。兼容服务可配置 `OPENAI_BASE_URL`；聊天模型和 embedding 模型名称应与服务端支持的模型一致。也可以直接复用 `rag-vector-lab/.env`，但新建的 `.env` 更容易明确本实验使用的参数。`.env` 已加入 `.gitignore`。

如果还没有向量库，先按 [实验 1 的 README](../rag-vector-lab/README.md) 安装依赖、配置 API，并运行：

```bash
cd ../rag-vector-lab
python rag.py ingest
```

## 2. 调用一次 ChatModel

```bash
cd ../langchain-lab
python lab.py llm
```

结果先打印完整 `AIMessage`，再打印它的 `content`。ChatModel 的标准输出是消息对象，里面除文本外还可能有 tool calls、usage、响应元数据等信息；需要字符串时再明确提取。

理解重点：LangChain 的模型接口统一了调用方式，但并没有把模型响应变成“只有文本”。

## 3. 使用 Prompt Template 与 LCEL

```bash
python lab.py prompt
```

代码把 `ChatPromptTemplate`、`ChatModel`、`StrOutputParser` 用 `|` 串在一起：

```text
输入字典 → PromptValue / 消息 → AIMessage → str
```

改 `lab.py` 中的 `{style}`、`{topic}` 或调用参数，观察模板如何把变量注入消息。这里的 `|` 表示 Runnable 组合，不是普通 shell 管道；每一段的输出会成为下一段的输入。

理解重点：Prompt 管输入结构，ChatModel 负责生成，Parser 负责把模型响应转换成下游需要的形态。

## 4. 使用 Structured Output / OutputParser

```bash
python lab.py structured
```

`PydanticOutputParser` 根据 `ConceptCard` 生成格式要求，并把模型文本解析、校验为 Pydantic 对象。命令同时打印对象和字典形式。

思考：如果模型返回了缺字段或无效 JSON，Parser 会在模型调用成功后报解析错误。Parser 不会让模型输出天然正确，它负责解析与校验。支持原生结构化输出的模型还可以使用 `with_structured_output()`；本实验选择 Parser，是为了把输出解析这个 Runnable 环节单独观察出来。

## 5. 实现一次 Tool Calling

```bash
python lab.py tool
```

执行链路：

```text
模型选择工具并生成 tool_call
→ 程序按名称找到工具并执行
→ ToolMessage 用 tool_call_id 关联结果
→ 再次调用模型组织最终回答
```

工具 `lookup_service_price` 只查本地演示数据，不访问外部系统。关注首次模型响应中的 `tool_calls`，然后对照工具执行结果和第二次模型回答。

模型只会提出工具调用请求；真正执行函数的是你的程序。若服务端模型没有发起调用，检查该模型是否支持 Tool Calling，或换成服务端支持的模型。这个示例为了便于观察只处理本次响应中的工具调用，不包含 Agent 的多轮循环、重试和权限审批。

## 6. 单独运行 Retriever

```bash
python lab.py retrieve "为什么需要把文档切成 chunk？"
```

Retriever 把 query 交给同一 embedding 模型向量化，再从实验 1 的 Chroma 集合取 Top-3 `Document`。输出会展示来源、topic、chunk 序号和正文。

验证：先检查这些命中片段是否真的包含问题答案。若没有，问题在生成之前的检索阶段，不是 LLM 没有“读懂”资料。

注意：检索器在这里从共享 `.chroma` 目录打开相同 collection。embedding 模型必须和入库时相同，否则查询向量和库内向量不在同一空间。

## 7. 运行 RAG Chain

```bash
python lab.py rag "为什么需要把文档切成 chunk？"
```

这条 LCEL 链使用 `RunnablePassthrough.assign` 保留问题并添加 `documents`、`context`、`answer`：

```text
{question}
   ↓ Retriever
{question, documents}
   ↓ 格式化文档
{question, documents, context}
   ↓ Prompt | ChatModel | StrOutputParser
{question, documents, context, answer}
```

程序会先显示本次链里的检索片段，再显示回答。这样可以分别判断：Retriever 有没有找对证据，以及模型有没有遵守基于证据回答的 Prompt。

理解重点：LCEL 不是新的模型能力，它把实现统一 `invoke` 接口的 Runnable 声明式连接起来。`assign` 是保留已有输入并追加字段；`|` 是把前一步输出交给后一步。

## 命令速查

| 命令 | 观察对象 |
| --- | --- |
| `python lab.py llm` | ChatModel 的 `AIMessage` |
| `python lab.py prompt` | Prompt → Model → String Parser |
| `python lab.py structured` | Pydantic OutputParser 的结果 |
| `python lab.py tool` | tool call、程序执行、ToolMessage、最终回答 |
| `python lab.py retrieve "问题"` | Retriever 返回的原始 Document |
| `python lab.py rag "问题"` | 检索、上下文、生成串起来的 LCEL |

## 实验建议

1. 在 `prompt` 中调整模板文字和变量，区分模板定义与运行时输入。
2. 修改 `ConceptCard` 字段，再看 Parser 格式要求和验证对象如何变化。
3. 把 `tool` 的问题改成 SKU-200，并观察模型参数、工具结果和最终回答的对应关系。
4. 对同一问题先运行 `retrieve` 再运行 `rag`，先看证据，再判断生成是否忠实。
5. 问一个知识库里没有的问题，观察证据是否不足、模型是否承认不知道。
6. 修改 `k=3`，比较检索上下文变多后答案是否更完整，还是引入噪声。

## 关键概念速记

- **ChatModel**：接收消息输入并返回消息对象的模型接口。
- **PromptTemplate**：把运行时变量填入提示词结构，组织模型输入。
- **OutputParser**：将模型输出转换成字符串、JSON 或经校验的数据对象。
- **Tool**：带名称、描述和参数 schema 的可调用函数；模型生成调用请求，应用程序执行它。
- **Retriever**：接收查询并返回相关 `Document` 的检索接口；它统一了检索调用，不限定底层一定是向量数据库。
- **Runnable**：LangChain 组件的统一执行接口，常用 `invoke`、`batch`、`stream`。
- **LCEL**：用 `|` 和 Runnable 组合构建数据流；每段的输入输出类型决定组合是否成立。
