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
