# InvoiceCounter

本工具用于从统一格式的 PDF 发票中提取“金额合计”并生成汇总 CSV。会把每个 PDF 的提取文本与解析信息导出到 `parsed_results` 文件夹供人工检查。

## 主要功能

- 提取每份发票的金额并汇总到 CSV（最后一行写 TOTAL）。
- 为每个 PDF 生成 `.txt`（完整文本）和 `.json`（解析信息、候选金额、文本预览）。
- 可选删除临时解析结果目录（`--cleanup`）。

## 安装

在项目目录（`InvoiceCounter`）运行：

```powershell
pip install -r requirements.txt
```

## 用法

将所有发票pdf放在一个目录下，运行：
```powershell
# 处理目录（不递归），将 summary 写到目标目录下，并删除解析结果
python main.py "path/to/invoices" --cleanup
```

## 输出说明

- 终端会输出总金额
- CSV（默认名 `invoices_summary.csv`）会被保存在目标目录（若未指定 `-o`）。
- 每个 PDF 会在 `parsed_results`（或 `--dump-dir` 指定目录）下生成 `.txt` 与 `.json`，`.json` 包含：原文件名、推断的 amt_str、候选 matches 列表、最终解析金额与文本预览。
