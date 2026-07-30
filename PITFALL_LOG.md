# 踩坑日志

## 2026-07-30：ODB 接触字段键与节点定位

- 背景：Abaqus ODB 的 `fieldOutputs.keys()` 返回带接触域后缀的名称，但可用基础名 `CPRESS` 索引。
- 问题：先判断 `"CPRESS" in keys()` 会误判字段不存在。
- 解决：直接尝试 `frame.fieldOutputs["CPRESS"]`；失败再返回空值。
- 补充：`OdbMeshNodeArray` 没有 `getFromLabel`，应一次遍历节点建立 `label → coordinates` 映射。

## 2026-07-30：本地服务工作区

- 背景：直接运行 Python 验证工具时没有继承 MCP 环境。
- 表现：配置路径被判定逃逸默认 `abaqus_work`。
- 解决：测试进程显式设置 `ABAQUS_MCP_WORKSPACE_DIR=D:\AbaqusCodexWorkspace`。

## 2026-07-30：MCP 2.0 不兼容旧导入路径

- 背景：CI 从无锁的 `mcp>=1.28.0` 安装到新发布的 2.0.0。
- 表现：`mcp.server.fastmcp` 不存在，Python 3.10 和 3.14 均在收集测试时失败。
- 解决：在完成 2.0 迁移前将运行时依赖限定为 `mcp>=1.28.0,<2.0`，避免未经验证的主版本升级。
