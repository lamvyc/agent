# 最小 AI Coding 原型学习笔记

## 用职责地图阅读 `workflow.py`

先从 StateGraph 的节点和路由读出主流程，再回到各节点看模型、文件工具和 Docker 如何产生状态更新或外部副作用。

```text
CLI run → retrieve_docs → requirements_agent → design_agent → coding_agent
                                                          ↓
                                                 pre_apply_review
                                           revise ↙             ↘ approve
                                      coding_agent              apply_code
                                                                    ↓
                                                             testing_agent
                                                    fail ↙             ↘ pass
                                              coding_agent          final_review
                                                                  ↙         ↘
                                                            revise          done
```

### 入口与工作流构建

阅读顺序：`main()` / `run_workflow()` → `build_builder()` → 当前节点函数 → 对应路由函数。

- CLI 的 `run`、`resume`、`status`、`reset-workspace`、`graph` 分别负责启动、恢复、查看、重置和展示工作流。
- `State` 是跨节点交接的数据；节点返回局部字段更新，`events` 通过 reducer 累积执行轨迹。
- `build_builder()` 注册节点和边，`open_graph()` 配置 SQLite Checkpointer；`thread_id` 定位可恢复的工作流。

### 节点职责与副作用

| 节点 / 函数 | 读什么 | 写什么或产生什么影响 |
| --- | --- | --- |
| `retrieve_docs` | 用户需求、Chroma 集合 | 检索证据并写入 `retrieved_docs` |
| `requirements_agent` / `design_agent` | 需求、检索上下文 | 结构化验收条件、设计方案 |
| `coding_agent` | 需求、设计、当前文件、反馈 | `proposed_code`；此时还不改文件 |
| `pre_apply_review` | 代码草案和验收条件 | interrupt 等待 approve / revise，并保存审核反馈 |
| `apply_code` | 已批准的草案 | 写入 allowlist 中的 `todo_app.py`，这是文件副作用 |
| `testing_agent` | 文件和固定测试命令 | Docker 执行结果、退出码和分支判断 |
| `final_review` | 测试结果及风险信息 | interrupt 等待最终审核 |

重点追踪两个门禁：**写文件前审核**保护真实文件；**测试后审核**确认测试证据和剩余风险。测试失败会回到编码节点，新的草案仍需重新经过写入前审核。

### 阅读后的检查点

1. 哪些 State 字段在 Agent 之间传递？
2. 代码草案何时从 State 变成真实文件？
3. 测试失败与 API 异常分别由什么机制处理？
4. Checkpoint 能恢复什么，已经写入的文件副作用会不会自动撤销？

读此文件时把“状态更新”“控制流路由”“外部副作用”分开标记，工作流的安全边界和恢复行为就会清楚。

## 一、完整数据流

```text
用户需求
→ Retriever 找项目规范 / 技术资料
→ State 保存来源片段
→ 需求 Agent 产出结构化验收条件
→ 设计 Agent 组织模块方案
→ 编码 Agent 读取当前源文件并生成提议
→ Interrupt 等待人工批准
→ 文件 Tool 写入
→ Docker 固定测试命令执行
→ 退出码 / 日志写回 State
   ├─ 失败 → 编码 Agent 修复 → 再审核、再写入、再测试
   └─ 通过 → 最终审核 → END
```

这条链路中技术职责分层：RAG 提供外部知识，LangChain 模型接口调用 LLM 与结构化输出，工具访问受限文件和测试环境，LangGraph 维护共享状态并决定下一个节点。

## 二、Agent 协作的关键是契约

多个角色不是只靠提示词区分。每个 Agent 需要明确：

- 从 State 哪些字段读取输入。
- 生成什么输出字段。
- 下游节点如何消费该输出。
- 失败结果由谁处理，如何路由。

本实验用 Pydantic `RequirementsSpec` 让需求输出包含 goal、验收条件和 assumptions；测试结果则由测试工具的退出码决定，模型不能自行宣称通过。

## 三、RAG 证据要能追溯

`retrieved_docs` 保留正文、来源和距离。Prompt 上下文由这些结构化记录临时拼成。需求或设计 Agent 可以读规范，但审核时仍能看到原始片段来源。

向量检索只是召回候选资料：Top-K 命中不代表资料正确，也不保证每条都与当前改动相关。工作流把证据打印出来，供人工检查。

## 四、人工审核是执行门禁

编码 Agent 只生成 `proposed_code`，不会直接改文件。`pre_apply_review` interrupt 先持久化状态并等待人的决定；只有 approve 路由才运行 `apply_code`。

每次测试失败重新生成的提议也重新经过此审核节点。否则第一次审核通过后，Agent 可能在返工中继续写入未审查的修改。

最终审核关注真实测试输出及其余风险。测试通过只说明固定测试集通过，不证明需求没有遗漏或不存在未覆盖缺陷。

## 五、文件工具与执行工具是两种权限

| 工具 | 能力 | 限制 |
| --- | --- | --- |
| `read_project_file` | 读取当前代码和测试 | 只有两个 allowlist 路径 |
| `write_project_file` | 应用批准的代码草案 | 只写 `todo_app.py` |
| `run_project_tests` | 验证代码行为 | 固定 Docker 测试命令；不给模型任意 shell 参数 |

把工具 schema 暴露给模型，不代表实际执行前无需验证。工具实现始终检查路径，执行节点也只接受固定测试命令。

## 六、Docker 运行边界

本地容器关闭网络，只读挂载项目，使用非 root 用户并配置资源限制。测试代码仍会执行，因此容器配置、Docker daemon、镜像来源和资源限制都属于信任边界。生产级任意代码执行可能需要更强的 VM / microVM 隔离、清理策略、审计和短期凭证。

## 七、Checkpoint 不等于副作用回滚

SQLite Checkpointer 保存图 State 和暂停位置；它不会自动撤销一个已经发生的文件写入、支付或外部 API 调用。

副作用节点要考虑：

- 重试或恢复时重复执行会怎样？
- 操作是否幂等？
- 是否能通过事务、临时文件 + 原子替换或补偿处理？
- checkpoint 保存成功前进程退出时，如何识别副作用已经完成？

本例把文件内容整体写入同一个确定路径，重复写入可得到相同文件，因此对教学来说容易理解；生产系统仍需更明确的操作日志和恢复语义。

## 八、从原型到真实项目的验收

完成后应能解释并观察：

1. 哪些数据在 Agent 之间通过 State 传递？
2. RAG 片段来自哪里，如何核对？
3. 人工批准前，文件有没有发生变化？
4. 测试失败的退出码和输出怎样到达编码 Agent？
5. 返工后为什么还要再次审核？
6. 进程退出后用哪个值恢复同一条工作流？
7. 哪些副作用不会由 checkpoint 自动回滚？
