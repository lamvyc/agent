# 向量数据库手动操作学习笔记

## 用职责地图阅读 `db_lab.py`

这个 CLI 把向量库的生命周期操作拆成独立命令。先追一条数据从文本到记录、再从问题到搜索结果的路径：

```text
命令行 → make_parser() → 命令处理函数
                          ├─ 写：文本 → embed_texts → 校验 → add / upsert / update
                          ├─ 查：问题 → embed_texts → query / filter → print_records
                          └─ 管理：inspect / get / delete / reset
```

### 从命令路由到数据库操作

阅读顺序：`make_parser()` → `main()` → 目标处理函数 → embedding / 维度校验 / Chroma 辅助函数。

- `load_settings()`、`get_openai_client()`、`get_db_client()`、`get_collection()` 分别准备配置、API 客户端和目标集合。
- `embed_texts()` 负责文本向量化；`validate_dimensions()` 和 `check_record_lengths()` 在写库或查询前检查数据形状及列表对应关系。
- `insert_records()`、`upsert_record()`、`update_record()` 体现不同写入语义。
- `search()` 共用向量检索逻辑；`query_records()` 和 `filter_records()` 传入不同检索条件。
- `get_record()` 按 ID 读取，不做相似度排序；`delete_records()` 和 `reset_collection()` 执行删除；`inspect_collection()` 观察集合状态。

### 命令职责地图

| 命令类型 | 输入 | 关键步骤 | 结果 / 副作用 |
| --- | --- | --- | --- |
| `insert` / `upsert` | ID、文本、metadata | Embedding → 维度和长度校验 → 写入 | 新增或按稳定 ID 幂等同步记录 |
| `query` / `filter` | 问题、Top-K、可选 where | 问题 Embedding → Chroma Query | 命中记录和 distance |
| `update` | 已有 ID、正文或 metadata | 必要时重新生成向量 → 更新 | 同步正文与向量，避免记录失配 |
| `get` / `inspect` | ID 或无参数 | 读取记录或集合概况 | 不做语义排序，便于核对数据 |
| `delete` / `reset` | ID 或整个集合 | 删除记录或集合 | 破坏性数据变更 |

阅读写操作时确认正文和 embedding 是否一起更新；阅读检索时确认 `where` 限定候选范围，Top-K 仅控制返回数量。

### 阅读后的检查点

1. 本次文本由谁转成向量，Chroma 负责什么？
2. 维度检查发生在数据库调用之前有什么好处？
3. `add`、`upsert`、`update` 对相同 ID 分别意味着什么？
4. `query`、`get`、`inspect` 的读取语义如何区别？
5. 删除记录为什么不会重置 collection 的向量维度？

## 一、从一次 Search 看系统边界

这次实验把原先容易被封装隐藏的链路拆开：

```text
自然语言文本
  ↓ OpenAI Embeddings API
Python list[float]
  ↓ Chroma Collection.add / upsert
向量 + 原文 + metadata 持久化

用户问题
  ↓ 同一 Embedding 模型
query vector
  ↓ Chroma Collection.query + Top-K + where
近邻记录 + distance
```

Embedding 服务负责“文本转向量”；Chroma 负责“存储向量并按相似度检索”。本实验两者通过显式向量参数连接，避免误以为数据库自动知道应用用了哪个模型。

## 二、Collection 与向量维度

Collection 是向量记录的命名集合，可设置距离度量和 collection metadata。对 Chroma 而言，空 Collection 还没有向量维度；首批写入时按向量长度确定，之后维度固定。

例如首条 embedding 有 512 个数值，后续写入和 query embedding 也必须有 512 个数值。换成输出 1536 维的配置会报维度不匹配。

这里要区分两个概念：

- **维度相同**是形状约束，比如两个向量长度都是 512。
- **向量空间兼容**是语义约束，查询和入库通常还要由同一模型及兼容配置生成。

不同 embedding 模型可能碰巧输出相同长度，但各维的语义不是同一坐标系，长度相等不代表能有效比较。

## 三、Insert / Upsert / Update 的业务语义

| 操作 | ID 已存在 | ID 不存在 | 典型用途 |
| --- | --- | --- | --- |
| `add` | 不作为覆盖更新使用；重复 ID 会被拒绝 | 新增记录 | 首次导入新数据 |
| `upsert` | 更新该 ID 提供的记录内容 | 创建新记录 | 按稳定 ID 幂等同步 |
| `update` | 修改已存在记录 | 不会创建记录 | 已确认存在后做局部变更 |
| `delete` | 删除匹配记录 | 没有匹配则无效果 | 清理过期或错误数据 |

对一段文本同时存 `document` 和 `embedding` 不是冗余错误：前者便于返回原文与审查命中，后者参与数值检索。两者必须保持对应关系。文本更新时需要重新 embedding 并一同更新。

## 四、Query、Top-K 和 Distance

`collection.query` 只接收 query 文本（由 Chroma 的 embedding function 处理）或 query embedding。本实验手动生成 `query_embeddings`，让文本向量化由谁负责清晰可见。

`n_results` 是 Top-K：最多返回按当前距离度量最接近的 K 条记录。它不保证全部相关，也不表示答案置信度。距离值的解释依赖 collection 的度量配置；本实验使用 cosine distance，因此越低代表越接近。

Top-K 与过滤顺序可理解为：

```text
where 条件限定候选记录
→ 在候选范围内计算 query 的近邻
→ 取 Top-K
```

若 filter 太窄，结果可能为空或遗漏原本相似的记录。

## 五、Metadata 与 Document 是两类过滤依据

本实验 `where={"category": "rag"}` 按 metadata 字段进行结构化筛选。它适合类别、租户、日期、权限标记等精确属性。

Chroma 另有 `where_document` 用于对存储文本做包含或全文条件。它不是语义向量相似度，也不是 metadata filter；三种查询意图需要分清：

- embedding distance：语义近邻。
- `where`：结构化 metadata 条件。
- `where_document`：正文匹配条件。

## 六、为什么要在写库前检查维度

代码在调用 Chroma 前取出已有向量长度，并对当前生成向量做长度检查：

```text
取出 Collection 当前维度
→ 生成向量并计算长度
→ 本地检查是否相等
→ 相等才调用 add / update / query
```

这样报错能直接说明“Collection 是多少维，本次是几维”，而不是让底层异常成为唯一线索。即使去掉本地检查，Chroma 仍会在不匹配时拒绝写入或查询；应用层检查只是更早、更易解释地失败。

## 七、LangChain 封装与原生数据库 API 的边界

实验 2 用 Retriever 和 VectorStore 把库接成 LangChain Runnable，适合快速组装应用。实验 4 则直接操作 Chroma：创建集合、传入 embeddings、选择 Top-K、写 `where`、更新和删除记录。

```text
LangChain VectorStore / Retriever
    ↓ 更高层的应用接口，便于组合 Runnable
Chroma Python Client
    ↓ Collection、ID、向量、where、distance 等具体操作
Chroma 数据库
```

掌握原生接口后，才能分辨问题出在 embedding、应用适配层，还是 Chroma 自己的写入与查询语义。

## 八、常见问题定位

| 现象 | 检查点 |
| --- | --- |
| 重复 Insert 报 ID 已存在 | `add` 是插入语义；需要覆盖时选 `upsert` |
| Embedding 维度不匹配 | 查 Collection 首次写入时使用的维度，以及当前模型 / `dimensions` 参数 |
| 搜索返回不相关内容 | 先确认 query 与库向量来自同一 embedding 空间，再看文本、Top-K 和 metadata filter |
| 修改正文后搜索仍像旧内容 | 检查是否同步更新 embedding；正文和向量必须对应 |
| Filter 后返回空 | `where` 是精确 metadata 条件，检查字段、类型和值，也可去掉过滤对照 |
| 记录已删但维度没变化 | Collection 维度在写入后固定；删记录不会重置维度，需删除并重建 Collection |

## 九、操作完成后的自检

1. `inspect` 中显示的维度是否等于 `get` 输出的 embedding 长度？
2. 复用同一个 query，Top-K=1 和 Top-K=3 时返回数量和顺序如何变化？
3. 添加 category filter 后，命中内容是否仍然能回答问题？
4. Upsert 同 ID 前后，记录数量是否变化？正文和 embedding 是否一起变化？
5. Update metadata 时，为什么其他 metadata 字段要保留？
6. Delete 一条记录后，为什么 Collection 的 dimension 仍然存在？
