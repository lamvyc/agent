# 文档切分与 Metadata

主题：chunking

## Chunk 是什么

Chunk 是从原始文档中切出的一个检索单元。向量数据库通常为每个 chunk 保存文本、embedding 和 metadata。命中后返回的是 chunk，而不是自动理解整份原始文档。

## 本项目的切分方式

项目先按段落累积文本，在达到字符上限后拆分，并从上一个片段末尾保留少量字符作为 overlap。段落边界优先于硬切割；超长单段则按字符长度切开。每个片段记录来源文件、文档标题、主题和片段序号。

这个实现刻意保持简单，便于观察 chunk。字符数不等于 token 数；代码、表格和 Markdown 标题可能需要专门规则。实践中应查看切分结果，而不是只相信参数。

## Metadata Filter 示例

运行 `python rag.py query "Chunk 为什么要切分？" --filter topic=chunking`，只在主题为 chunking 的片段中搜索。也可用 `--filter source=01-rag-basics.md` 限定单个来源。

Filter 是硬性候选条件：被排除的文档绝不会出现在结果中。它适用于明确的类别、来源、租户或访问权限范围，不适合把模糊语义问题编码成硬过滤条件。
