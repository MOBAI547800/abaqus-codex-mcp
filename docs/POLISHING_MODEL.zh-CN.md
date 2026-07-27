# 双砂带宏观接触模型

## 范围

`DualBeltPolishingModelBuilder` 建立核电馈通管双砂带的第一阶段宏观接触模型：

- 轴线沿 Global X 的真圆柱 C3D8R 工件；
- 关于 `Y=0` 镜像的粗磨、精磨站；
- 大带轮 Ø63 mm、小带轮 Ø24 mm、中心距 207 mm；
- 两外公切线与两包络圆弧组成的闭合 S4R 砂带；
- 同一砂带网格贯穿预紧、接近、平衡和标定步骤；
- Frame RP、Actuator RP 与柔性弹簧加载；
- belt lineage、几何报告、CAE、INP 和 manifest。

本阶段不包含 thermal、material removal、roughness 或 DOE。

## 坐标和默认值

- Global X：工件轴向、砂带宽度方向。
- Global Y：两站镜像方向。
- Global Z：带轮中心距辅助方向。
- 工件：D=26 mm，L=160 mm，打磨区 X=40–120 mm。
- 粗磨目标力：30 N；预紧基线：90 N。
- 精磨目标力：20 N；预紧基线：60 N。

外公切几何的基准结果为：

- 切线段：206.079475 mm；
- 大带轮包角：190.810887°；
- 小带轮包角：169.189113°；
- 中性层带长：552.497599 mm。

## 安全执行

Builder 使用固定 `build_dual_belt_model.py` worker：

```text
MCP tool → Pydantic → normalized JSON → SHA-256
→ unique .mcp_tmp session → abaqus cae noGUI=fixed_worker -- payload result
→ artifact validation → atomic project publication
```

用户参数只作为 JSON 数据传递，不拼入 Python 源码。默认不覆盖已有项目。
不生成 CAE 的模式可使用 `abaqus python`；生成 `.cae` 必须进入 Abaqus/CAE
kernel，因为普通 `abaqus python` 只支持 ODB 等非 CAE 模块。

## 工程基线声明

默认砂带正交材料、摩擦、预紧、执行器刚度和目标法向力都标记为
`UNCALIBRATED_ENGINEERING_BASELINE`。模型求解收敛不等于物理正确，也不代表
实验标定或生产级工艺参数。
