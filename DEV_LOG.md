# 开发日志

## 2026-07-30

- 将未提交柔性质量门工作归档到本地分支 `archive/flexible-belt-quality-gates-20260730`，提交 `8092ecb`。
- 从 `main` 创建 `feature/rigid-polishing-quality-pipeline`，仅迁移已审计的 0.4.0 legacy 工具提交。
- 实现周期表面网格、运动学、压力核、材料去除、粗糙度代理、四指标、报告、标定和安全执行服务。
- 新增 `simulate_polishing_quality`，MCP 工具数更新为 15。
- 真实 Abaqus 2025 刚性验证三例通过；证据写入 `D:\AbaqusCodexWorkspace\results\rigid_contact_validation.json`。
- D26/L160/80 mm 示例运行成功；无实验数据时保持 `UNVERIFIED`。
- cleanup 默认七天保护窗口 dry-run：约 99.50 GB、1,964 项，预计释放 0 bytes；计划位于
  `D:\AbaqusCodexWorkspace\cleanup_plans\20260730-154248\cleanup_plan.json`，
  SHA 为 `0a02d8e0e5e0b23b74c270d80bb5a97f8910f049920508e93280ec84b9afc14a`；
  未执行 apply。
- 全量测试 230 passed、2 skipped，覆盖率 80.67%；0.5.0 build、editable install、
  `pip check`、15 工具 STDIO MCP 枚举与 Abaqus Python smoke test 通过。
