# 接触力自动标定

## 状态机

```text
PREVIEW → VALIDATE_BASE_MODEL → ZERO_CHECK → SEARCH_CONTACT
→ BUILD_BRACKET → ITERATE → FINAL_VERIFY → CONVERGED / FAILED
```

单站标定时另一站保持零接近量；`both` 按 rough、fine 顺序执行。

## 算法

1. 零加载检查，异常初始接触返回
   `INITIAL_INTERFERENCE_OR_PRELOAD_ERROR`。
2. 候选步长倍增，建立 `F_low < target < F_high`。
3. 斜率有效时使用受保护割线，否则回退二分。
4. 检测非单调、零力到高力阶跃、求解失败和目标不可达。
5. 达到相对误差 3% 或绝对误差 0.5 N 后，创建新的 independent final job。
6. final job 必须通过 G0–G7，才能返回 `CONVERGED`。

每个候选都有独立 job_id、INP、日志、ODB、metrics 和 case hash。`state.json`
原子更新；`resume=true` 只接受相同 config SHA 和 base model hash。

## 三路力与压力积分

- 主指标：工件支撑 RF 沿局部法向投影。
- 辅助指标：Actuator RP 反力。
- 接触积分：`CPRESS × CNAREA`。

固定 ODB worker 在缺少 `CNAREA` 时直接失败，不允许简单累加 CPRESS。
三路力误差必须不超过 5%。

## G0–G7

- G0：Schema、单位、路径。
- G1：真圆柱、闭合砂带、镜像、初始穿透。
- G2：网格和 lineage。
- G3：预紧。
- G4：零载荷。
- G5：bracket、单调性、阶跃。
- G6：目标力与独立复算。
- G7：三路力、能量、接触面积、穿透、CPRESS。

任何一门失败都不能报告 converged。普通 pytest 与合成曲线不能替代真实
Abaqus 2025 final job。

## 0.4.0 实机验证状态

2026-07-27 在 Abaqus 2025 上，粗磨与精磨均完成了独立 final job：

- rough：0.602679550°，支承力 30.000912 N；
- fine：0.403736919°，支承力 20.000816 N。

这两项只代表 G6 通过，并不代表完整标定成功。当前工程基线的预紧误差使 G3 失败，
且 `CPRESS × CNAREA` 与支承/机架反力未在 5% 内闭合，G7 失败。因此工具返回
`QUALITY_GATES_FAILED`；在这两个问题修复并完成双站联合复算前，不得将结果标记为
`CONVERGED`。
