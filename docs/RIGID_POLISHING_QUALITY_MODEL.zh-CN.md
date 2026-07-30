# 刚性等效双砂带抛光质量模型

## 目标与边界

`simulate_polishing_quality` 在一个周期表面网格上依次计算粗磨和精磨，直接输出圆度、直线度、表面粗糙度 `Ra` 与抛光效率。本管线采用刚性等效接触工具，不模拟柔性砂带变形、预紧、带轮包角或砂带—带轮接触。

刚性 Abaqus 作业仅用于验证宏观接触载荷、位置、干涉和接触宽度数量级；质量演化由确定性的运动学、压力核、材料去除与粗糙度代理模型完成。

## 计算流程

1. 根据直径、长度和抛光区建立 `x × θ` 周期网格。
2. 生成工件旋转与轴向往复运动，换向段使用有限加速时间。
3. 将粗磨 30 N、精磨 20 N 等法向力离散为归一化压力核。
4. 以 Preston 幂律累计去除深度并更新真实半径。
5. 以经验指数代理更新每个网格点的 `Ra`。
6. 依次完成粗磨和精磨，计算四项指标、质量判定及文件清单。

## 输出

每次运行创建独立结果目录，包括：

- `quality_metrics.json`、`quality_report.md`；
- `final_surface.csv`、`removal_map.csv`、`roughness_map.csv`、`coverage_map.csv`；
- `roundness_by_section.csv`、`straightness_by_generatrix.csv`；
- `efficiency.json`、`calibration_status.json`；
- `normalized_config.json`、`run_manifest.json`。

结果先写入 staging 目录，全部成功后原子发布。输入配置与引用 CSV 的内容哈希共同绑定执行确认。

## 刚性 Abaqus 验证

2026-07-30 在 Abaqus 2025 中完成：

- `rough_rigid_contact_validation`：30 N，反力误差 0.000275%，接触中心 0 mm，接触宽度约 10 mm；
- `fine_rigid_contact_validation`：20 N，反力误差 0.000288%，接触中心 0 mm，接触宽度约 6 mm；
- `combined_rigid_contact_validation`：总载荷 50 N，反力误差 0.000313%，两工位在 -20 mm 与 20 mm 同时接触。

三例初始干涉均为 0.001 mm。设定粗/精核宽分别为 8 mm/5 mm，验证宽度处于同一数量级。证据文件为 `D:\AbaqusCodexWorkspace\results\rigid_contact_validation.json`。

## 已知限制

- 刚性工具不能预测砂带局部挠曲、预紧变化和带轮系统动力学。
- 未标定的材料去除系数和 `Ra` 代理只反映相对趋势。
- 最小区域圆度使用数值近似；生产验收仍应以合规计量设备和标准流程为准。
