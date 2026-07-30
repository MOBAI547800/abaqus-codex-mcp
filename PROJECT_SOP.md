# 项目 SOP

## 质量管线变更

1. 校验配置字段、单位、周期角度闭合和工作区路径。
2. 运行 `tests/polishing_quality`，再运行全量测试与 80% coverage gate。
3. 用 D26/L160/80 mm 示例检查所有结果文件、manifest 和状态传播。
4. 接触模型变更后运行三个固定刚性 Abaqus 作业，并读取真实 `.sta`/ODB。
5. 执行 `python -m build`、wheel smoke test 和 MCP 工具枚举。
6. 未有实验标定时，禁止把 `Ra` 或效率描述为真实值。

## 工作区清理

1. 运行 `inventory`。
2. 运行 `plan` 并记录路径、预计释放量和 SHA。
3. 用户明确确认同一 SHA 后才能运行 `apply`。
4. apply 前复核计划未被修改；归档失败时禁止继续删除。
