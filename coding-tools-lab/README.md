# 实验 7：编码工具与测试执行边界

让 AI Coding 系统真正改文件和运行测试之前，先看清工具 schema、路径权限、固定命令和结果反馈。

本实验只允许读两个教学文件、写一个教学源文件，并且测试工具只能执行固定 unittest 命令。测试在 Docker 中以无网络、只读 workspace、非 root 用户和资源上限运行。需要先安装并启动 Docker Desktop；首次可能需要拉取 `python:3.12-slim` 镜像。

手动完成：
1. 查看文件读取、文件写入和测试工具的 schema。
2. 尝试读取允许列表之外的路径，观察工具如何拒绝越权路径。
3. 手动实现 Todo 函数，并通过受限文件工具更新指定源文件。
4. 尝试写测试文件，观察写入 allowlist 如何限制可修改范围。
5. 运行固定的 Docker 测试工具，观察退出码、标准输出和错误信息。
6. 修复实现后再次运行测试，对比失败与通过的真实结果。

重点理解：
- Tool Schema：描述模型可以请求什么操作及其参数。
- Allowlist：由程序检查实际读写权限，不能依赖模型自我约束。
- 固定测试命令：测试工具不接收模型提供的任意 Shell 命令。
- 测试结果：用退出码和日志判断执行结果，不用模型自评替代。
- Docker 限制：网络、文件挂载、用户身份和资源边界共同限制测试进程。
- 工具职责：模型提出调用；应用校验权限并执行函数。

## 准备环境

```bash
cd coding-tools-lab
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## 1. 查看工具定义和权限

```bash
python tools_lab.py schemas
python tools_lab.py read todo_app.py
python tools_lab.py read tests/test_todo_app.py
```

观察每个工具的名称、描述和参数 schema。尝试读取 `../AGENTS.md`，应被路径 allowlist 拒绝。模型能提出调用请求，但实际授权由工具实现负责。

## 2. 修改教学文件

编辑 `workspace/todo_app.py`，实现：

- `add_task(title)`：返回带 `title` 和 `completed=False` 的任务字典。
- `list_tasks()`：返回已添加的任务列表。

再尝试通过工具写 `tests/test_todo_app.py`，应被拒绝，因为写权限只包含 `todo_app.py`。CLI 写入形式为：

```bash
python tools_lab.py write todo_app.py --content '此处替换成完整 Python 文件内容'
```

终端引号和多行内容容易造成转义问题，手动编辑 fixture 后再执行工具也可以。

## 3. 运行固定测试命令

```bash
python tools_lab.py test
```

测试工具不接受 shell 命令参数；它只会在容器中调用固定的 unittest discovery 命令。初始代码有 `NotImplementedError`，因此预期测试失败。编辑实现后重复运行，观察退出码、stdout 和 stderr。

## 4. 批量观察工具调用

```bash
python tools_lab.py demo
```

命令依次列文件、读源文件并运行测试。`run_allowed_tests` 返回真实测试执行结果，而不是 LLM 对代码质量的主观判断。

## 安全边界

- Tool schema 描述接口，不等于授权。
- 文件工具以 allowlist 和 workspace 根目录限制路径。
- 测试工具固定命令，不接受模型提供的任意 Shell 字符串。
- Docker 运行时关闭网络、只读挂载 workspace、使用非 root 用户并限制资源。
- 这是本地教学配置，不是多租户生产沙箱；仍需信任 Docker daemon 和镜像。
- 最终原型会在写文件前暂停并等待人工审核。
