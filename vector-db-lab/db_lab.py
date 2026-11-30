"""实验 4：绕过 LangChain，直接操作 Chroma Collection。

数据流：文本 --OpenAI Embeddings--> 向量 --Chroma Python Client--> 持久化 Collection

本实验显式生成并传入 embeddings，Collection 不绑定 embedding function，
用于观察向量维度、写入、相似度查询和 metadata filter 的底层接口。
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from typing import Any

import chromadb
from dotenv import load_dotenv
from openai import OpenAI

ROOT = Path(__file__).resolve().parent
DB_DIR = ROOT / ".chroma"
COLLECTION_NAME = "manual_vector_ops"
SAMPLE_RECORDS = [
    {
        "id": "kb-docker-volume",
        "text": "Docker volume 将数据保存在容器生命周期之外。删除容器后，volume 中的数据仍可保留，并可由新容器重新挂载。",
        "metadata": {"category": "docker", "source": "docker-basics.md", "revision": 1},
    },
    {
        "id": "kb-vector-search",
        "text": "向量检索先将查询转换为 embedding，再按向量距离找出最相近的 Top-K 记录。距离表示向量空间的接近程度，不是答案正确概率。",
        "metadata": {"category": "rag", "source": "vector-search.md", "revision": 1},
    },
    {
        "id": "kb-mysql-index",
        "text": "MySQL 索引帮助数据库减少需要扫描的数据行，但索引会占用存储空间，并增加写入和维护成本。",
        "metadata": {"category": "database", "source": "mysql-index.md", "revision": 1},
    },
]


def load_settings() -> None:
    load_dotenv(ROOT / ".env")
    if not os.getenv("OPENAI_API_KEY") or os.getenv("OPENAI_API_KEY") == "填入你的_API_Key":
        raise RuntimeError("请复制 .env.example 为 .env，并填写 OPENAI_API_KEY。")


def get_openai_client() -> OpenAI:
    load_settings()
    options: dict[str, Any] = {"api_key": os.environ["OPENAI_API_KEY"]}
    base_url = os.getenv("OPENAI_BASE_URL", "").strip()
    if base_url:
        options["base_url"] = base_url
    return OpenAI(**options)


def get_db_client():
    return chromadb.PersistentClient(path=str(DB_DIR))


def get_collection():
    try:
        return get_db_client().get_collection(
            name=COLLECTION_NAME,
            embedding_function=None,
        )
    except Exception as exc:
        # Chroma raises NotFoundError for a missing collection; turn it into a next-step hint.
        if "not found" in str(exc).lower() or "does not exist" in str(exc).lower():
            raise RuntimeError("集合不存在。请先运行：python db_lab.py create") from exc
        raise


def embed_texts(texts: list[str], dimensions: int | None = None) -> list[list[float]]:
    if not texts:
        return []
    request: dict[str, Any] = {
        "model": os.getenv("OPENAI_EMBEDDING_MODEL", "text-embedding-3-small"),
        "input": texts,
    }
    if dimensions is not None:
        request["dimensions"] = dimensions
    response = get_openai_client().embeddings.create(**request)
    vectors = [item.embedding for item in response.data]
    if len(vectors) != len(texts):
        raise RuntimeError(f"Embedding 返回数量异常：文本 {len(texts)} 条，向量 {len(vectors)} 条。")
    return vectors


def collection_dimension(collection) -> int | None:
    """空集合尚无维度；第一批向量写入后，Chroma 锁定此维度。"""
    if collection.count() == 0:
        return None
    result = collection.get(limit=1, include=["embeddings"])
    embeddings = result.get("embeddings")
    if embeddings is None or len(embeddings) == 0:
        return None
    return len(embeddings[0])


def validate_dimensions(vectors: list[list[float]], expected: int | None = None) -> int:
    if not vectors:
        raise ValueError("没有可写入或查询的向量。")
    dimensions = {len(vector) for vector in vectors}
    if len(dimensions) != 1:
        raise ValueError(f"同一批向量维度不一致：{sorted(dimensions)}")
    actual = next(iter(dimensions))
    if expected is not None and actual != expected:
        raise ValueError(
            f"Embedding 维度不匹配：Collection 已固定为 {expected} 维，"
            f"本次模型返回 {actual} 维。请使用相同 embedding 模型/维度，或新建集合重新入库。"
        )
    return actual


def check_record_lengths(ids: list[str], texts: list[str], metadata: list[dict[str, Any]], vectors: list[list[float]]) -> None:
    sizes = {"ids": len(ids), "texts": len(texts), "metadatas": len(metadata), "embeddings": len(vectors)}
    if len(set(sizes.values())) != 1:
        raise ValueError(f"每条记录必须有一一对应的 id、文本、metadata 和向量：{sizes}")


def print_records(result: dict[str, Any], label: str = "结果") -> None:
    ids = result.get("ids", [])
    documents = result.get("documents") or [None] * len(ids)
    metadatas = result.get("metadatas") or [None] * len(ids)
    embeddings = result.get("embeddings")
    print(f"=== {label}（{len(ids)} 条）===")
    for i, record_id in enumerate(ids):
        dimension = len(embeddings[i]) if embeddings is not None else "未取回"
        print(f"\nID: {record_id} | 维度: {dimension} | metadata: {metadatas[i]}")
        if documents[i] is not None:
            print(f"文本: {documents[i]}")


def create_collection(_: argparse.Namespace) -> None:
    client = get_db_client()
    collection = client.create_collection(
        name=COLLECTION_NAME,
        embedding_function=None,
        metadata={"description": "原生向量数据库手动操作实验"},
        configuration={"hnsw": {"space": "cosine"}},
    )
    print(f"已创建 Collection：{collection.name}")
    print("distance metric：cosine")
    print("当前向量维度：尚未确定（Chroma 在第一条 embedding 写入时锁定维度）")
    print(f"本地数据库目录：{DB_DIR}")


def insert_records(args: argparse.Namespace) -> None:
    collection = get_collection()
    records = SAMPLE_RECORDS
    ids = [record["id"] for record in records]
    texts = [record["text"] for record in records]
    metadatas = [record["metadata"] for record in records]
    vectors = embed_texts(texts, args.dimensions)
    dimension = validate_dimensions(vectors, collection_dimension(collection))
    check_record_lengths(ids, texts, metadatas, vectors)
    collection.add(ids=ids, documents=texts, metadatas=metadatas, embeddings=vectors)
    print(f"Insert 完成：新增 {len(ids)} 条记录，embedding dimension={dimension}")
    print(f"Collection 当前记录数：{collection.count()}")
    print("注意：重复 add 相同 ID 会报错，不会静默覆盖。")


def upsert_record(args: argparse.Namespace) -> None:
    collection = get_collection()
    vector = embed_texts([args.text], args.dimensions)
    dimension = validate_dimensions(vector, collection_dimension(collection))
    metadata = {"category": args.category, "source": "manual-upsert", "revision": args.revision}
    check_record_lengths([args.id], [args.text], [metadata], vector)
    collection.upsert(
        ids=[args.id],
        documents=[args.text],
        metadatas=[metadata],
        embeddings=vector,
    )
    print(f"Upsert 完成：id={args.id}，embedding dimension={dimension}")
    print("如果 ID 已存在则替换其提供的字段；如果不存在则插入新记录。")
    print_records(collection.get(ids=[args.id], include=["documents", "metadatas"]), "Upsert 后记录")


def search(args: argparse.Namespace, where: dict[str, Any] | None = None) -> None:
    collection = get_collection()
    count = collection.count()
    if count == 0:
        print("Collection 为空，请先运行 python db_lab.py insert。")
        return
    query_vector = embed_texts([args.query], args.dimensions)
    dimension = validate_dimensions(query_vector, collection_dimension(collection))
    options: dict[str, Any] = {
        "query_embeddings": query_vector,
        "n_results": min(args.top_k, count),
        "include": ["documents", "metadatas", "distances"],
    }
    if where:
        options["where"] = where
    result = collection.query(**options)
    print(f"query embedding dimension={dimension} | top-k={options['n_results']} | where={where}")
    ids = result["ids"][0]
    docs = result["documents"][0]
    metas = result["metadatas"][0]
    distances = result["distances"][0]
    print(f"=== 相似度检索结果（cosine distance 越低越接近）===")
    if not ids:
        print("没有命中记录。")
    for i, (record_id, text, metadata, distance) in enumerate(zip(ids, docs, metas, distances), start=1):
        print(f"\nTop-{i} | id={record_id} | distance={distance:.6f} | metadata={metadata}")
        print(text)


def query_records(args: argparse.Namespace) -> None:
    search(args)


def filter_records(args: argparse.Namespace) -> None:
    search(args, where={"category": args.category})


def update_record(args: argparse.Namespace) -> None:
    if args.text is None and args.category is None:
        raise ValueError("至少提供 --text 或 --category。")
    collection = get_collection()
    old = collection.get(ids=[args.id], include=["documents", "metadatas"])
    if not old["ids"]:
        raise RuntimeError(f"找不到 id={args.id}。可先运行 get 或 upsert。")

    update: dict[str, Any] = {"ids": [args.id]}
    if args.text is not None:
        vectors = embed_texts([args.text], args.dimensions)
        dimension = validate_dimensions(vectors, collection_dimension(collection))
        update["documents"] = [args.text]
        update["embeddings"] = vectors
        print(f"更新正文时重新生成 embedding，dimension={dimension}")
    if args.category is not None:
        metadata = dict(old["metadatas"][0] or {})
        metadata["category"] = args.category
        metadata["revision"] = int(metadata.get("revision", 0)) + 1
        update["metadatas"] = [metadata]
    collection.update(**update)
    print("Update 完成。未传入的字段保持原值。")
    print_records(collection.get(ids=[args.id], include=["documents", "metadatas"]), "Update 后记录")


def get_record(args: argparse.Namespace) -> None:
    result = get_collection().get(ids=[args.id], include=["documents", "metadatas", "embeddings"])
    print_records(result, "按 ID 精确读取")
    if not result["ids"]:
        print(f"未找到 id={args.id}")


def delete_records(args: argparse.Namespace) -> None:
    collection = get_collection()
    before = collection.count()
    collection.delete(ids=args.ids)
    after = collection.count()
    print(f"Delete 完成：请求删除 {args.ids}，记录数 {before} → {after}")
    print_records(collection.get(ids=args.ids, include=["documents", "metadatas"]), "删除后查询（应为空）")


def inspect_collection(_: argparse.Namespace) -> None:
    collection = get_collection()
    dimension = collection_dimension(collection)
    print(f"Collection：{collection.name}")
    print(f"记录数：{collection.count()}")
    print(f"距离度量：cosine")
    print(f"向量维度：{dimension if dimension is not None else '尚未确定；第一次写入后才固定'}")
    print(f"本地目录：{DB_DIR}")
    if collection.count():
        print_records(collection.peek(limit=3), "前 3 条记录")


def reset_collection(_: argparse.Namespace) -> None:
    client = get_db_client()
    try:
        client.delete_collection(name=COLLECTION_NAME)
    except Exception as exc:
        if "not found" in str(exc).lower() or "does not exist" in str(exc).lower():
            print("Collection 已不存在，无需删除。")
            return
        raise
    print(f"已删除本实验 Collection：{COLLECTION_NAME}")
    print("此操作删除集合中的全部记录。再次操作前请确认目标集合名称。")


def add_query_argument(command: argparse.ArgumentParser) -> None:
    command.add_argument("query", help="用于生成查询向量的文本")
    command.add_argument("--top-k", type=int, default=3, help="返回最相近的 K 条记录")
    command.add_argument(
        "--dimensions",
        type=int,
        help="请求 embedding API 返回指定维度（仅支持该参数的模型，如 text-embedding-3 系列）",
    )


def make_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="直接使用 Chroma Python Client 的向量库操作实验")
    commands = parser.add_subparsers(dest="command", required=True)

    create = commands.add_parser("create", help="创建空集合（向量维度在首次写入时确定）")
    create.set_defaults(func=create_collection)

    insert = commands.add_parser("insert", help="生成示例 Embedding 并直接 add 插入三条记录")
    insert.add_argument("--dimensions", type=int, help="Embedding 输出维度；省略时使用模型默认维度")
    insert.set_defaults(func=insert_records)

    upsert = commands.add_parser("upsert", help="按 ID 插入或覆盖一条记录")
    upsert.add_argument("--id", required=True)
    upsert.add_argument("--text", required=True)
    upsert.add_argument("--category", required=True)
    upsert.add_argument("--revision", type=int, default=2)
    upsert.add_argument("--dimensions", type=int, help="Embedding 输出维度；省略时使用模型默认维度")
    upsert.set_defaults(func=upsert_record)

    query = commands.add_parser("query", help="执行 Top-K 向量相似度检索")
    add_query_argument(query)
    query.set_defaults(func=query_records)

    filter_command = commands.add_parser("filter", help="在向量检索时添加 metadata category 条件")
    add_query_argument(filter_command)
    filter_command.add_argument("--category", required=True, help="只在该 category 的记录中检索")
    filter_command.set_defaults(func=filter_records)

    update = commands.add_parser("update", help="更新已有 ID 的正文或 metadata")
    update.add_argument("id")
    update.add_argument("--text", help="新正文；更新正文时会重新计算 embedding")
    update.add_argument("--category", help="新的 category metadata")
    update.add_argument("--dimensions", type=int, help="更新正文时指定 embedding 输出维度")
    update.set_defaults(func=update_record)

    get = commands.add_parser("get", help="按 ID 直接读取，不进行相似度排序")
    get.add_argument("id")
    get.set_defaults(func=get_record)

    delete = commands.add_parser("delete", help="按 ID 删除记录")
    delete.add_argument("ids", nargs="+", help="一个或多个记录 ID")
    delete.set_defaults(func=delete_records)

    inspect = commands.add_parser("inspect", help="查看集合计数、向量维度和少量记录")
    inspect.set_defaults(func=inspect_collection)

    reset = commands.add_parser("reset", help="删除本实验自己的整个 Collection")
    reset.set_defaults(func=reset_collection)
    return parser


def main() -> None:
    parser = make_parser()
    args = parser.parse_args()
    if args.command in {"query", "filter"} and args.top_k <= 0:
        parser.error("--top-k 必须大于 0。")
    try:
        args.func(args)
    except Exception as exc:
        print(f"操作失败：{exc}", file=sys.stderr)
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main()
