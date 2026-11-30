# 实验 8：最小 AI Coding 工作流原型

把前七个实验的关键能力串成一条可恢复的开发工作流：RAG 检索项目资料 → 结构化需求 → 设计 → 编码 Agent → 人工批准写入 → Docker 测试 → 失败返工 → 最终人工审核。

这个原型限定为一个 Todo API 教学项目，并固定代码文件与测试契约。重点是看清端到端的数据流和控制流，不是直接对任意仓库开放写入权限。

手动完成：
1. 从实验 1 的 Chroma 知识库检索技术资料，并保留来源信息。
2. 由需求 Agent 输出结构化验收条件，再由设计 Agent 输出方案。
3. 由编码 Agent 读取当前文件并生成修改提议。
4. 使用 SQLite Checkpointer 保存工作流 State，并用 `thread_id` 标识流程。
5. 在写文件前通过 `interrupt()` 暂停；人工批准后才调用文件工具。
6. 在 Docker 中执行固定测试命令，将退出码和日志写回 State。
7. 测试失败时通过条件边返回编码节点；返工代码再次经过审核。
8. 测试通过后完成最终审核，并练习退出后通过相同 `thread_id` 恢复。

重点理解：
- 端到端 State：需求、RAG 证据、代码提议、审核反馈和测试日志如何交接。
- Node 与 Edge：Agent 节点做工作，条件边控制分支和返工。
- RAG 证据：检索结果是上下文依据，来源必须保留以便复核。
- Interrupt 与 Checkpointer：前者等待外部输入，后者保存流程状态和恢复位置。
- 工具权限：allowlist 限制文件范围，固定测试工具限制执行命令。
- RetryPolicy 与业务回路：节点临时错误重试和测试失败返工是不同机制。
- 副作用与恢复：checkpoint 不会回滚文件写入，工具必须考虑重复执行。

## 1. 准备前置条件

1. 完成实验 1 的知识库入库，确认 `rag-vector-lab/.chroma` 存在。
2. 安装并启动 Docker Desktop；测试使用 `python:3.12-slim` 容器。
3. 创建本实验环境并配置 API：

```bash
cd ai-coding-prototype
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

配置支持 Embedding、Chat Completions 和结构化输出的模型 API。

## 2. 查看工作流图

```bash
python workflow.py graph
```

```text
RAG → 需求分析 → 设计 → 编码 → 人工审核
                                  ├─ revise → 编码
                                  └─ approve → 写文件 → Docker 测试
                                                        ├─ 失败 → 编码返工
                                                        └─ 通过 → 最终审核
                                                                   ├─ revise → 编码
                                                                   └─ approve → END
```

## 3. 启动一条工作流

本实验固定的代码契约是：`todo_app.py` 实现 `add_task(title)` 和 `list_tasks()`，并通过 `workspace/tests/` 中的单元测试。需求可以在此基础上调整实现细节；扩大功能范围时，需要先同步扩展验收测试。

```bash
python workflow.py run "实现一个内存版 Todo API：添加任务时保存标题并标记未完成，支持列出任务" --thread-id todo-capstone --force-failures 1
```

第一次运行会：

1. 用实验 1 的 Chroma 集合检索技术资料。
2. 由需求 Agent 输出结构化验收条件。
3. 由设计 Agent 生成设计说明。
4. 编码 Agent 通过受限工具读取当前源文件并生成完整修改草案。
5. 在 `pre_apply_review` 中暂停，显示当前代码、提议代码和验收条件。

此时**代码还没有写入工作区**。

## 4. 人工批准后应用代码

查看暂停状态：

```bash
python workflow.py status --thread-id todo-capstone
```

批准写入并运行测试：

```bash
python workflow.py resume --thread-id todo-capstone --decision approve
```

只有批准后，`apply_code` 节点才调用 `write_project_file` 写入 `workspace/todo_app.py`。之后 `testing_agent` 调用 `run_project_tests`；工具固定执行 Docker 中的 unittest，不接收模型提供的 shell 命令。

如果第一次真实测试通过，`--force-failures 1` 会仅为教学目的强制图走一次失败边。此时工作流会把测试输出交回编码 Agent，重新生成修改并再次暂停等待写入审核。这个开关不会修改测试文件，也不伪造测试日志，只覆盖本轮的路由判定。

## 5. 走完返工循环和最终审核

收到返工后的暂停后再次批准：

```bash
python workflow.py resume --thread-id todo-capstone --decision approve
```

测试通过后会暂停在最终审核节点。确认测试结果和状态后完成：

```bash
python workflow.py status --thread-id todo-capstone
python workflow.py resume --thread-id todo-capstone --decision approve
```

也可以在任一审核阶段要求修改：

```bash
python workflow.py resume --thread-id todo-capstone --decision revise --feedback "请处理空标题，并保持现有 API 返回结构。"
```

修改意见写入 State，交给编码 Agent；随后生成新提议、再次人工批准写入、再运行测试。

## 6. Checkpoint 与恢复

SQLite 文件位于 `.checkpoints.sqlite`。暂停后退出终端，再运行 `status` 或 `resume` 仍能找到同一条流程；恢复必须传入原 `thread_id`。一个 thread ID 只启动一次，新的开发任务使用新 ID。

`reset-workspace` 仅将 `todo_app.py` 恢复为初始教学版本，不删除测试文件，也不删除 checkpoint：

```bash
python workflow.py reset-workspace
```

## 节点与 State 对照

| 节点 | 主要读取 | State 更新 / 副作用 |
| --- | --- | --- |
| `retrieve_docs` | 用户需求、Chroma | `retrieved_docs` |
| `requirements_agent` | 需求、检索上下文 | 结构化 `requirements` |
| `design_agent` | requirements、RAG 片段 | `design` |
| `coding_agent` | 规范、现有文件、测试或审核反馈 | `proposed_code` |
| `pre_apply_review` | 代码提议和验收条件 | interrupt；批准或修改意见 |
| `apply_code` | 已批准的 proposed_code | 调用受限文件工具写入单一文件 |
| `testing_agent` | 已写入的项目 | Docker 测试结果、退出码、通过状态 |
| `final_review` | 测试输出 | interrupt；批准完成或要求返工 |

## 实验限制

- RAG 复用实验 1 的本地知识库；如果集合不存在或向量维度不匹配，流程会报错，不会悄悄跳过证据。
- 结构化需求和代码生成依赖模型服务支持相应能力。
- 文件工具只读指定文件，只写 `todo_app.py`。
- 测试工具固定运行 `python -m unittest discover -s tests -v`；容器无网络、只读挂载工作区、非 root 并受 CPU、内存、进程数和超时限制。
- 审核节点放在文件写入前；每次返工生成的新代码也必须再次审核。
- 本机 Docker 不是面向不可信多租户代码的生产沙箱；生产方案还要考虑隔离强度、镜像来源、资源配额、日志清理、凭证隔离和审计。
- Checkpoint 保存 LangGraph 状态，不会回滚文件系统副作用。本例的整文件写入可重复执行；真实工具还要设计幂等性、事务或补偿逻辑。
