"""RAG 实验的命令行入口。

调用链总览：
  python rag.py ingest
    -> main -> ingest -> parse_document -> split_text -> embed_texts
       -> get_collection -> Chroma upsert
  python rag.py query <问题>
    -> main -> query -> embed_texts(问题) -> Chroma query
       -> 展示 Top-K -> (可选) Chat Completions 生成带引用的回答
  python rag.py reset
    -> main -> reset -> 删除本项目的本地 Chroma 持久化目录

核心场景：把静态 Markdown 资料变成可检索的向量记录，并在用户提问时先找证据，
再让 LLM 基于证据回答。Embedding 负责“找相近内容”，LLM 负责“组织回答”。
"""

from __future__ import annotations

import argparse
import os
import re
import sys
import uuid
from pathlib import Path
from typing import Any

import chromadb
from dotenv import load_dotenv
from openai import OpenAI


ROOT = Path(__file__).resolve().parent
DOCS_DIR = ROOT / "docs"
DB_DIR = ROOT / ".chroma"
COLLECTION_NAME = "technical_docs"
DEFAULT_CHUNK_SIZE = 900
DEFAULT_OVERLAP = 120


def get_client() -> OpenAI:
    """在需要访问模型 API 时创建客户端；集中处理密钥和兼容 API 地址配置。"""
    load_dotenv(ROOT / ".env")
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key or api_key == "填入你的_API_Key":
        raise RuntimeError("请先复制 .env.example 为 .env 并填写 OPENAI_API_KEY。")
    kwargs: dict[str, Any] = {"api_key": api_key}
    base_url = os.getenv("OPENAI_BASE_URL")
    if base_url:
        kwargs["base_url"] = base_url
    return OpenAI(**kwargs)


def get_collection():
    """打开本地持久化 collection；不存在时创建，供 ingest/query 共用。"""
    client = chromadb.PersistentClient(path=str(DB_DIR))
    return client.get_or_create_collection(
        name=COLLECTION_NAME,
        metadata={"hnsw:space": "cosine"},
    )


def parse_document(path: Path) -> tuple[str, str, str]:
    """读取一篇 Markdown 并提取 title/topic，供结果展示和 metadata filter 使用。"""
    text = path.read_text(encoding="utf-8")
    title_match = re.search(r"^#\s+(.+)$", text, re.MULTILINE)
    title = title_match.group(1).strip() if title_match else path.stem
    topic_match = re.search(r"^主题：(.+)$", text, re.MULTILINE)
    topic = topic_match.group(1).strip() if topic_match else "general"
    return title, topic, text


def split_text(text: str, max_chars: int, overlap: int) -> list[str]:
    """把长文变成检索单元：段落优先，超长段落硬切，并保留边界 overlap。

    场景：整篇文档太长，不适合直接作为单条向量检索，也会让召回结果不够聚焦。
    这里用字符数做便于观察的教学近似；它不是 tokenizer 的 token 数。
    """
    if max_chars <= 0:
        raise ValueError("--chunk-size 必须大于 0")
    if overlap < 0 or overlap >= max_chars:
        raise ValueError("--overlap 必须大于等于 0 且小于 --chunk-size")

    paragraphs = [p.strip() for p in text.split("\n\n") if p.strip()]
    chunks: list[str] = []
    current = ""

    def emit(value: str) -> str:
        # 完成当前 chunk 后把末尾带到下个 chunk，降低定义/条件恰好跨边界时的信息损失。
        value = value.strip()
        if value:
            chunks.append(value)
        if overlap and value:
            return value[-overlap:]
        return ""

    for paragraph in paragraphs:
        while len(paragraph) > max_chars:
            if current:
                current = emit(current)
            piece = paragraph[:max_chars]
            chunks.append(piece.strip())
            paragraph = paragraph[max_chars - overlap :]

        candidate = f"{current}\n\n{paragraph}" if current else paragraph
        if len(candidate) <= max_chars:
            current = candidate
        else:
            current = emit(current)
            candidate = f"{current}\n\n{paragraph}" if current else paragraph
            if len(candidate) <= max_chars:
                current = candidate
            else:
                current = paragraph

    if current:
        chunks.append(current.strip())
    return [chunk for chunk in chunks if chunk]


def embed_texts(client: OpenAI, texts: list[str]) -> list[list[float]]:
    """把文本转成向量；文档和问题都走这里，保证使用同一 embedding 模型空间。"""
    model = os.getenv("OPENAI_EMBEDDING_MODEL", "text-embedding-3-small")
    vectors: list[list[float]] = []
    batch_size = 64
    for start in range(0, len(texts), batch_size):
        # 分批发送，避免一次请求携带太多 chunk；响应顺序与输入顺序对应。
        response = client.embeddings.create(
            model=model,
            input=texts[start : start + batch_size],
        )
        vectors.extend(item.embedding for item in response.data)
    return vectors


def ingest(args: argparse.Namespace) -> None:
    """离线/资料更新流程：Markdown -> chunks + metadata -> vectors -> Chroma。

    用户新增或修改知识文档后运行 ingest。每个 chunk 独立成为检索记录，
    metadata 保留来源和主题，便于之后过滤与追溯。
    """
    files = sorted(DOCS_DIR.glob("*.md"))
    if not files:
        raise RuntimeError(f"在 {DOCS_DIR} 中没有找到 Markdown 文档。")

    records: list[tuple[str, str, dict[str, Any]]] = []
    for path in files:
        # 先保留“文本如何切出来”的完整流程，再统一批量生成向量并写库。
        title, topic, text = parse_document(path)
        chunks = split_text(text, args.chunk_size, args.overlap)
        for index, chunk in enumerate(chunks):
            record_id = f"{path.name}:{index}"
            metadata = {
                "source": path.name,
                "title": title,
                "topic": topic,
                "chunk_index": index,
            }
            records.append((record_id, chunk, metadata))

    client = get_client()
    vectors = embed_texts(client, [record[1] for record in records])
    collection = get_collection()
    # upsert 使相同 source:chunk_index 可重复更新；若切分后 chunk 数减少，旧尾部 ID 仍需 reset 清理。
    collection.upsert(
        ids=[record[0] for record in records],
        documents=[record[1] for record in records],
        metadatas=[record[2] for record in records],
        embeddings=vectors,
    )
    print(f"已处理 {len(files)} 份文档，写入 {len(records)} 个 chunk。")
    print(f"Chroma 持久化目录：{DB_DIR}")
    print("记录 ID 由来源文件和片段序号组成；重新运行会更新同 ID 的片段。")


def parse_filter(raw: str | None) -> dict[str, Any] | None:
    """把 CLI 的 key=value 转为 Chroma where 条件，避免支持字段之外的误用。

    可以把它看成一个小型的“输入解析器”：CLI 字符串 -> Chroma 接受的字典。
    """
    # 类型标注近似 TypeScript：raw: string | null，返回 Record<string, any> | null。
    # Python 的这些标注主要给人和类型检查工具看，不会自动把输入转换成对应类型。
    if not raw:
        # 和 JS 的 if (!raw) 类似：没有传参数或传入空字符串时，不添加过滤条件。
        return None

    if "=" not in raw:
        # 和 JS 的 !raw.includes("=") 类似，检查输入里有没有分隔符。
        raise ValueError("Filter 格式应为 key=value，例如 topic=rag")

    # split("=", 1) 只在第一个等号处分割，类似 JS 用 indexOf("=") 再 slice。
    # Python 的多变量赋值会把右侧两个结果分别放进 key 和 value。
    key, value = raw.split("=", 1)

    # strip() 类似 JS 的 trim()，去掉字段名和值两端的空格。
    key, value = key.strip(), value.strip()

    # 这是允许字段的白名单，类似 JS 的 allowedFields.has(key)。
    if key not in {"source", "title", "topic", "chunk_index"}:
        raise ValueError("可过滤字段：source、title、topic、chunk_index")

    if key == "chunk_index":
        # chunk_index 在 Chroma metadata 中是整数。
        # int(value) 类似 JS 的 Number(value)，但 Python int 会对非法数字直接抛异常。
        # {key: ...} 使用变量 key 作为字典键，类似 JS 的 { [key]: ... }。
        return {key: int(value)}

    # 其他字段保留为字符串，例如 topic=rag -> {"topic": "rag"}。
    return {key: value}


def query(args: argparse.Namespace) -> None:
    """在线问答流程：问题向量化 -> 近邻搜索 -> 展示证据 -> 可选生成答案。

    --retrieve-only 用于单独观察召回质量；不带该参数时，Top-K 片段才进入 LLM 上下文。
    这样可以区分“检索没找到”与“LLM 没用好证据”这两类问题。
    """
    collection = get_collection()
    if collection.count() == 0:
        raise RuntimeError("向量库为空。请先运行：python rag.py ingest")

    client = get_client()
    # Query 必须在同一 embedding 空间里，不能拿聊天模型输出或另一种 embedding 直接比距离。
    query_vector = embed_texts(client, [args.question])[0]
    where = parse_filter(args.filter)
    # where 是硬过滤：不符合 metadata 的记录不会参与相似度排序；n_results 就是 Top-K。
    result = collection.query(
        query_embeddings=[query_vector],
        n_results=min(args.top_k, collection.count()),
        where=where,
        include=["documents", "metadatas", "distances"],
    )
    documents = result["documents"][0]
    metadatas = result["metadatas"][0]
    distances = result["distances"][0]
    if not documents:
        # 空结果常见于 filter 太窄；此时没有证据可交给 LLM，直接提示而不生成猜测。
        print("没有找到符合 metadata filter 的片段。")
        return

    print("\n=== Top-K 检索结果（cosine distance 越小越近）===")
    for index, (document, metadata, distance) in enumerate(
        zip(documents, metadatas, distances), start=1
    ):
        # distance 只表示向量空间的接近程度，不代表事实正确率；需要人工检查具体命中文本。
        print(
            f"\n[S{index}] distance={distance:.4f} | "
            f"{metadata['source']} | topic={metadata['topic']} | "
            f"chunk={metadata['chunk_index']}"
        )
        print(document)

    if args.retrieve_only:
        return

    model = os.getenv("OPENAI_CHAT_MODEL", "deepseek-v4.1-flash")
    # 给每段证据分配与终端展示一致的编号，让模型可以引用并方便用户回查来源。
    context = "\n\n".join(
        f"[S{i}] 来源：{metadata['source']}，主题：{metadata['topic']}\n{document}"
        for i, (document, metadata) in enumerate(zip(documents, metadatas), start=1)
    )
    completion = client.chat.completions.create(
        model=model,
        temperature=0,
        # OpenCode Go 通过这个请求头把聊天请求归到一个会话；一次 CLI 问答生成一个会话 ID。
        extra_headers={"x-opencode-session": f"ses_{uuid.uuid4().hex}"},
        messages=[
            {
                "role": "system",
                "content": (
                    "你是一个严谨的技术资料助手。只根据给定资料回答；资料不足时明确说不足，"
                    "不要用常识补造资料中的事实。每个关键结论都用 [S1] 这样的标记引用来源。"
                ),
            },
            {
                "role": "user",
                "content": f"资料片段：\n{context}\n\n问题：{args.question}",
            },
        ],
    )
    print("\n=== LLM 回答 ===")
    print(completion.choices[0].message.content or "（模型没有返回文本）")


def reset(_: argparse.Namespace) -> None:
    """清理场景：切分参数或 embedding 模型发生变化，需从头建立一致的索引时使用。"""
    if DB_DIR.exists():
        import shutil

        shutil.rmtree(DB_DIR)
    print(f"已删除本地向量库：{DB_DIR}")


def make_parser() -> argparse.ArgumentParser:
    """声明三个入口命令，并把解析好的参数路由到对应流程函数。"""
    parser = argparse.ArgumentParser(description="本地 Chroma + OpenAI 的 RAG 入门实验")
    commands = parser.add_subparsers(dest="command", required=True)

    ingest_parser = commands.add_parser("ingest", help="切分 Markdown、生成 embedding 并写入 Chroma")
    ingest_parser.add_argument("--chunk-size", type=int, default=DEFAULT_CHUNK_SIZE)
    ingest_parser.add_argument("--overlap", type=int, default=DEFAULT_OVERLAP)
    ingest_parser.set_defaults(func=ingest)

    query_parser = commands.add_parser("query", help="相似度检索并让 LLM 基于结果回答")
    query_parser.add_argument("question", help="自然语言问题")
    query_parser.add_argument("--top-k", type=int, default=3)
    # 注册了 --filter
    query_parser.add_argument("--filter", help="metadata 精确过滤，如 topic=rag")
    query_parser.add_argument("--retrieve-only", action="store_true", help="只显示检索结果，不调用聊天模型")
    query_parser.set_defaults(func=query)

    reset_parser = commands.add_parser("reset", help="删除本地 Chroma 数据目录")
    reset_parser.set_defaults(func=reset)
    return parser


def main() -> None:
    """程序总入口：校验通用参数，再按子命令分发；统一把异常转成 CLI 错误信息。"""
    parser = make_parser()
    args = parser.parse_args()
    try:
        if getattr(args, "top_k", 1) < 1:
            raise ValueError("--top-k 必须大于 0")
        args.func(args)
    except Exception as exc:
        print(f"错误：{exc}", file=sys.stderr)
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main()
