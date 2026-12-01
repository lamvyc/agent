"""实验 3：StateGraph 驱动的多 Agent 工作流。

图的主干：
  START -> requirements_agent -> design_agent -> coding_agent -> testing_agent
                                                              ├─ fail -> coding_agent (bounded loop)
                                                              ├─ pass -> human_review -> END / coding_agent
                                                              └─ retry limit -> END

每个 Agent 节点读共享 State、完成单一职责并返回字段更新；Edge 负责安排下一步。
Checkpointer 将每个 thread 的状态保存在本地 SQLite，Interrupt 在人工审核处暂停。
"""
from __future__ import annotations

import argparse
import json
import operator
import os
import sys
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Annotated, Any, Literal

from dotenv import load_dotenv
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, RetryPolicy, interrupt
from pydantic import BaseModel, Field
from typing_extensions import TypedDict

ROOT = Path(__file__).resolve().parent
CHECKPOINT_DB = ROOT / ".checkpoints.sqlite"
_OPENCODE_SESSION_ID: str | None = None


class WorkflowState(TypedDict, total=False):
    """跨节点共享的数据。节点只返回自己要更新的字段。"""
    user_request: str
    requirements: str
    design: str
    implementation: str
    test_report: dict[str, Any]
    test_passed: bool
    revision_count: int
    max_revisions: int
    forced_failures_remaining: int
    review_decision: str
    review_feedback: str
    workflow_status: str
    events: Annotated[list[str], operator.add]


class TestReport(BaseModel):
    """测试 Agent 的结构化检查结果。"""
    passed: bool = Field(description="实现是否满足需求和设计")
    summary: str = Field(description="检查结论")
    findings: list[str] = Field(description="发现的问题；通过时可以为空")


def load_settings() -> None:
    load_dotenv(ROOT / ".env")
    if not os.getenv("OPENAI_API_KEY") or os.getenv("OPENAI_API_KEY") == "填入你的_API_Key":
        raise RuntimeError("请复制 .env.example 为 .env，并填写 OPENAI_API_KEY。")


def get_model() -> ChatOpenAI:
    load_settings()
    base_url = os.getenv("OPENAI_BASE_URL") or os.getenv("OPENAI_API_BASE", "")
    headers = None
    if "opencode.ai/inference/go" in base_url:
        global _OPENCODE_SESSION_ID
        _OPENCODE_SESSION_ID = os.getenv("OPENCODE_SESSION_ID") or _OPENCODE_SESSION_ID or uuid.uuid4().hex
        headers = {
            "x-opencode-session": _OPENCODE_SESSION_ID,
            "User-Agent": "langgraph-lab/1.0",
        }
    return ChatOpenAI(
        model=os.getenv("OPENAI_CHAT_MODEL", "gpt-4o-mini"),
        temperature=0,
        default_headers=headers,
    )


def ask_agent(role: str, instruction: str) -> str:
    response = get_model().invoke([
        ("system", role),
        ("human", instruction),
    ])
    if isinstance(response.content, str):
        return response.content.strip()
    return json.dumps(response.content, ensure_ascii=False)


def requirements_agent(state: WorkflowState) -> dict[str, Any]:
    print("\n[需求分析 Agent] 正在整理需求与验收条件……")
    requirements = ask_agent(
        "你是需求分析 Agent。把用户的自然语言需求整理为明确、可检查的功能需求和验收条件。"
        "区分已知信息与假设；不要开始设计或写代码。使用简洁中文。",
        f"用户需求：\n{state['user_request']}",
    )
    print(requirements)
    return {
        "requirements": requirements,
        "events": ["需求分析 Agent 完成"],
    }


def design_agent(state: WorkflowState) -> dict[str, Any]:
    print("\n[设计 Agent] 正在给出最小实现方案……")
    design = ask_agent(
        "你是软件设计 Agent。根据需求分析给出最小可行设计、模块职责和关键数据流。"
        "指出需要验证的边界；不写具体代码。使用简洁中文。",
        f"用户原始需求：\n{state['user_request']}\n\n需求与验收条件：\n{state['requirements']}",
    )
    print(design)
    return {
        "design": design,
        "events": ["设计 Agent 完成"],
    }


def coding_agent(state: WorkflowState) -> dict[str, Any]:
    print("\n[编码 Agent] 正在根据需求、设计和反馈生成实现草案……")
    previous_feedback = state.get("test_report", {}).get("summary", "首次实现")
    review_feedback = state.get("review_feedback", "无")
    implementation = ask_agent(
        "你是编码 Agent。根据验收条件和设计输出一个可读的 Python 实现草案。"
        "只输出代码，不要围栏或解释；不要声称已经执行过代码或测试。",
        f"用户需求：\n{state['user_request']}\n\n"
        f"验收条件：\n{state['requirements']}\n\n设计：\n{state['design']}\n\n"
        f"上一轮测试反馈：\n{previous_feedback}\n\n"
        f"人工审核反馈：\n{review_feedback}\n\n"
        "请据此生成或修订实现。",
    )
    print(implementation)
    return {
        "implementation": implementation,
        "workflow_status": "implementing",
        "events": [f"编码 Agent 完成（当前返工轮次 {state.get('revision_count', 0)}）"],
    }


def testing_agent(state: WorkflowState) -> dict[str, Any]:
    print("\n[测试 Agent] 正在对照验收条件静态审查实现草案……")
    tester = get_model().with_structured_output(TestReport)
    report: TestReport = tester.invoke([
        (
            "system",
            "你是测试 Agent。根据需求验收条件和设计，审查给定实现草案是否完整、逻辑一致。"
            "这是静态审查，不要声称实际运行了代码。只在关键验收条件都有明确实现时判定 passed=true；"
            "否则 passed=false，并给出具体、可执行的 findings。",
        ),
        (
            "human",
            f"验收条件：\n{state['requirements']}\n\n"
            f"设计：\n{state['design']}\n\n实现草案：\n{state['implementation']}",
        ),
    ])

    forced_remaining = state.get("forced_failures_remaining", 0)
    if forced_remaining > 0:
        # 教学开关：确定性地走一次失败边，便于观察循环；模型原判定仍保留在报告里。
        report = report.model_copy(update={
            "passed": False,
            "summary": f"演示开关强制本轮失败；测试 Agent 原判定：{report.summary}",
            "findings": report.findings + ["演示失败：请观察测试失败后回到编码 Agent 的控制流。"],
        })
        forced_remaining -= 1

    revision_count = state.get("revision_count", 0)
    if not report.passed:
        revision_count += 1
    print(f"判定：{'通过' if report.passed else '不通过'}")
    print(report.summary)
    if report.findings:
        print("发现：" + "；".join(report.findings))
    return {
        "test_report": report.model_dump(),
        "test_passed": report.passed,
        "revision_count": revision_count,
        "forced_failures_remaining": forced_remaining,
        "workflow_status": "awaiting_review" if report.passed else "testing_failed",
        "events": [f"测试 Agent 判定：{'通过' if report.passed else '不通过'}"],
    }


def route_after_test(state: WorkflowState) -> Literal["coding_agent", "human_review", "finish_failed"]:
    if state["test_passed"]:
        return "human_review"
    if state.get("revision_count", 0) > state.get("max_revisions", 2):
        return "finish_failed"
    return "coding_agent"


def human_review(state: WorkflowState) -> dict[str, Any]:
    # interrupt 在人工审核节点暂停；恢复时本节点会从头重跑，因此暂停前只构造只读 payload。
    decision = interrupt({
        "kind": "implementation_review",
        "user_request": state["user_request"],
        "requirements": state["requirements"],
        "design": state["design"],
        "implementation": state["implementation"],
        "test_report": state["test_report"],
        "question": "测试 Agent 已通过。请人工审核后选择 approve 或 revise。",
    })
    if not isinstance(decision, dict) or decision.get("decision") not in {"approve", "revise"}:
        raise ValueError("审核恢复值必须是 {'decision': 'approve'|'revise', 'feedback': '...'}。")

    choice = decision["decision"]
    feedback = str(decision.get("feedback", "")).strip()
    if choice == "revise":
        return {
            "review_decision": choice,
            "review_feedback": feedback or "请复核实现并根据人工意见修订。",
            "revision_count": state.get("revision_count", 0) + 1,
            "workflow_status": "review_requested_revision",
            "events": ["人工审核要求修改"],
        }
    return {
        "review_decision": choice,
        "review_feedback": feedback,
        "workflow_status": "approved",
        "events": ["人工审核通过"],
    }


def route_after_review(state: WorkflowState) -> Literal["coding_agent", "finish_failed", "finish_approved"]:
    if state.get("review_decision") == "approve":
        return "finish_approved"
    if state.get("revision_count", 0) > state.get("max_revisions", 2):
        return "finish_failed"
    return "coding_agent"


def finish_failed(state: WorkflowState) -> dict[str, Any]:
    reason = "达到最大返工次数，测试仍未通过。"
    if state.get("test_passed") and state.get("review_decision") == "revise":
        reason = "达到最大返工次数，未能完成审核意见要求的修订。"
    print(f"\n[工作流结束] {reason}")
    return {"workflow_status": "failed", "events": [reason]}


def finish_approved(_: WorkflowState) -> dict[str, Any]:
    print("\n[工作流结束] 测试通过且人工审核通过。")
    return {"workflow_status": "approved", "events": ["工作流成功结束"]}


def build_graph():
    builder = StateGraph(WorkflowState)
    retry = RetryPolicy(max_attempts=3)
    builder.add_node("requirements_agent", requirements_agent, retry_policy=retry)
    builder.add_node("design_agent", design_agent, retry_policy=retry)
    builder.add_node("coding_agent", coding_agent, retry_policy=retry)
    builder.add_node("testing_agent", testing_agent, retry_policy=retry)
    builder.add_node("human_review", human_review)
    builder.add_node("finish_failed", finish_failed)
    builder.add_node("finish_approved", finish_approved)

    builder.add_edge(START, "requirements_agent")
    builder.add_edge("requirements_agent", "design_agent")
    builder.add_edge("design_agent", "coding_agent")
    builder.add_edge("coding_agent", "testing_agent")
    builder.add_conditional_edges("testing_agent", route_after_test, {
        "coding_agent": "coding_agent",
        "human_review": "human_review",
        "finish_failed": "finish_failed",
    })
    builder.add_conditional_edges("human_review", route_after_review, {
        "coding_agent": "coding_agent",
        "finish_failed": "finish_failed",
        "finish_approved": "finish_approved",
    })
    builder.add_edge("finish_failed", END)
    builder.add_edge("finish_approved", END)
    return builder


@contextmanager
def open_graph():
    """SQLite saver 必须在图被调用期间保持打开。"""
    with SqliteSaver.from_conn_string(str(CHECKPOINT_DB)) as checkpointer:
        yield build_graph().compile(checkpointer=checkpointer)


def thread_config(thread_id: str) -> dict[str, Any]:
    return {"configurable": {"thread_id": thread_id}}


def print_run_summary(result: dict[str, Any]) -> None:
    if "__interrupt__" in result:
        payloads = result["__interrupt__"]
        print("\n=== 工作流已暂停，等待人工审核 ===")
        for item in payloads:
            print(json.dumps(item.value, ensure_ascii=False, indent=2))
        return
    print("\n=== 工作流状态 ===")
    print(f"状态：{result.get('workflow_status', 'unknown')}")
    print(f"返工轮次：{result.get('revision_count', 0)}")
    if result.get("test_report"):
        print("测试报告：" + json.dumps(result["test_report"], ensure_ascii=False))


def run_workflow(args: argparse.Namespace) -> None:
    load_settings()
    config = thread_config(args.thread_id)
    initial_state: WorkflowState = {
        "user_request": args.request,
        "revision_count": 0,
        "max_revisions": args.max_revisions,
        "forced_failures_remaining": args.force_failures,
        "events": [],
        "workflow_status": "started",
    }
    with open_graph() as graph:
        existing = graph.get_state(config)
        if existing.values:
            raise RuntimeError(
                f"thread_id {args.thread_id} 已有 checkpoint。请换一个 ID 启动新工作流，"
                "或用 resume/status 继续查看原工作流。"
            )
        result = graph.invoke(initial_state, config=config)
        print_run_summary(result)
    print(f"\nthread_id：{args.thread_id}（恢复或查看状态时需要使用这个值）")
    print(f"checkpoint 数据库：{CHECKPOINT_DB}")


def resume_workflow(args: argparse.Namespace) -> None:
    config = thread_config(args.thread_id)
    with open_graph() as graph:
        snapshot = graph.get_state(config)
        if not snapshot.values:
            raise RuntimeError(f"thread_id {args.thread_id} 没有已保存的工作流状态。")
        if "human_review" not in snapshot.next:
            raise RuntimeError(f"当前工作流不在人工审核节点，next={snapshot.next!r}。")
        result = graph.invoke(
            Command(resume={"decision": args.decision, "feedback": args.feedback}),
            config=config,
        )
        print_run_summary(result)


def show_status(args: argparse.Namespace) -> None:
    with open_graph() as graph:
        snapshot = graph.get_state(thread_config(args.thread_id))
    if not snapshot.values:
        raise RuntimeError(f"thread_id {args.thread_id} 没有已保存的工作流状态。")
    state = snapshot.values
    print(f"thread_id：{args.thread_id}")
    print(f"下一节点：{snapshot.next or 'END（本次执行已结束）'}")
    print(f"工作流状态：{state.get('workflow_status', 'unknown')}")
    print(f"返工轮次：{state.get('revision_count', 0)} / {state.get('max_revisions', 0)}")
    print("\n已完成节点：")
    for event in state.get("events", []):
        print(f"- {event}")
    if state.get("test_report"):
        print("\n最近测试报告：")
        print(json.dumps(state["test_report"], ensure_ascii=False, indent=2))


def print_graph(_: argparse.Namespace) -> None:
    with open_graph() as graph:
        print(graph.get_graph().draw_mermaid())


def make_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="LangGraph 多 Agent 工作流实验")
    commands = parser.add_subparsers(dest="command", required=True)

    run = commands.add_parser("run", help="启动需求分析 → 设计 → 编码 → 测试工作流")
    run.add_argument("request", help="用户需求")
    run.add_argument("--thread-id", default=None, help="工作流线程 ID；省略时自动生成")
    run.add_argument("--max-revisions", type=int, default=2, help="最多允许的返工轮次")
    run.add_argument("--force-failures", type=int, default=0, help="确定性演示开关：强制前 N 次测试走失败分支")
    run.set_defaults(func=run_workflow)

    resume = commands.add_parser("resume", help="恢复暂停在人工审核处的工作流")
    resume.add_argument("--thread-id", required=True)
    resume.add_argument("--decision", choices=["approve", "revise"], required=True)
    resume.add_argument("--feedback", default="", help="审核意见；decision=revise 时供编码 Agent 使用")
    resume.set_defaults(func=resume_workflow)

    status = commands.add_parser("status", help="读取 checkpoint 中保存的当前状态")
    status.add_argument("--thread-id", required=True)
    status.set_defaults(func=show_status)

    graph = commands.add_parser("graph", help="打印 Mermaid 工作流图")
    graph.set_defaults(func=print_graph)
    return parser


def main() -> None:
    parser = make_parser()
    args = parser.parse_args()
    if args.command == "run" and args.thread_id is None:
        args.thread_id = f"lab-{uuid.uuid4().hex[:10]}"
    if args.command == "run" and (args.max_revisions < 0 or args.force_failures < 0):
        parser.error("--max-revisions 和 --force-failures 不能小于 0。")
    try:
        args.func(args)
    except Exception as exc:
        print(f"工作流运行失败：{exc}", file=sys.stderr)
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main()
