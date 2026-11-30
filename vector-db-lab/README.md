# 实验 4：向量数据库手动操作

本实验直接使用 Chroma Python Client，不经过 LangChain VectorStore / Retriever 封装。Embedding 由 OpenAI SDK 单独生成，再把原始向量传给 Chroma。

目标：亲手操作 Collection 和记录，理解向量库如何管理向量、元数据和相似度检索。

手动完成：
1. 创建空 Collection，设置 cosine 距离度量。
2. 生成文本 embedding，直接 Insert 向量、文本和 metadata。
3. 用查询向量做 Top-K 相似度搜索。
4. 给向量搜索增加 metadata Filter。
5. 分别用 Upsert 和 Update 修改记录。
6. 按 ID 读取、删除记录，并观察记录数量变化。
7. 对比向量维度，理解模型输出和 Collection 维度必须匹配。

## 先弄清楚：Chroma 的维度何时确定？

创建 Collection 时，Chroma 没有需要填写的 `dimension` 参数。**空集合的向量维度尚未确定；第一条向量写入后，维度才固定。**之后写入向量或查询向量的维度都必须与它一致。Embedding 模型/输出维度变了，通常要新建 Collection 并重新入库。[Chroma 维度说明](https://cookbook.chromadb.dev/faq/) · [Query API 维度要求](https://docs.trychroma.com/docs/querying-collections/query-and-get)

这与部分需要在创建索引时显式配置维度的向量数据库不同。本实验使用 Chroma，重点观察“首次写入定维度”的机制。

## 1. 准备环境

需要 Python 3.10 或更高版本，以及 OpenAI 或兼容 Embedding API。

```bash
cd vector-db-lab
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

编辑 `.env` 填入 `OPENAI_API_KEY`。可配置 `OPENAI_BASE_URL` 和服务端支持的 embedding 模型名。数据写入 `vector-db-lab/.chroma/`，不会动实验 1 的 `.chroma`。

本实验创建自己的集合 `manual_vector_ops`，并显式创建时关闭 Chroma 默认 embedding function；所有向量都由代码里可见的 OpenAI SDK 调用生成后传入。

## 2. 创建 Collection

```bash
python db_lab.py create
```

预期：打印集合名、cosine 距离度量、本地目录，并显示维度尚未确定。当前只创建索引集合，没有写入任何向量。

理解重点：Collection 是记录和检索的边界；距离度量在本实验创建时设成 cosine。维度要等到实际 embedding 被写入时才能确定。

重复运行 `create` 会因为集合名已存在而报错。这是显式 `create_collection` 的行为；若要从头再来，先运行文末的 `reset`。

## 3. Insert：插入向量、文本和元数据

```bash
python db_lab.py insert
```

程序读取三条固定示例文本，用配置的 Embedding 模型生成向量，然后直接调用：

```python
collection.add(
    ids=ids,
    documents=texts,
    metadatas=metadatas,
    embeddings=vectors,
)
```

命令会打印 embedding 维度和记录数。第一次插入后，Collection 维度即被固定。`add` 用于新记录；重复运行会遇到已有 ID，适合观察“插入”和“更新”不是同一个操作。

## 4. 观察维度和记录

```bash
python db_lab.py inspect
python db_lab.py get kb-docker-volume
```

`inspect` 显示集合记录数和已固定的维度；`get` 按 ID 读取完整记录并显示 embedding 长度。`get` 是精确读取，不会计算距离或排序。

## 5. Query / Search：相似度检索和 Top-K

```bash
python db_lab.py query "容器删除后如何保留数据？" --top-k 2
```

程序先把问题单独转换成 query embedding，再将向量传给 `collection.query`。输出包含 ID、正文、metadata 和 cosine distance。

预期：Docker volume 相关记录应较靠前。距离越小代表本次向量空间中越接近；它不是答案正确概率。`--top-k` 决定最多返回几个近邻。

检索数据与精确读取的区别：

```text
get(id)           → 根据主键取记录，不排序
query(vector, K)  → 根据向量距离找 K 条近邻，再返回这些记录
```

## 6. Filter：Metadata 过滤

```bash
python db_lab.py filter "如何做语义检索？" --category rag --top-k 3
```

这一步在相似度检索同时传入 `where={"category": "rag"}`。只有 metadata `category` 等于 `rag` 的候选记录参与查询。过滤是硬条件；若条件不匹配任何数据，就不会返回结果，即使其他类别中有语义相近的记录。

对比同一个问题的 `query` 与 `filter` 结果，观察 filter 如何改变候选集合。

## 7. Upsert：有则更新，无则插入

用已有 ID 改写一条记录：

```bash
python db_lab.py upsert --id kb-docker-volume --text "Docker bind mount 将主机目录映射到容器路径；它与由 Docker 管理存储位置的 volume 不同。" --category docker
```

再运行 `get kb-docker-volume` 或 `query` 查看变化。`upsert` 根据 ID 判断：记录存在就更新，不存在就创建。传入的新文本需要重新生成 embedding，不能只替换文本却保留与旧文本对应的向量。[Chroma 添加与 Upsert 说明](https://docs.trychroma.com/docs/collections/add-data)

也可以使用新 ID 运行 upsert，观察它插入新记录：

```bash
python db_lab.py upsert --id kb-redis-cache --text "Redis 可以将常用数据缓存在内存中，降低重复读取关系数据库的延迟。" --category database
```

## 8. Update：只更新指定字段

只修改 metadata：

```bash
python db_lab.py update kb-docker-volume --category ops
```

修改正文时，程序会生成新 embedding，并同时更新正文和向量：

```bash
python db_lab.py update kb-docker-volume --text "Docker volume 将持久化数据与容器生命周期分离。" --category docker
```

`update` 只针对已有 ID 修改；本项目会先 `get` 检查记录，再调 `collection.update`。未传入的字段保持不变。正文改变时向量也要同步更新，否则 Search 仍按旧正文的向量定位。

## 9. Delete：按 ID 删除记录

```bash
python db_lab.py delete kb-mysql-index
python db_lab.py inspect
```

预期：命令确认该 ID 已查不到，集合记录数减一。`delete` 删除记录，不会改变集合维度设置；已固定的维度不会因为删空后自动改变。需要重新开始时，使用 `reset` 删除整个实验集合。

## 10. 手动验证维度不匹配

`text-embedding-3` 系列支持请求较短的输出维度。先清空并重建集合，再用 512 维向量首次插入：

```bash
python db_lab.py reset
python db_lab.py create
python db_lab.py insert --dimensions 512
python db_lab.py inspect
```

确认维度为 512 后，故意使用模型默认输出维度查询：

```bash
python db_lab.py query "容器的数据如何持久化？"
```

程序会在调用 Chroma 前发现 query embedding 维度不匹配并给出提示。传入匹配维度即可查询：

```bash
python db_lab.py query "容器的数据如何持久化？" --dimensions 512
```

`dimensions` 参数只适用于支持该参数的 Embedding API / 模型。若服务不支持，跳过这个实验，观察代码中的 `validate_dimensions` 检查即可。使用不同模型但输出维度恰好相同也不代表向量语义空间相同；查询与入库还必须使用兼容的同一 Embedding 模型。

## 命令速查

| 命令 | 对应的直接存储操作 |
| --- | --- |
| `python db_lab.py create` | `client.create_collection(...)` |
| `python db_lab.py insert` | `collection.add(...)` |
| `python db_lab.py upsert ...` | `collection.upsert(...)` |
| `python db_lab.py query "问题"` | `collection.query(query_embeddings=..., n_results=...)` |
| `python db_lab.py filter "问题" --category rag` | `collection.query(..., where=...)` |
| `python db_lab.py get ID` | `collection.get(ids=[...])` |
| `python db_lab.py update ID ...` | `collection.update(...)` |
| `python db_lab.py delete ID` | `collection.delete(ids=[...])` |
| `python db_lab.py inspect` | `collection.count()` + `get/peek` |
| `python db_lab.py reset` | `client.delete_collection(...)` |

## 关键概念速记

- **Collection**：向量记录和检索的集合边界，包含索引配置和 metadata。
- **Embedding**：文本经模型映射得到的数值向量；模型和输出维度都影响它所在的向量空间。
- **维度**：一个向量中数值的个数。Chroma 由首次写入的向量确定集合维度，之后必须匹配。
- **Insert / add**：添加新 ID 的记录；已存在 ID 不适合作为覆盖更新方式。
- **Upsert**：按 ID 更新或插入，适合需要幂等同步的场景。
- **Update**：修改已存在记录的字段；正文改变时也要更新对应向量。
- **Query / Top-K**：把 query embedding 与集合向量比较，取最相近的 K 条记录。
- **Distance**：当前度量下的向量距离，不代表事实概率或模型置信度。
- **Metadata Filter**：先按结构化属性约束候选，再在候选集合中执行相似度查询。
