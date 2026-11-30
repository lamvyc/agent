"""实验 7：受限项目文件工具与固定测试运行工具。"""
from __future__ import annotations

import argparse
import subprocess
import sys
import uuid
from pathlib import Path
from typing import Any

from langchain_core.tools import tool

ROOT = Path(__file__).resolve().parent
WORKSPACE = ROOT / "workspace"
ALLOWED_READ_PATHS = {"todo_app.py", "tests/test_todo_app.py"}
ALLOWED_WRITE_PATHS = {"todo_app.py"}
DOCKER_IMAGE = "python:3.12-slim"


def checked_path(relative_path: str, allowed: set[str]) -> Path:
    requested = Path(relative_path)
    if requested.is_absolute() or ".." in requested.parts:
        raise ValueError("绝对路径和目录回退路径不允许。")
    normalized = requested.as_posix()
    if normalized not in allowed:
        raise ValueError(f"路径不在允许列表中：{normalized}。允许：{', '.join(sorted(allowed))}")
    resolved = (WORKSPACE / normalized).resolve()
    try:
        resolved.relative_to(WORKSPACE.resolve())
    except ValueError as exc:
        raise ValueError("路径不能离开教学 workspace。") from exc
    return resolved


@tool
def list_project_files() -> list[str]:
    """列出教学项目中允许查看的源文件和测试文件。"""
    return sorted(path for path in ALLOWED_READ_PATHS if (WORKSPACE / path).is_file())


@tool
def read_project_file(path: str) -> str:
    """读取 allowlist 中的教学项目文件。"""
    return checked_path(path, ALLOWED_READ_PATHS).read_text(encoding="utf-8")


@tool
def write_project_file(path: str, content: str) -> str:
    """仅覆写允许列表中的单个教学源文件；不会创建任意路径。"""
    target = checked_path(path, ALLOWED_WRITE_PATHS)
    target.write_text(content, encoding="utf-8")
    return f"已写入 {path}（{len(content)} 个字符）。"


def docker_test_command(container_name: str) -> list[str]:
    return [
        "docker", "run", "--rm", "--name", container_name,
        "--network=none", "--read-only", "--memory=256m", "--cpus=1",
        "--pids-limit=64", "--security-opt=no-new-privileges", "--cap-drop=ALL",
        "--tmpfs", "/tmp:rw,noexec,nosuid,size=32m", "--user", "65534:65534",
        "-v", f"{WORKSPACE.resolve()}:/workspace:ro", "-w", "/workspace",
        "-e", "PYTHONDONTWRITEBYTECODE=1", DOCKER_IMAGE,
        "python", "-m", "unittest", "discover", "-s", "tests", "-v",
    ]


@tool
def run_allowed_tests() -> str:
    """在无网络、只读挂载的 Docker 容器中运行固定 unittest 命令。"""
    name = f"coding-tools-{uuid.uuid4().hex[:8]}"
    try:
        result = subprocess.run(
            docker_test_command(name),
            cwd=ROOT,
            text=True,
            capture_output=True,
            timeout=60,
            check=False,
        )
    except FileNotFoundError as exc:
        raise RuntimeError("找不到 docker 命令。请安装并启动 Docker Desktop。") from exc
    except subprocess.TimeoutExpired as exc:
        subprocess.run(["docker", "rm", "--force", name], capture_output=True, check=False)
        output = (exc.stdout or "") + (exc.stderr or "")
        return f"测试超时（60 秒），容器已清理。\n{output}"
    output = (result.stdout + result.stderr).strip()
    return f"退出码：{result.returncode}\n{output}"


def show_tools(_: argparse.Namespace) -> None:
    for item in [list_project_files, read_project_file, write_project_file, run_allowed_tests]:
        print(f"\n{item.name}: {item.description}")
        print(item.args_schema.model_json_schema())


def demo(_: argparse.Namespace) -> None:
    print("=== list_project_files ===")
    print(list_project_files.invoke({}))
    print("\n=== read_project_file(todo_app.py) ===")
    print(read_project_file.invoke({"path": "todo_app.py"}))
    print("\n=== run_allowed_tests ===")
    print(run_allowed_tests.invoke({}))


def read(args: argparse.Namespace) -> None:
    print(read_project_file.invoke({"path": args.path}))


def write(args: argparse.Namespace) -> None:
    print(write_project_file.invoke({"path": args.path, "content": args.content}))


def run_tests(_: argparse.Namespace) -> None:
    print(run_allowed_tests.invoke({}))


def make_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="练习文件读写与固定测试工具")
    commands = parser.add_subparsers(dest="command", required=True)
    for name, handler, help_text in [
        ("schemas", show_tools, "查看 LangChain Tool 的名称、描述和参数 Schema"),
        ("demo", demo, "调用 list/read/test 三个工具"),
        ("test", run_tests, "只运行预先定义的 Docker 测试命令"),
    ]:
        command = commands.add_parser(name, help=help_text)
        command.set_defaults(func=handler)
    read_parser = commands.add_parser("read", help="读取 allowlist 文件")
    read_parser.add_argument("path")
    read_parser.set_defaults(func=read)
    write_parser = commands.add_parser("write", help="覆写 allowlist 中的 todo_app.py")
    write_parser.add_argument("path")
    write_parser.add_argument("--content", required=True)
    write_parser.set_defaults(func=write)
    return parser


def main() -> None:
    args = make_parser().parse_args()
    try:
        args.func(args)
    except Exception as exc:
        print(f"工具调用失败：{exc}", file=sys.stderr)
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main()
