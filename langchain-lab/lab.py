"""实验 2：用 LangChain 逐步组合模型、Prompt、工具和 RAG。

命令链路：
  llm        -> ChatOpenAI.invoke -> AIMessage
  prompt     -> ChatPromptTemplate -> ChatModel -> StrOutputParser (LCEL)
  structured -> ChatPromptTemplate -> ChatModel -> PydanticOutputParser
  tool       -> bind_tools -> AIMessage.tool_calls -> 本地执行 -> ToolMessage -> 模型
  retrieve   -> Chroma vector store -> Retriever -> Document 列表
  rag        -> Retriever -> context -> Prompt -> ChatModel -> OutputParser (LCEL)

本项目复用 ../rag-vector-lab/.chroma 中的向量数据，不重复切分或生成 Embedding。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import uuid
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from langchain_chroma import Chroma
from langchain_core.output_parsers import PydanticOutputParser, StrOutputParser
from langchain_core.prompts import ChatPromptTemplate, PromptTemplate
from langchain_core.tools import tool
from langchain_openai import ChatOpenAI, OpenAIEmbeddings
from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parent
RAG_LAB_DIR = ROOT.parent / "rag-vector-lab"
CHROMA_DIR = RAG_LAB_DIR / ".chroma"
COLLECTION_NAME = "technical_docs"
_OPENCODE_SESSION_ID: str | None = None


def load_settings() -> None:
    """优先读本实验 .env；缺少配置时也兼容复用 RAG 实验里的 .env。"""
    load_dotenv(ROOT / ".env")
    load_dotenv(RAG_LAB_DIR / ".env")
    if not os.getenv("OPENAI_API_KEY") or os.getenv("OPENAI_API_KEY") == "填入你的_API_Key":
        raise RuntimeError("请在 langchain-lab/.env 或 rag-vector-lab/.env 配置 OPENAI_API_KEY。")


def get_model() -> ChatOpenAI:
    load_settings()
    base_url = os.getenv("OPENAI_BASE_URL") or os.getenv("OPENAI_API_BASE", "")
    # OpenCode Go requires a stable session header for coding-agent chat requests.
    # This CLI invocation is one conversation; a caller that resumes a conversation
    # across processes can set OPENCODE_SESSION_ID to reuse its session ID.
    default_headers = None
    if "opencode.ai/inference/go" in base_url:
        global _OPENCODE_SESSION_ID
        _OPENCODE_SESSION_ID = os.getenv("OPENCODE_SESSION_ID") or _OPENCODE_SESSION_ID or uuid.uuid4().hex
        default_headers = {
            "x-opencode-session": _OPENCODE_SESSION_ID,
            "User-Agent": "langchain-lab/1.0",
        }
    return ChatOpenAI(
        model=os.getenv("OPENAI_CHAT_MODEL", "gpt-4o-mini"),
        temperature=0,
        default_headers=default_headers,
    )


def get_retriever():
    load_settings()
    if not CHROMA_DIR.exists():
        raise RuntimeError(
            f"找不到向量库：{CHROMA_DIR}\n"
            "请先按 rag-vector-lab/README.md 完成文档入库：python rag.py ingest"
        )
    embeddings = OpenAIEmbeddings(
        model=os.getenv("OPENAI_EMBEDDING_MODEL", "text-embedding-3-small"),
    )
    vector_store = Chroma(
        collection_name=COLLECTION_NAME,
        persist_directory=str(CHROMA_DIR),
        embedding_function=embeddings,
    )
    return vector_store.as_retriever(search_kwargs={"k": 3})


def print_documents(documents: list[Any]) -> None:
    if not documents:
        print("没有检索到片段。")
        return
    for index, doc in enumerate(documents, start=1):
        meta = doc.metadata
        print(
            f"\n[S{index}] {meta.get('source', 'unknown')} | "
            f"topic={meta.get('topic', 'unknown')} | chunk={meta.get('chunk_index', '?')}"
        )
        print(doc.page_content)


def run_llm(_: argparse.Namespace) -> None:
    response = get_model().invoke("用一句话解释向量检索在 RAG 中的作用。")
    print("=== 原始 AIMessage ===")
    print(response)
    print("\n=== 文本内容 ===")
    print(response.content)


def run_prompt(_: argparse.Namespace) -> None:
    prompt = ChatPromptTemplate.from_messages([
        ("system", "你是一个简洁的技术解释助手。"),
        ("human", "用 {style} 风格解释 {topic}，不超过三句话。"),
    ])
    chain = prompt | get_model() | StrOutputParser()
    print("=== LCEL 链：Prompt | ChatModel | StrOutputParser ===")
    print(chain.invoke({"style": "面向有前端经验的工程师", "topic": "Retriever"}))


class ConceptCard(BaseModel):
    """用于展示解析器把自然语言输出变成带校验的数据对象。"""
    name: str = Field(description="技术概念名称")
    essence: str = Field(description="一句话本质")
    use_case: str = Field(description="一个常见使用场景")


def run_structured(_: argparse.Namespace) -> None:
    parser = PydanticOutputParser(pydantic_object=ConceptCard)
    prompt = PromptTemplate(
        template="为技术概念生成学习卡片：{topic}\n{format_instructions}",
        input_variables=["topic"],
        partial_variables={"format_instructions": parser.get_format_instructions()},
    )
    chain = prompt | get_model() | parser
    result = chain.invoke({"topic": "LangChain Retriever"})
    print("=== Pydantic 解析后的对象 ===")
    print(result)
    print("\n=== 可供程序使用的字典 ===")
    print(json.dumps(result.model_dump(), ensure_ascii=False, indent=2))


@tool
def lookup_service_price(sku: str) -> str:
    """按 SKU 查询实验用的本地服务价格；仅支持 SKU-100 和 SKU-200。"""
    prices = {"SKU-100": "¥29/月", "SKU-200": "¥59/月"}
    return prices.get(sku.upper(), f"没有找到 SKU {sku}。支持 SKU-100、SKU-200。")


def run_tool(_: argparse.Namespace) -> None:
    model = get_model()
    tools = [lookup_service_price]
    model_with_tools = model.bind_tools(tools)
    messages: list[Any] = [
        ("system", "你可以查询本地服务价格。需要准确价格时调用 lookup_service_price。"),
        ("human", "请查 SKU-100 的价格，并告诉我结果。"),
    ]
    response = model_with_tools.invoke(messages)
    print("=== 模型返回的 AIMessage / tool_calls ===")
    print(response)
    if not response.tool_calls:
        print("模型没有发起工具调用；可检查当前模型服务是否支持 Tool Calling。")
        return

    messages.append(response)
    for call in response.tool_calls:
        selected = next((item for item in tools if item.name == call["name"]), None)
        if selected is None:
            raise RuntimeError(f"模型请求了未注册的工具：{call['name']}")
        result = selected.invoke(call["args"])
        print(f"\n=== 程序执行工具 {call['name']}({call['args']}) ===")
        print(result)
        # ToolMessage 通过 tool_call_id 把执行结果对应回模型发起的那次调用。
        from langchain_core.messages import ToolMessage
        messages.append(ToolMessage(content=str(result), tool_call_id=call["id"]))

    final = model_with_tools.invoke(messages)
    print("\n=== 把 ToolMessage 交回模型后的回答 ===")
    print(final.content)


def run_retrieve(args: argparse.Namespace) -> None:
    retriever = get_retriever()
    documents = retriever.invoke(args.question)
    print("=== Retriever 返回的 Document 列表 ===")
    print_documents(documents)


def format_docs(documents: list[Any]) -> str:
    return "\n\n".join(
        f"[S{i}] 来源：{doc.metadata.get('source', 'unknown')}\n{doc.page_content}"
        for i, doc in enumerate(documents, start=1)
    )


def run_rag(args: argparse.Namespace) -> None:
    from langchain_core.runnables import RunnablePassthrough

    retriever = get_retriever()
    prompt = ChatPromptTemplate.from_messages([
        ("system", "只依据下面的资料回答。资料不足时明确说明，不要补造。关键结论标注来源 [S1]。\n\n资料：\n{context}"),
        ("human", "问题：{question}"),
    ])
    # 每个 assign 都保留已有字段并添加新字段；同一次 invoke 只检索一次，
    # 同时把中间 Document、context 和最终 answer 暴露出来供观察。
    chain = (
        RunnablePassthrough.assign(documents=lambda state: retriever.invoke(state["question"]))
        .assign(context=lambda state: format_docs(state["documents"]))
        .assign(answer=prompt | get_model() | StrOutputParser())
    )
    result = chain.invoke({"question": args.question})

    print("=== 本次 RAG 使用的检索证据 ===")
    print_documents(result["documents"])
    print("\n=== RAG Chain 最终回答 ===")
    print(result["answer"])


def make_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="LangChain 组合实验：从单次模型调用到 RAG Chain")
    commands = parser.add_subparsers(dest="command", required=True)
    for name, help_text, handler in [
        ("llm", "直接调用一次 ChatModel", run_llm),
        ("prompt", "用 Prompt Template 和 LCEL 组成文本 Chain", run_prompt),
        ("structured", "用 OutputParser 将模型输出解析为 Pydantic 对象", run_structured),
        ("tool", "查看并执行一次模型发起的 Tool Calling", run_tool),
        ("retrieve", "只运行向量 Retriever 并检查命中文档", run_retrieve),
        ("rag", "将 Retriever、Prompt、ChatModel、Parser 组成 RAG Chain", run_rag),
    ]:
        sub = commands.add_parser(name, help=help_text)
        sub.set_defaults(func=handler)
        if name in {"retrieve", "rag"}:
            sub.add_argument("question", help="要检索的问题")
    return parser


def main() -> None:
    parser = make_parser()
    args = parser.parse_args()
    try:
        args.func(args)
    except Exception as exc:
        print(f"实验运行失败：{exc}", file=sys.stderr)
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main()
