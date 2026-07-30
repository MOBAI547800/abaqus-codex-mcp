# 材料去除模型与标定

## 模型

局部去除增量采用 Preston 幂律：

```text
Δh = K · p^α · v_rel^β · Δt
```

其中 `p` 为局部压力（MPa），`v_rel` 为砂带与工件表面的相对速度（mm/s），`K` 为需由实验识别的材料—磨料—工艺组合系数。每步去除量受 `max_step_removal_um` 限制，并检查更新后半径必须为正。去除体积按圆柱壳环的精确体积计算，同时报告离散近似的守恒误差。

## 标定数据

以 `examples/calibration_data_template.csv` 为模板。必须包含：

```text
stage, grit, normal_force_N, belt_speed_mps, workpiece_rpm,
traverse_speed_mms, passes, initial_Ra_um, final_Ra_um, removed_depth_um
```

粗磨、精磨应分别覆盖目标工况附近的多个载荷、速度和遍数。去除深度应使用同一测量定义、同一基准和足够重复样本。配置中的 `removal_model.calibration_file` 必须位于 Abaqus MCP 工作区内。

## 状态解释

- `CALIBRATED`：本次输入引用了有效标定 CSV，或明确提供了阶段系数。
- `UNVERIFIED_DEFAULT` / `UNVERIFIED`：使用默认系数，只可比较参数变化趋势。

未标定效率不得作为产能承诺、加工余量验收或生产放行依据。
