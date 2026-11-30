# agent开发

**原理驱动型工程师**

- 知道问题是什么。
- 知道技术方案为什么这样设计。
- 能判断 AI 生成的代码是否合理。
- 能够在不同框架之间迁移能力。

## Agent核心拆解

> Agent = 大模型（大脑）+ 记忆 + 工具 + 规划 + 反思，通过 ReAct 循环串起来；复杂任务拆给多智能体协作；MCP 是工具接入的统一协议；工作流则是"写死流程"的 Agent 雏形。

| Agent 部分 | 常见技术关键词                                               | 作用                                                         |
| ---------- | ------------------------------------------------------------ | ------------------------------------------------------------ |
| **大模型** | **LLM**、Transformer、Prompt Engineering、上下文窗口、结构化输出 | 理解任务，生成回答、计划或工具调用                           |
| **记忆**   | **上下文记忆**、对话摘要、长期记忆、向量数据库、Embedding、**RAG**、状态检查点 | 找回过去的信息，并在多轮或长任务中维持状态                   |
| **工具**   | **Tool Calling / Function Calling**、API、代码执行、搜索、**MCP** | 把模型生成的动作交给外部系统执行；MCP 提供统一的工具接入协议 |
| **规划**   | **Task Decomposition**（任务拆解）、任务图 / DAG、Planner、ReAct、状态机 | 把目标拆成步骤，并根据执行结果选择下一步                     |
| **反思**   | **Self-Reflection**、Critique、Verifier / Evaluator、结果校验、重试策略 | 检查答案或执行结果，发现问题后修正或重试                     |

工作流是"人定流程、模型填空"，Agent 是"模型自己决定下一步干什么"。

> 循环管当下，规划管未来，记忆管过去，反思管质量，MCP 管外接，多智能体管规模，工作流管确定性。

**Agent 本质上不是一种全新的智能技术，而是围绕 LLM 构建的一套上下文管理、工具执行和任务调度系统。**

未来 Agent 的竞争力，可能越来越不在于谁更会封装 LLM，而在于**谁能更可靠地管理上下文、执行环境和任务状态**。因为模型影响判断质量，工具扩大能完成的任务范围，运行时决定这些能力能否稳定地用起来。换一个模型可能让任务从做不对变成做得对，换一套执行机制也可能让任务从偶尔成功变成可以长期运行。

```
# 描述 Agent 做决策时依赖什么
Agent = LLM + Context + Tools + State

# 描述 运行时怎样让决策变成可控的执行
Agent Runtime = Agent + Loop + Execution Control
```

### Agent可以拆分成四个部分

- **LLM（大脑）** 根据输入生成下一步输出
- **Context（上下文）** System Prompt + 历史消息 + 工具定义 + 外部信息
- **Tools（执行能力）** API、数据库、文件系统、浏览器、终端等
- **Loop（控制循环）** 模型决策 → 执行工具 → 返回结果 → 再次决策

| 概念       | 我的补充                                                                   |
| ---------- | -------------------------------------------------------------------------- |
| LLM        | 可以抽象成输入输出函数，但底层是基于 Token 的概率生成过程                  |
| 记忆       | 不只是历史消息数组，还涉及摘要、长期记忆检索、状态持久化                   |
| 工具调用   | 不只是 JSON 输出，模型还需要经过工具调用相关的训练和对齐                   |
| 上下文     | 不只是历史消息，还包含系统提示词、工具定义、工具结果等                     |
| KV Cache   | 缓存 Transformer 推理过程中产生的 Key/Value，前缀复用是常见优化方式        |
| Agent      | Prompt + Tools 是最简单的抽象，实际还需要状态和执行策略                    |
| Agent Loop | 不只是循环，还要处理终止条件、异常、超时、最大迭代次数                     |
| ReAct      | 是 Reasoning + Acting 的模式，不是简单地多套一层循环                       |
| MCP        | 不只是工具描述标准化，还定义了客户端与服务端的通信协议、能力发现和调用机制 |
| Skill      | 不只是提示词，还可以包含操作流程、脚本、参考资料和执行约束                 |
| RAG        | 不只是向量数据库，还包括文档解析、切分、检索、重排和上下文组装             |
| 多智能体   | 不一定并行，本质是多个 Agent 之间的任务分工、通信和协调                    |
| 子智能体   | 可以理解为 Agent 的委派机制，通常还需要处理结果回传和权限隔离              |
| 心跳       | 定时触发是一种实现，真正有价值的是周期性检查和主动任务执行                 |

### Agent 技术分层

- **L1：模型层** LLM API、Token、上下文窗口、KV Cache、Prompt Caching、Tool Calling
- **L2：能力层** Tools、MCP、Skills、RAG、Memory
- **L3：执行层** Agent Loop、ReAct、State、Retry、Checkpoint、Human-in-the-loop
- **L4：编排层** Multi-Agent、Sub-Agent、Workflow、任务调度、消息通信
- **L5：应用层** Coding Agent、客服 Agent、数据分析 Agent、自动化 Agent

ReAct 循环：Agent 的心跳

ReAct = **Reasoning（推理）****+ **Acting（行动）。模型在一个循环里交替产出 **Thought（思考）→ Action（行动/调工具）→ Observation（观察结果）**，直到得出最终答案。

它和普通多轮对话的区别在于：多轮对话只是上下文延续，而 ReAct 有显式的"思考—行动—观察"闭环，模型能**主动调用外部工具并根据结果调整决策**。



### 如果是学习 Agent，我建议优先掌握这些

按照二八原则，我会把真正值得亲手实现的内容压缩到 6 个：

| 优先级 | 实践项目           | 真正理解的东西                    |
| ------ | ------------------ | --------------------------------- |
| 1      | 原生 API 对话程序  | Messages、上下文、Token           |
| 2      | Tool Calling Agent | 工具定义、调用、结果回传          |
| 3      | Agent Loop         | 循环、终止、异常处理              |
| 4      | RAG Agent          | 文档检索、上下文注入              |
| 5      | Memory Agent       | 短期记忆、长期记忆、状态持久化    |
| 6      | Coding Agent       | 文件系统、Shell、权限、上下文压缩 |

> 尤其建议你亲手写一个不依赖 LangChain 的 Tool Calling Agent。

只用官方 SDK，几十行到一两百行代码就能把核心机制跑通。

然后再去读 OpenCode 或 Pi 的源码，你会发现很多原来觉得复杂的东西，其实都是在解决你已经亲手遇到过的问题。

## 如何学习agent

不建议你从头学习一大堆 AI 框架。

> **核心：能够不依赖框架独立开发 Agent，能够基于成熟 Coding Agent 二次开发，能够理解底层运行机制。**

### 核心技术栈：必须掌握

这是你真正需要投入时间的部分。**Python 不需要学成专业后端工程师，但异步编程、类型系统、Pydantic 必须掌握。**因为 Agent 开发会大量涉及异步 API、并发工具调用和数据结构校验。

| 技术                | 掌握内容                                    | 优先级 |
| ------------------- | ------------------------------------------- | ------ |
| Python              | 基础语法、异步编程、类型注解、Pydantic      | 必须   |
| LLM API             | OpenAI API、Messages、Streaming、结构化输出 | 必须   |
| Tool Calling        | 工具定义、参数校验、调用、结果回传          | 必须   |
| Agent Loop          | ReAct、循环控制、异常处理、终止条件         | 必须   |
| Context Engineering | Prompt、上下文组装、Token、上下文压缩       | 必须   |
| RAG                 | Embedding、向量检索、Rerank、混合检索       | 必须   |
| Memory              | 短期记忆、长期记忆、摘要、持久化            | 必须   |
| FastAPI             | API、SSE、WebSocket、异步任务               | 必须   |
| 数据库              | PostgreSQL、Redis                           | 必须   |
| Docker              | 镜像、容器、数据卷、网络、Compose           | 必须   |

**面试最应该掌握的知识点**

- RAG：解决大模型不知道企业内部知识的问题。
- LangChain：解决开发者如何组合模型、数据和工具的问题。
- LangGraph：解决 Agent 如何根据任务状态自主决定下一步的问题。

| 技术      | 优先掌握                             | 后续深入                                |
| --------- | ------------------------------------ | --------------------------------------- |
| RAG       | 文档切分、Embedding、向量检索、Top-K | 混合检索、Rerank、GraphRAG              |
| LangChain | Model、Prompt、Retriever、Tool       | LCEL、Callbacks、Output Parser          |
| LangGraph | State、Node、Edge、条件路由          | Checkpoint、Human-in-the-loop、多 Agent |

### Agent 生态：重点掌握

这些技术不需要全部深入，但需要知道它们解决什么问题。

#### 1. LangGraph

掌握 State、Node、Edge、Conditional Edge、Checkpoint。

> **重点学习**
>
> 理解复杂 Agent 工作流和状态管理。

#### 2. MCP

掌握 MCP Client、Server、Tools、Resources、Prompts。

> **重点学习**
>
> 理解 Agent 如何连接外部工具和服务。

#### 3. OpenCode / Pi

阅读架构，理解工具系统、会话管理、上下文压缩、权限控制。

> **重点学习**
>
> 从二次开发角度理解 Agent Runtime。

#### 4. LlamaIndex

理解数据加载、索引、检索、Rerank。

> 了解即可

#### 5. Hugging Face

了解 Transformers、模型部署、Embedding 模型、模型量化。

> 了解即可

### 工程化技术栈：决定能不能做企业项目

这部分很容易被 Agent 教程忽略，但实际上非常重要。

| 技术              | 需要掌握什么                     |
| ----------------- | -------------------------------- |
| PostgreSQL        | Agent 会话、任务、消息、执行记录 |
| Redis             | 缓存、任务状态、分布式协调       |
| Celery / 消息队列 | 异步任务、后台执行               |
| Docker            | Agent 隔离运行环境               |
| Docker Sandbox    | 工具执行、代码执行隔离           |
| SSE / WebSocket   | 实时输出、工具调用状态展示       |
| pytest            | Agent 单元测试、集成测试         |
| LLM Evaluation    | 测试集、准确率、工具调用成功率   |
| Langfuse          | Trace、Token 消耗、调用链、评测  |

#### 尤其是 Docker Sandbox。

如果你未来想做 Coding Agent，让模型执行 Python、Shell、修改文件，就必须考虑：

- 文件系统隔离
- 网络访问控制
- CPU / 内存限制
- 执行超时
- 命令权限
- 容器销毁和资源回收

这也是普通聊天 Agent 和 Coding Agent 很大的区别。

### 我更建议你用三个项目掌握这些技术

不要学一个技术就做一个 Demo。尽量通过项目串联。

#### 项目 1：原生 Agent Runtime

**Python + OpenAI SDK + FastAPI**

实现 Tool Calling、Agent Loop、Memory、RAG、MCP。

> 目标：不依赖 LangChain，独立实现 Agent。

#### 项目 2：Coding Agent 二次开发

**基于 OpenCode 或 Pi。**

实现自定义工具、Skill、上下文管理、子智能体、权限控制。

> 目标：理解真实 Coding Agent 的 Runtime。

#### 项目 3：Docker Agent 执行沙箱

**Docker + FastAPI + Redis + PostgreSQL。**

实现代码执行、任务队列、容器隔离、超时回收、执行日志。

> 目标：掌握 Agent 工程化和生产环境安全问题。

### 最后，我给你一个学习上的取舍建议：

```
前端工程能力（已有）
        +
Python / FastAPI（补齐）
        +
LLM API / Agent Runtime（核心）
        +
RAG / MCP / LangGraph（生态）
        +
Docker / Redis / PostgreSQL（工程化）
        ↓
     Agent 应用开发工程师
```

我最不建议你做的事情，就是花一个月时间分别学习十几个 Agent 框架。

> **先用原生 API 把 Agent 的底层机制写出来，再用 OpenCode/Pi 理解成熟 Runtime，最后用 Docker 把它工程化。**
