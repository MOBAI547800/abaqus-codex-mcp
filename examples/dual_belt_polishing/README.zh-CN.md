# 双砂带示例

- `baseline.json`：双站模型。
- `rough_only.json`：仅粗磨站，用于 30 N 标定。
- `fine_only.json`：仅精磨站，用于 20 N 标定。

先把配置复制到 `ABAQUS_MCP_WORKSPACE_DIR`，调用 Builder 的
`confirmed=false` 预览 SHA，再以相同 SHA 确认执行。Builder 通过后，对生成的
项目调用 Calibrator。默认参数均为未实验标定的工程基线。
