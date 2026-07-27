# Abaqus Codex MCP 本地安装

## 1. 前置条件

- Windows 10/11
- Python 3.10+
- OpenAI Codex CLI、ChatGPT 桌面端或 Codex IDE 扩展
- 已安装并获得许可的 Abaqus

本项目不包含 Abaqus 软件或许可证。

## 2. 自动安装

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\install-codex.ps1 `
  -AbaqusCommand "D:\SIMULIA\Commands\abaqus.bat" `
  -Workspace "D:\AbaqusCodexWorkspace"
```

脚本会：

1. 创建项目内 `.venv`。
2. 安装 `abaqus-codex-mcp` 及开发测试依赖。
3. 创建 Abaqus 受控工作区。
4. 通过 `codex mcp add` 注册本地 STDIO server。
5. 运行测试和配置探测。

如果 Windows App 安装的 `codex.exe` 无法从普通终端执行，脚本仍会完成
Python 和 Abaqus 部署，并提示在 ChatGPT 桌面端的“设置 → MCP servers”中
手动添加。

## 3. 手动添加到 ChatGPT 桌面端

1. 打开“设置 → MCP servers”。
2. 选择“Add server”。
3. 类型选择 `STDIO`。
4. Command 填写项目 `.venv\Scripts\python.exe` 的绝对路径。
5. Arguments 填写 `-m abaqus_mcp_server.cli serve`。
6. 添加 `ABAQUS_COMMAND` 与 `ABAQUS_MCP_WORKSPACE_DIR` 环境变量。
7. 保存并重启桌面端。

也可以将 [`.codex/config.toml.example`](../.codex/config.toml.example) 的内容
替换为本机绝对路径后，合并到 `C:\Users\<用户名>\.codex\config.toml`。

## 4. 首次安全验证

重启后先让 Codex 执行：

> 检查 Abaqus 环境并验证工作区，但不要提交作业。

应先调用 `check_environment`，再调用 `validate_workspace`。只有看到真实
Abaqus release 信息后，才说明 Abaqus 命令链可用。

也可以在终端执行协议级验收：

```powershell
$env:ABAQUS_COMMAND = "D:\SIMULIA\Commands\abaqus.bat"
$env:ABAQUS_MCP_WORKSPACE_DIR = "D:\AbaqusCodexWorkspace"
.\.venv\Scripts\python.exe .\scripts\verify-local.py
```

## 5. 推荐审批策略

示例配置使用：

```toml
default_tools_approval_mode = "writes"
```

Codex 会自动运行标记为只读的环境、状态和日志工具；写文件、运行脚本、
提交求解或清理文件时会请求批准。`run_script`、`submit_job`、`clean_job`
还要求工具参数中显式提供 `confirmed=true`。

## 6. 卸载

```powershell
codex mcp remove abaqus
```

随后可删除项目 `.venv`。Abaqus 工作区不会被卸载脚本自动删除，避免误删
`.inp`、`.odb` 和 `.cae` 等工程文件。
