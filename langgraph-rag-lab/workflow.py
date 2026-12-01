"""实验 6：把实验 1 的向量检索接入 LangGraph State。"""
from __future__ import annotations

import argparse
import os
import sys
import uuid
from pathlib import Path
from typing import Any

import chromadb
from dotenv import load_dotenv
from langchain_openai import ChatOpenAI
from langgraph.graph import END, START, StateGraph
from openai import OpenAI
from typing_extensions import TypedDict

ROOT = Path(__file__).resolve().parent
RAG_LAB_DIR = ROOT.parent / "rag-vector-lab"
DB_DIR = RAG_LAB_DIR / ".chroma"
COLLECTION_NAME = "technical_docs"
_OPENCODE_SESSION_ID: str | None = None


class State(TypedDict, total=False):
    question: str
    top_k: int
    retrieved_docs: list[dict[str, Any]]
    context: str
    answer: str
    status: str


def load_settings() -> None:
    load_dotenv(ROOT / ".env")
    load_dotenv(RAG_LAB_DIR / ".env")
    if not os.getenv("OPENAI_API_KEY") or os.getenv("OPENAI_API_KEY") == "填入你的_API_Key":
        raise RuntimeError("请在 langgraph-rag-lab/.env 或 rag-vector-lab/.env 配置 OPENAI_API_KEY。")


def embed_query(text: str) -> list[float]:
    load_settings()
    options: dict[str, Any] = {"api_key": os.environ["OPENAI_API_KEY"]}
    base_url = os.getenv("OPENAI_BASE_URL", "").strip()
    if base_url:
        options["base_url"] = base_url
    response = OpenAI(**options).embeddings.create(
        model=os.getenv("OPENAI_EMBEDDING_MODEL", "text-embedding-3-small"),
        input=[text],
    )
    return response.data[0].embedding


def retrieve_node(state: State) -> dict[str, Any]:
    print("\n[retrieve_node] 从实验 1 的 Chroma 集合中检索……")
    if not DB_DIR.exists():
        raise RuntimeError(f"向量库不存在：{DB_DIR}。请先完成 rag-vector-lab 的 ingest。")
    client = chromadb.PersistentClient(path=str(DB_DIR))
    try:
        collection = client.get_collection(name=COLLECTION_NAME, embedding_function=None)
    except Exception as exc:
        raise RuntimeError("找不到 technical_docs 集合。请先运行：cd rag-vector-lab && python rag.py ingest") from exc
    if collection.count() == 0:
        raise RuntimeError("technical_docs 集合为空，请先运行 rag-vector-lab 的 ingest。")

    query_vector = embed_query(state["question"])
    stored = collection.get(limit=1, include=["embeddings"])
    stored_vectors = stored.get("embeddings")
    if stored_vectors is not None and len(stored_vectors):
        expected = len(stored_vectors[0])
        if len(query_vector) != expected:
            raise ValueError(f"查询向量是 {len(query_vector)} 维，集合向量是 {expected} 维；请使用相同 Embedding 配置。")

    result = collection.query(
        query_embeddings=[query_vector],
        n_results=min(state.get("top_k", 3), collection.count()),
        include=["documents", "metadatas", "distances"],
    )
    docs = [
        {"text": text, "metadata": metadata or {}, "distance": distance}
        for text, metadata, distance in zip(
            result["documents"][0], result["metadatas"][0], result["distances"][0]
        )
    ]
    for i, doc in enumerate(docs, start=1):
        print(f"\n[S{i}] {doc['metadata'].get('source')} | distance={doc['distance']:.4f}")
        print(doc["text"])
    return {"retrieved_docs": docs, "status": "retrieved"}


def route_after_retrieval(state: State) -> str:
    return "answer" if state.get("retrieved_docs") else "no_evidence"


def answer_node(state: State) -> dict[str, Any]:
    print("\n[answer_node] 将检索证据放入 Prompt 并调用 ChatModel……")
    context = "\n\n".join(
        f"[S{i}] 来源：{doc['metadata'].get('source', 'unknown')}\n{doc['text']}"
        for i, doc in enumerate(state["retrieved_docs"], start=1)
    )
    load_settings()
    base_url = os.getenv("OPENAI_BASE_URL") or os.getenv("OPENAI_API_BASE", "")
    headers = None
    if "opencode.ai/inference/go" in base_url:
        global _OPENCODE_SESSION_ID
        _OPENCODE_SESSION_ID = os.getenv("OPENCODE_SESSION_ID") or _OPENCODE_SESSION_ID or uuid.uuid4().hex
        headers = {
            "x-opencode-session": _OPENCODE_SESSION_ID,
            "User-Agent": "langgraph-rag-lab/1.0",
        }
    model = ChatOpenAI(
        model=os.getenv("OPENAI_CHAT_MODEL", "gpt-4o-mini"),
        temperature=0,
        default_headers=headers,
    )
    response = model.invoke([
        ("system", "只根据给定资料回答。资料不足时明确说明，不要补造。关键结论标注 [S1] 等来源编号。\n\n资料：\n{context}".format(context=context)),
        ("human", state["question"]),
    ])
    answer = str(response.content)
    print(answer)
    return {"context": context, "answer": answer, "status": "answered"}


def no_evidence_node(_: State) -> dict[str, Any]:
    return {"answer": "没有检索到可用资料，暂时不能基于知识库回答。", "status": "no_evidence"}


def build_graph():
    builder = StateGraph(State)
    builder.add_node("retrieve", retrieve_node)
    builder.add_node("answer", answer_node)
    builder.add_node("no_evidence", no_evidence_node)
    builder.add_edge(START, "retrieve")
    builder.add_conditional_edges("retrieve", route_after_retrieval, {
        "answer": "answer",
        "no_evidence": "no_evidence",
    })
    builder.add_edge("answer", END)
    builder.add_edge("no_evidence", END)
    return builder.compile()


def main() -> None:
    parser = argparse.ArgumentParser(description="向量检索 Node + LangGraph + 回答 Node")
    parser.add_argument("question")
    parser.add_argument("--top-k", type=int, default=3)
    args = parser.parse_args()
    if args.top_k < 1:
        parser.error("--top-k 必须大于 0。")
    try:
        result = build_graph().invoke({"question": args.question, "top_k": args.top_k})
        print(f"\n工作流状态：{result['status']}")
        print("来源：" + ", ".join(str(doc["metadata"].get("source", "unknown")) for doc in result.get("retrieved_docs", [])))
    except Exception as exc:
        print(f"工作流运行失败：{exc}", file=sys.stderr)
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main()
