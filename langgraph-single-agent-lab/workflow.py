"""实验 5：用单 Agent 建立最小 LangGraph StateGraph。"""
from __future__ import annotations

import argparse
import operator
import os
import sys
import uuid
from typing import Annotated, Any, Literal

from dotenv import load_dotenv
from langchain_openai import ChatOpenAI
from langgraph.graph import END, START, StateGraph
from typing_extensions import TypedDict

_OPENCODE_SESSION_ID: str | None = None


class State(TypedDict, total=False):
    request: str
    answer: str
    attempts: int
    max_attempts: int
    forced_failures_left: int
    quality_passed: bool
    history: Annotated[list[str], operator.add]


def model() -> ChatOpenAI:
    load_dotenv()
    if not os.getenv("OPENAI_API_KEY") or os.getenv("OPENAI_API_KEY") == "填入你的_API_Key":
        raise RuntimeError("请复制 .env.example 为 .env 并填写 OPENAI_API_KEY。")
    base_url = os.getenv("OPENAI_BASE_URL") or os.getenv("OPENAI_API_BASE", "")
    headers = None
    if "opencode.ai/inference/go" in base_url:
        global _OPENCODE_SESSION_ID
        _OPENCODE_SESSION_ID = os.getenv("OPENCODE_SESSION_ID") or _OPENCODE_SESSION_ID or uuid.uuid4().hex
        headers = {
            "x-opencode-session": _OPENCODE_SESSION_ID,
            "User-Agent": "langgraph-single-agent-lab/1.0",
        }
    return ChatOpenAI(
        model=os.getenv("OPENAI_CHAT_MODEL", "gpt-4o-mini"),
        temperature=0,
        default_headers=headers,
    )


def agent(state: State) -> dict[str, Any]:
    attempt = state.get("attempts", 0) + 1
    print(f"\n[Agent Node] 第 {attempt} 次处理")
    response = model().invoke([
        ("system", "你是一个严谨的开发助手。给出可执行、简洁的方案；信息不足时说明假设。"),
        ("human", state["request"]),
    ])
    answer = str(response.content)
    print(answer)
    return {"answer": answer, "attempts": attempt, "history": [f"agent attempt {attempt}"]}


def quality_check(state: State) -> dict[str, Any]:
    forced = state.get("forced_failures_left", 0)
    passed = bool(state.get("answer", "").strip()) and forced == 0
    if forced:
        forced -= 1
        print("\n[Quality Node] 教学开关强制本轮不通过，以便观察条件回路。")
    else:
        print(f"\n[Quality Node] 回答非空：{'通过' if passed else '不通过'}")
    return {
        "quality_passed": passed,
        "forced_failures_left": forced,
        "history": [f"quality {'passed' if passed else 'failed'}"],
    }


def route(state: State) -> Literal["agent", "end"]:
    if state.get("quality_passed") or state.get("attempts", 0) >= state.get("max_attempts", 2):
        return "end"
    return "agent"


def build_graph():
    builder = StateGraph(State)
    builder.add_node("agent", agent)
    builder.add_node("quality_check", quality_check)
    builder.add_edge(START, "agent")
    builder.add_edge("agent", "quality_check")
    builder.add_conditional_edges("quality_check", route, {"agent": "agent", "end": END})
    return builder.compile()


def main() -> None:
    parser = argparse.ArgumentParser(description="单 Agent StateGraph：节点、状态更新与条件回路")
    parser.add_argument("request", help="交给单 Agent 的任务")
    parser.add_argument("--max-attempts", type=int, default=2)
    parser.add_argument("--force-failures", type=int, default=0, help="强制前 N 次质量检查失败，观察回路")
    parser.add_argument("--show-graph", action="store_true", help="打印 Mermaid 图")
    args = parser.parse_args()
    if args.max_attempts < 1 or args.force_failures < 0:
        parser.error("--max-attempts 至少为 1，--force-failures 不能小于 0。")
    try:
        graph = build_graph()
        if args.show_graph:
            print(graph.get_graph().draw_mermaid())
        result = graph.invoke({
            "request": args.request,
            "attempts": 0,
            "max_attempts": args.max_attempts,
            "forced_failures_left": args.force_failures,
            "history": [],
        })
        print("\n=== 最终状态 ===")
        print(f"通过：{result['quality_passed']} | 调用次数：{result['attempts']}")
        print(result["answer"])
        print("节点轨迹：" + " → ".join(result["history"]))
    except Exception as exc:
        print(f"实验运行失败：{exc}", file=sys.stderr)
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main()
