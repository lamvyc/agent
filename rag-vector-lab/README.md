# 实验 1：RAG + 向量数据库

一个可以手动观察每一步的最小 RAG 项目：三份 Markdown → chunk → OpenAI embedding → 本地 Chroma → Top-K 相似度检索 → LLM 按检索内容回答。

目标：搞清楚文档是怎么变成 AI 可以检索的知识的。

手动完成：
1. 准备 3 份 Markdown 技术文档。
2. 将文档切分成 Chunk。
3. 调用 Embedding 模型生成向量。
4. 将向量存入向量数据库。
5. 输入问题，执行相似度检索。
6. 将检索结果交给 LLM 回答。

重点理解：
- Embedding 是什么？
- Chunk 为什么要切分？
- 向量相似度是什么？
- Top-K 检索是什么？
- Metadata Filter 有什么用？
- 为什么 RAG 可能检索到错误内容？
向量数据库建议先选 Chroma，入门简单，之后再了解 Milvus 或 Qdrant。

## 1. 准备环境

需要 Python 3.10 或更高版本，以及可调用的 OpenAI 兼容 API。

```bash
cd rag-vector-lab
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

编辑 `.env`，填写 `OPENAI_API_KEY`。如果使用兼容 OpenAI API 的服务，可以填写 `OPENAI_BASE_URL`，并按服务支持情况调整 embedding 和 chat model 名称。`.env` 已加入 `.gitignore`。

## 2. 查看三份原始文档和切分

示例技术文档位于 `docs/`。入库默认按约 900 个字符切分，并在相邻片段间保留约 120 个字符的重叠；这些值用于教学演示，不代表通用最优参数。

```bash
python rag.py ingest --chunk-size 500 --overlap 80
```

这一步读取 Markdown、提取标题和主题 metadata、调用 embedding 模型，并把文本、向量、来源、主题和片段序号写入本地 `.chroma/`。Embedding API 会按批次处理。重复 ingest 会更新相同 ID 的 chunk；如果大幅更改切分参数，先执行 `python rag.py reset` 再重新入库，避免旧的多余片段留在库里。

## 3. 只看相似度检索

```bash
python rag.py query "为什么需要把文档切成 chunk？" --top-k 3 --retrieve-only
```

输出会显示命中的文本、来源、主题和 cosine distance。距离越小表示在当前 embedding 空间里越接近。读一读命中内容，判断它是否真的能回答问题。

## 4. 使用 Metadata Filter

```bash
python rag.py query "什么是 Top-K？" --filter topic=rag
python rag.py query "向量数据库如何保存文本？" --filter source=03-vector-search-and-chroma.md
```

filter 对候选集合做精确限制；被过滤掉的内容不会被召回。支持 `source`、`title`、`topic`、`chunk_index`。

## 5. 检索后生成回答

去掉 `--retrieve-only` 即会把检索片段连同问题发给聊天模型。提示词要求模型只依据片段作答，并以 `[S1]` 标出引用。引用标记方便回查，但不能保证模型一定正确引用，所以要对照上方显示的原始检索结果检查。

## 6. 清空索引

```bash
python rag.py reset
```

只删除项目自己的 `.chroma/` 数据目录；下一次查询前需要重新 ingest。

## 代码入口

- `split_text`：教学用段落优先、字符数限制和 overlap 切分。
- `embed_texts`：把文档或问题交给同一 embedding 模型。
- `ingest`：将文本、向量和 metadata upsert 到 Chroma。
- `query`：向量查询，显示 Top-K 和距离，再可选调用 LLM。

## 实验建议

1. 先用 `--retrieve-only` 观察结果，再运行完整问答。
2. 将 chunk-size 改小或调大，对比边界、命中内容和 distance。
3. 对同一问题比较不同 top-k；看更多结果是否补足答案，还是带来噪声。
4. 使用 `--filter topic=...` 比较有无 filter 时的召回变化。
5. 问一个文档没有答案的问题，观察模型能否承认资料不足。
6. 比较关键词、缩写、数字问题和语义改写问题，思考何时需要混合检索。

## 关键概念速记

- **Embedding**：文本到向量的映射，用于按语义接近程度找候选内容。
- **Chunk**：检索单元；要在片段独立可理解和足够精确之间取平衡。
- **向量相似度**：几何接近程度，不是事实正确性或答案置信度。
- **Top-K**：取排序最前面的 K 个候选片段。
- **Metadata Filter**：按来源、主题等结构化字段缩小候选范围。
- **错误检索**：切分、模型、query 表达、元数据、文档质量或 Top-K/filter 都可能造成漏召回或误召回；因此必须检查真实命中片段。
