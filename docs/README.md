# 记录与报告

- **最终报告（英文提交版）：** [Final-Report.pdf](Final-Report.pdf)；中文版 [最终报告-提交版.pdf](最终报告-提交版.pdf)，两版章节编号一致。
- **答辩材料：** [演讲排练指南](PPT_guide.pdf)（由 `demo/web/export/present_guide.py` 生成）· [答辩 QA 指南](答辩QA指南.pdf)。
- 报告与 QA 指南的 Markdown 源文件只保存在本地（见 `.gitignore`），仓库只发布 PDF；修改后运行 `python docs/build_report_pdf.py <md> <pdf>` 重新生成，需要 `pip install markdown`、本机的 Edge 或 Chrome，并联网加载 Mermaid。报告用图由 [make_training_figures.py](make_training_figures.py) 和 [make_dataset_figure.py](make_dataset_figure.py) 重建。
- 实验记录：每次实验复制[简短模板](experiment_template.md)，填写运行方法、设置与结果即可。
- [数据准备说明](datasets.md) · [开发日志](开发日志.md) · [课程项目要求](Project%20Instructions-%20PML%202026.pdf) · [项目提案](Group_12_EMGInsight_Visual_Proposal_Revised.pdf)

任务选择和代码分区统一看[主 README](../README.md)，提交步骤看[贡献指南](../CONTRIBUTING.md)。
