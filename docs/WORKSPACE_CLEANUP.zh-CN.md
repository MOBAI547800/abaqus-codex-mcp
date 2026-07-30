# 抛光仿真工作区清理

清理工具采用“盘点—计划—哈希确认—执行”四步流程。默认只生成 dry-run 结果，不会删除文件。

```powershell
python scripts/cleanup_polishing_artifacts.py inventory --workspace D:\AbaqusCodexWorkspace
python scripts/cleanup_polishing_artifacts.py plan --workspace D:\AbaqusCodexWorkspace
python scripts/cleanup_polishing_artifacts.py apply --plan <plan.json> --confirm-sha <sha>
```

分类包括：

- `KEEP`：Git、文档、配置、汇总、清单、最终指标、最终 ODB 和用户输入；
- `ARCHIVE_THEN_DELETE`：先写入 `archive/flexible_belt_legacy_20260730.zip`，校验归档成功后才删除；
- `DELETE_REBUILDABLE`：失败候选、重复传递/修正结果、已替代网格和临时 restart；
- `MANUAL_REVIEW`：符号链接、最近修改、规则不明确或高价值文件。

`apply` 要求计划文件中记录的 SHA 与 `--confirm-sha` 完全一致，并在执行前复核文件大小、修改时间和内容哈希。计划生成后发生变化的目标不会被静默处理。删除属于不可逆操作，必须由用户明确确认该次计划 SHA。
