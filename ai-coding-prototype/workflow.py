"""实验 8：RAG + 多 Agent + 受控文件工具 + Docker 测试 + HITL + SQLite checkpoint。"""
from __future__ import annotations

import argparse
import json
import os
import operator
import subprocess
import sys
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Annotated, Any, Literal

import chromadb
from dotenv import load_dotenv
from langchain_core.tools import tool
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, RetryPolicy, interrupt
from openai import OpenAI
from pydantic import BaseModel, Field
from typing_extensions import TypedDict

ROOT = Path(__file__).resolve().parent
WORKSPACE = ROOT / "workspace"
RAG_DB = ROOT.parent / "rag-vector-lab" / ".chroma"
RAG_COLLECTION = "technical_docs"
CHECKPOINT_DB = ROOT / ".checkpoints.sqlite"
ALLOWED_READ = {"todo_app.py", "tests/test_todo_app.py"}
ALLOWED_WRITE = {"todo_app.py"}
DOCKER_IMAGE = "python:3.12-slim"
_OPENCODE_SESSION_ID: str | None = None


class RequirementsSpec(BaseModel):
    goal: str = Field(description="本次开发的目标")
    acceptance_criteria: list[str] = Field(description="可验证的验收条件")
    assumptions: list[str] = Field(description="明确写出的假设")


class State(TypedDict, total=False):
    user_request: str
    retrieved_docs: list[dict[str, Any]]
    requirements: dict[str, Any]
    design: str
    current_code: str
    proposed_code: str
    review_stage: str
    pre_review_decision: str
    final_review_decision: str
    review_feedback: str
    test_result: dict[str, Any]
    test_passed: bool
    revision_count: int
    max_revisions: int
    forced_failures_remaining: int
    status: str
    events: Annotated[list[str], operator.add]


def load_settings() -> None:
    load_dotenv(ROOT / ".env")
    load_dotenv(ROOT.parent / "rag-vector-lab" / ".env")
    if not os.getenv("OPENAI_API_KEY") or os.getenv("OPENAI_API_KEY") == "填入你的_API_Key":
        raise RuntimeError("请在 ai-coding-prototype/.env 配置 OPENAI_API_KEY。")


def model() -> ChatOpenAI:
    load_settings()
    base_url = os.getenv("OPENAI_BASE_URL") or os.getenv("OPENAI_API_BASE", "")
    headers = None
    if "opencode.ai/inference/go" in base_url:
        global _OPENCODE_SESSION_ID
        _OPENCODE_SESSION_ID = os.getenv("OPENCODE_SESSION_ID") or _OPENCODE_SESSION_ID or uuid.uuid4().hex
        headers = {
            "x-opencode-session": _OPENCODE_SESSION_ID,
            "User-Agent": "ai-coding-prototype/1.0",
        }
    return ChatOpenAI(
        model=os.getenv("OPENAI_CHAT_MODEL", "gpt-4o-mini"),
        temperature=0,
        default_headers=headers,
    )


def checked_path(relative: str, allowed: set[str]) -> Path:
    requested = Path(relative)
    if requested.is_absolute() or ".." in requested.parts:
        raise ValueError("绝对路径和目录回退路径不允许。")
    normalized = requested.as_posix()
    if normalized not in allowed:
        raise ValueError(f"路径不在工具 allowlist：{normalized}")
    target = (WORKSPACE / normalized).resolve()
    target.relative_to(WORKSPACE.resolve())
    return target


@tool
def read_project_file(path: str) -> str:
    """读取 allowlist 中的教学项目源文件或测试文件。"""
    return checked_path(path, ALLOWED_READ).read_text(encoding="utf-8")


@tool
def write_project_file(path: str, content: str) -> str:
    """仅在人工批准后覆写 allowlist 中的 todo_app.py。"""
    target = checked_path(path, ALLOWED_WRITE)
    target.write_text(content, encoding="utf-8")
    return f"已写入 {path}（{len(content)} 个字符）。"


def docker_command(name: str) -> list[str]:
    return [
        "docker", "run", "--rm", "--name", name,
        "--network=none", "--read-only", "--memory=256m", "--cpus=1",
        "--pids-limit=64", "--security-opt=no-new-privileges", "--cap-drop=ALL",
        "--tmpfs", "/tmp:rw,noexec,nosuid,size=32m", "--user", "65534:65534",
        "-v", f"{WORKSPACE.resolve()}:/workspace:ro", "-w", "/workspace",
        "-e", "PYTHONDONTWRITEBYTECODE=1", DOCKER_IMAGE,
        "python", "-m", "unittest", "discover", "-s", "tests", "-v",
    ]


@tool
def run_project_tests() -> dict[str, Any]:
    """在无网络、只读挂载和资源受限的 Docker 容器中执行固定 unittest 测试集。"""
    name = f"ai-coding-{uuid.uuid4().hex[:8]}"
    try:
        result = subprocess.run(
            docker_command(name), cwd=ROOT, capture_output=True, text=True,
            timeout=60, check=False,
        )
    except FileNotFoundError as exc:
        raise RuntimeError("找不到 docker 命令，请安装并启动 Docker Desktop。") from exc
    except subprocess.TimeoutExpired as exc:
        subprocess.run(["docker", "rm", "--force", name], capture_output=True, check=False)
        return {"exit_code": 124, "stdout": str(exc.stdout or ""), "stderr": "测试超过 60 秒，容器已清理。"}
    return {"exit_code": result.returncode, "stdout": result.stdout[-12000:], "stderr": result.stderr[-12000:]}


def retrieve_docs(state: State) -> dict[str, Any]:
    load_settings()
    if not RAG_DB.exists():
        raise RuntimeError(f"找不到 {RAG_DB}；先在 rag-vector-lab 执行 ingest。")
    collection = chromadb.PersistentClient(path=str(RAG_DB)).get_collection(
        name=RAG_COLLECTION, embedding_function=None,
    )
    if collection.count() == 0:
        raise RuntimeError("RAG 集合为空；请先运行 rag-vector-lab 的 ingest。")
    options: dict[str, Any] = {"api_key": os.environ["OPENAI_API_KEY"]}
    base_url = os.getenv("OPENAI_BASE_URL", "").strip()
    if base_url:
        options["base_url"] = base_url
    embedded = OpenAI(**options).embeddings.create(
        model=os.getenv("OPENAI_EMBEDDING_MODEL", "text-embedding-3-small"),
        input=[state["user_request"]],
    ).data[0].embedding
    stored = collection.get(limit=1, include=["embeddings"])["embeddings"]
    if stored is not None and len(stored) and len(embedded) != len(stored[0]):
        raise ValueError(f"查询向量 {len(embedded)} 维，知识库向量 {len(stored[0])} 维。")
    result = collection.query(
        query_embeddings=[embedded], n_results=min(4, collection.count()),
        include=["documents", "metadatas", "distances"],
    )
    docs = [
        {"text": text, "source": (metadata or {}).get("source", "unknown"), "distance": distance}
        for text, metadata, distance in zip(
            result["documents"][0], result["metadatas"][0], result["distances"][0]
        )
    ]
    print("\n[RAG] 检索到的项目资料：")
    for doc in docs:
        print(f"- {doc['source']} distance={doc['distance']:.4f}")
    return {"retrieved_docs": docs, "events": [f"RAG 检索完成（{len(docs)} 条）"]}


def context_text(state: State) -> str:
    return "\n\n".join(f"来源：{doc['source']}\n{doc['text']}" for doc in state.get("retrieved_docs", []))


def requirements_agent(state: State) -> dict[str, Any]:
    print("\n[需求 Agent] 输出结构化验收条件……")
    structured = model().with_structured_output(RequirementsSpec)
    result: RequirementsSpec = structured.invoke([
        ("system", "你是需求分析 Agent。请将需求拆成明确、可测试的目标和验收条件，不补充用户未要求的功能。"),
        ("human", f"需求：\n{state['user_request']}\n\n检索到的项目资料：\n{context_text(state)}"),
    ])
    print(json.dumps(result.model_dump(), ensure_ascii=False, indent=2))
    return {"requirements": result.model_dump(), "events": ["结构化需求分析完成"]}


def design_agent(state: State) -> dict[str, Any]:
    print("\n[设计 Agent] 输出最小设计……")
    answer = model().invoke([
        ("system", "你是设计 Agent。给出最小实现方案、数据流和需要遵守的项目规范；不写代码。"),
        ("human", f"需求：{json.dumps(state['requirements'], ensure_ascii=False)}\n\n项目资料：\n{context_text(state)}"),
    ])
    design = str(answer.content)
    print(design)
    return {"design": design, "events": ["设计 Agent 完成"]}


def strip_code_fence(value: str) -> str:
    text = value.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        return "\n".join(lines).strip() + "\n"
    return text + "\n"


def coding_agent(state: State) -> dict[str, Any]:
    current = read_project_file.invoke({"path": "todo_app.py"})
    feedback = state.get("review_feedback", "无")
    print("\n[编码 Agent] 已通过受限工具读取 todo_app.py，生成待审核修改……")
    response = model().invoke([
        ("system", "你是编码 Agent。只输出 todo_app.py 的完整 Python 源码，不要 Markdown 围栏。"
         "必须满足固定 API：add_task(title) 返回包含 title/completed=False 的 dict；"
         "list_tasks() 返回已添加任务列表。仅修改该文件，不依赖网络或第三方包。"),
        ("human", f"用户需求：{state['user_request']}\n\n验收条件：{json.dumps(state['requirements'], ensure_ascii=False)}"
         f"\n\n设计：{state['design']}\n\n当前文件：\n{current}\n\n审核/测试反馈：\n{feedback}"),
    ])
    code = strip_code_fence(str(response.content))
    print(code)
    return {"current_code": current, "proposed_code": code, "status": "awaiting_code_review", "events": ["编码 Agent 生成待审核修改"]}


def pre_apply_review(state: State) -> dict[str, Any]:
    response = interrupt({
        "stage": "before_write",
        "request": state["user_request"],
        "requirements": state["requirements"],
        "current_code": state["current_code"],
        "proposed_code": state["proposed_code"],
        "question": "检查代码草案。approve 才会写入 workspace/todo_app.py；revise 会把反馈交给编码 Agent。",
    })
    decision = response.get("decision") if isinstance(response, dict) else None
    if decision not in {"approve", "revise"}:
        raise ValueError("resume 内容需包含 decision=approve 或 revise。")
    feedback = str(response.get("feedback", "")).strip()
    updates: dict[str, Any] = {"pre_review_decision": decision, "review_feedback": feedback}
    if decision == "revise":
        updates["revision_count"] = state.get("revision_count", 0) + 1
        updates["status"] = "review_requested_revision"
        updates["events"] = ["人工审核要求修改"]
    else:
        updates["status"] = "approved_for_write"
        updates["events"] = ["人工审核批准写入"]
    return updates


def route_pre_review(state: State) -> Literal["apply_code", "coding_agent", "failed"]:
    if state.get("pre_review_decision") == "approve":
        return "apply_code"
    if state.get("revision_count", 0) <= state.get("max_revisions", 2):
        return "coding_agent"
    return "failed"


def apply_code(state: State) -> dict[str, Any]:
    result = write_project_file.invoke({"path": "todo_app.py", "content": state["proposed_code"]})
    print(f"\n[write_project_file] {result}")
    return {"status": "code_written", "events": ["批准的代码草案已写入 workspace"]}


def testing_agent(state: State) -> dict[str, Any]:
    print("\n[测试 Agent] 调用固定 Docker 测试工具……")
    result = run_project_tests.invoke({})
    passed = result["exit_code"] == 0
    forced_remaining = state.get("forced_failures_remaining", 0)
    if passed and forced_remaining > 0:
        result = {
            **result,
            "exit_code": 99,
            "stderr": result["stderr"] + "\n教学开关：测试实际通过，但本轮路由被强制为失败。",
            "forced_demo_failure": True,
        }
        passed = False
        forced_remaining -= 1
    print(f"测试退出码：{result['exit_code']}\n{result['stdout']}\n{result['stderr']}")
    revision_count = state.get("revision_count", 0) + (0 if passed else 1)
    return {
        "test_result": result,
        "test_passed": passed,
        "forced_failures_remaining": forced_remaining,
        "revision_count": revision_count,
        "review_feedback": "测试失败，请根据以下真实测试输出修复：\n" + result["stdout"] + result["stderr"] if not passed else state.get("review_feedback", ""),
        "status": "tests_passed" if passed else "tests_failed",
        "events": [f"Docker unittest 退出码 {result['exit_code']}"],
    }


def route_after_test(state: State) -> Literal["final_review", "coding_agent", "failed"]:
    if state.get("test_passed"):
        return "final_review"
    if state.get("revision_count", 0) <= state.get("max_revisions", 2):
        return "coding_agent"
    return "failed"


def final_review(state: State) -> dict[str, Any]:
    response = interrupt({
        "stage": "after_tests",
        "request": state["user_request"],
        "test_result": state["test_result"],
        "question": "测试通过。approve 结束工作流；revise 会把最终审核意见交回编码 Agent。",
    })
    decision = response.get("decision") if isinstance(response, dict) else None
    if decision not in {"approve", "revise"}:
        raise ValueError("resume 内容需包含 decision=approve 或 revise。")
    feedback = str(response.get("feedback", "")).strip()
    updates: dict[str, Any] = {"final_review_decision": decision, "review_feedback": feedback}
    if decision == "revise":
        updates["revision_count"] = state.get("revision_count", 0) + 1
        updates["status"] = "final_review_requested_revision"
        updates["events"] = ["最终审核要求修改"]
    else:
        updates["status"] = "approved"
        updates["events"] = ["最终人工审核通过"]
    return updates


def route_after_final_review(state: State) -> Literal["done", "coding_agent", "failed"]:
    if state.get("final_review_decision") == "approve":
        return "done"
    if state.get("revision_count", 0) <= state.get("max_revisions", 2):
        return "coding_agent"
    return "failed"


def done(state: State) -> dict[str, Any]:
    print("\n[工作流结束] 代码已经通过测试和最终审核。")
    return {"status": "completed", "events": ["端到端工作流完成"]}


def failed(state: State) -> dict[str, Any]:
    print("\n[工作流结束] 已达到最大返工轮次，仍有测试或审核问题。")
    return {"status": "failed", "events": ["返工次数达到上限"]}


def build_builder():
    builder = StateGraph(State)
    retry = RetryPolicy(max_attempts=3)
    builder.add_node("retrieve_docs", retrieve_docs, retry_policy=retry)
    builder.add_node("requirements_agent", requirements_agent, retry_policy=retry)
    builder.add_node("design_agent", design_agent, retry_policy=retry)
    builder.add_node("coding_agent", coding_agent, retry_policy=retry)
    builder.add_node("pre_apply_review", pre_apply_review)
    builder.add_node("apply_code", apply_code)
    builder.add_node("testing_agent", testing_agent)
    builder.add_node("final_review", final_review)
    builder.add_node("done", done)
    builder.add_node("failed", failed)

    builder.add_edge(START, "retrieve_docs")
    builder.add_edge("retrieve_docs", "requirements_agent")
    builder.add_edge("requirements_agent", "design_agent")
    builder.add_edge("design_agent", "coding_agent")
    builder.add_edge("coding_agent", "pre_apply_review")
    builder.add_conditional_edges("pre_apply_review", route_pre_review, {
        "apply_code": "apply_code", "coding_agent": "coding_agent", "failed": "failed",
    })
    builder.add_edge("apply_code", "testing_agent")
    builder.add_conditional_edges("testing_agent", route_after_test, {
        "final_review": "final_review", "coding_agent": "coding_agent", "failed": "failed",
    })
    builder.add_conditional_edges("final_review", route_after_final_review, {
        "done": "done", "coding_agent": "coding_agent", "failed": "failed",
    })
    builder.add_edge("done", END)
    builder.add_edge("failed", END)
    return builder


@contextmanager
def open_graph():
    with SqliteSaver.from_conn_string(str(CHECKPOINT_DB)) as saver:
        yield build_builder().compile(checkpointer=saver)


def config(thread_id: str) -> dict[str, Any]:
    return {"configurable": {"thread_id": thread_id}}


def print_result(result: dict[str, Any], thread_id: str) -> None:
    if "__interrupt__" in result:
        print("\n=== 工作流暂停，等待审核 ===")
        for item in result["__interrupt__"]:
            print(json.dumps(item.value, ensure_ascii=False, indent=2))
        print(f"\n稍后使用：python workflow.py resume --thread-id {thread_id} --decision approve")
    else:
        print(f"\n工作流状态：{result.get('status', 'unknown')}")
        if result.get("test_result"):
            print(f"最近测试退出码：{result['test_result']['exit_code']}")


def run_workflow(args: argparse.Namespace) -> None:
    load_settings()
    cfg = config(args.thread_id)
    with open_graph() as graph:
        if graph.get_state(cfg).values:
            raise RuntimeError(f"thread_id {args.thread_id} 已存在，请换 ID，或使用 status/resume。")
        result = graph.invoke({
            "user_request": args.request,
            "max_revisions": args.max_revisions,
            "revision_count": 0,
            "forced_failures_remaining": args.force_failures,
            "events": [],
            "status": "started",
        }, config=cfg)
        print_result(result, args.thread_id)


def resume_workflow(args: argparse.Namespace) -> None:
    cfg = config(args.thread_id)
    with open_graph() as graph:
        snapshot = graph.get_state(cfg)
        if not snapshot.values:
            raise RuntimeError(f"thread_id {args.thread_id} 没有保存的 State。")
        if not ({"pre_apply_review", "final_review"} & set(snapshot.next)):
            raise RuntimeError(f"工作流当前未暂停在审核节点：next={snapshot.next!r}")
        result = graph.invoke(
            Command(resume={"decision": args.decision, "feedback": args.feedback}), config=cfg
        )
        print_result(result, args.thread_id)


def show_status(args: argparse.Namespace) -> None:
    with open_graph() as graph:
        snapshot = graph.get_state(config(args.thread_id))
    if not snapshot.values:
        raise RuntimeError(f"thread_id {args.thread_id} 没有保存的 State。")
    state = snapshot.values
    print(f"thread_id：{args.thread_id}\nnext：{snapshot.next or 'END'}\n状态：{state.get('status')}")
    print(f"返工次数：{state.get('revision_count', 0)} / {state.get('max_revisions', 0)}")
    for event in state.get("events", []):
        print(f"- {event}")
    if state.get("test_result"):
        print("测试结果：" + json.dumps(state["test_result"], ensure_ascii=False))


def reset_workspace(_: argparse.Namespace) -> None:
    write_project_file.invoke({
        "path": "todo_app.py",
        "content": '"""受控 Todo API 教学文件。"""\n\n\ndef add_task(title: str) -> dict:\n    raise NotImplementedError("请实现 add_task")\n\n\ndef list_tasks() -> list[dict]:\n    raise NotImplementedError("请实现 list_tasks")\n',
    })
    print("workspace/todo_app.py 已恢复到起始版本。工作流 checkpoint 未删除。")


def main() -> None:
    parser = argparse.ArgumentParser(description="RAG + LangGraph + 受限工具的 AI Coding 原型")
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="启动一条 AI Coding 工作流")
    run.add_argument("request", help="开发需求；本实验使用 Todo API 固定测试契约")
    run.add_argument("--thread-id", default=None)
    run.add_argument("--max-revisions", type=int, default=2)
    run.add_argument("--force-failures", type=int, default=0, help="实际测试通过后，强制前 N 次路由走失败分支")
    run.set_defaults(func=run_workflow)
    resume = commands.add_parser("resume", help="恢复暂停的人工审核")
    resume.add_argument("--thread-id", required=True)
    resume.add_argument("--decision", choices=["approve", "revise"], required=True)
    resume.add_argument("--feedback", default="")
    resume.set_defaults(func=resume_workflow)
    status = commands.add_parser("status", help="读取 thread 当前 State 和 checkpoint")
    status.add_argument("--thread-id", required=True)
    status.set_defaults(func=show_status)
    reset = commands.add_parser("reset-workspace", help="恢复受控教学项目的初始文件")
    reset.set_defaults(func=reset_workspace)
    graph = commands.add_parser("graph", help="显示 Mermaid 工作流图")
    graph.set_defaults(func=lambda _: print(build_builder().compile().get_graph().draw_mermaid()))
    args = parser.parse_args()
    if args.command == "run" and args.thread_id is None:
        args.thread_id = f"prototype-{uuid.uuid4().hex[:10]}"
    if args.command == "run" and (args.max_revisions < 0 or args.force_failures < 0):
        parser.error("--max-revisions 和 --force-failures 不能小于 0。")
    try:
        args.func(args)
    except Exception as exc:
        print(f"工作流运行失败：{exc}", file=sys.stderr)
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main()
