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
提交求解或清理文件时会请求批准。`submit_job`、`run_job`、`clean_job`
还要求工具参数中显式提供 `confirmed=true`。

`submit_job` 使用 `background`，尽快返回 `job_id`；`run_job` 使用
`interactive` 并等待求解结束。后续查询、读日志和清理优先传 `job_id`，同名
作业不会被静默选错。

后台提交会先原子保存 `pending` 记录，再启动 Abaqus。返回结果包含
`startup_probe_seconds` 和 `startup_observation`；即使 launcher 启动失败，
同一 `job_id` 仍可用于状态和 launcher 日志诊断。

`run_script` 使用两阶段批准：第一次调用只返回当前脚本的 SHA-256 和 AST
风险项；第二次必须同时传 `confirmed=true` 与完全一致的
`approved_sha256`。高风险脚本默认禁用。该机制只限制路径、绑定内容并阻止
明显高风险代码，不是操作系统级沙箱；真正隔离应使用低权限 Windows 账户、
虚拟机或专用计算节点。

AST 检查会还原 `import os as x`、`from os import system as run` 等别名，并将
`pathlib.Path.unlink()` / `Path.rmdir()` 视为高风险调用。

ODB 提取使用固定 `odb_worker.py` 和 JSON payload，用户的 step、variable、
component、instance、region 不会拼接进 Python 源码。临时文件位于唯一的
`.mcp_tmp` 会话中，CSV 默认不覆盖，成功后才原子发布。

默认 pytest 测试不依赖 Abaqus；只有检测到真实 Abaqus 并实际执行后，才能
报告 live verification 成功。

## 6. 双砂带模型与力标定

0.4.0 新增两个两阶段确认工具：

- `build_dual_belt_polishing_model`
- `calibrate_contact_force`

配置 JSON、输出项目和标定项目都必须位于
`ABAQUS_MCP_WORKSPACE_DIR`。第一次调用只返回规范化配置 SHA-256；第二次
调用必须同时传 `confirmed=true` 和完全一致的
`approved_config_sha256`。标定会产生多个真实 Abaqus 作业，只有独立 final
job 的三路力、能量、穿透和 G0-G7 全部通过才返回 converged。

## 7. 卸载

```powershell
codex mcp remove abaqus
```

随后可删除项目 `.venv`。Abaqus 工作区不会被卸载脚本自动删除，避免误删
`.inp`、`.odb` 和 `.cae` 等工程文件。
