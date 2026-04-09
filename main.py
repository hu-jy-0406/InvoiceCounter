#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
提取目录或单个 PDF 中“金额合计”右侧的金额并汇总到 CSV（最后一行写总额）。
依赖: pdfminer.six
用法:
    python extract_invoices.py /path/to/file_or_dir -o result.csv
"""

import argparse
import csv
import os
import re
from decimal import Decimal, InvalidOperation
from pdfminer.high_level import extract_text
import json
import shutil

def find_amount_near_keyword(text, keyword='金额合计'):
    # 统一空格，避免不可见空白影响索引
    text = text.replace('\xa0', ' ')
    idx = text.find(keyword)
    # 支持带货币符号或不带的数字，兼容英文/中文千位分隔符
    money_re = re.compile(r'[¥￥]?\s*([0-9]{1,3}(?:[,，][0-9]{3})*(?:\.[0-9]{1,2})?)')
    matches = list(money_re.finditer(text))
    if idx != -1:
        # 在关键字前后都搜索（向前200、向后400字符），以覆盖排版差异
        start = max(0, idx - 200)
        end = min(len(text), idx + 400)
        window = text[start:end]
        window_matches = list(money_re.finditer(window))
        if window_matches:
            # 优先选择关键字之后（靠右）的第一个匹配
            rel = [m for m in window_matches if m.start() >= (idx - start)]
            if rel:
                return rel[0].group(1)
            # 否则选择距离关键字最近的
            best = min(window_matches, key=lambda m: abs(m.start() - (idx - start)))
            return best.group(1)
    # 如果没找到关键字附近的，退化为全文最后一个金额（合计通常在底部）
    if matches:
        return matches[-1].group(1)
    return None

def parse_amount_str(s):
    if not s:
        return None
    # 提取数字部分，允许千位分隔符和小数
    m = re.search(r'([0-9]{1,3}(?:[,，][0-9]{3})*(?:\.[0-9]+)?|[0-9]+(?:\.[0-9]+)?)', s)
    if not m:
        return None
    num = m.group(1).replace(',', '').replace('，', '').strip()
    try:
        return Decimal(num)
    except InvalidOperation:
        return None

def extract_amount_from_matches(matches):
    """从解析出的 matches 列表中推断出发票总金额。
    策略：
    - 优先选择最后一个包含小数点的条目（例如 22.50）;
    - 若无小数点，则选择从后向前第一个数值 >= 10（排除单个碎片如票号片段）;
    - 最后回退为最后一个数字条目。
    """
    if not matches:
        return None
    # 包含小数点的优先（通常为金额）
    decimals = [m for m in matches if '.' in m]
    if decimals:
        return decimals[-1]
    # 只含整数的情况，尝试挑选合适的总金额（通常 >=10）
    ints = [m for m in matches if re.fullmatch(r'\d+', m)]
    for m in reversed(ints):
        try:
            if int(m) >= 10:
                return m
        except Exception:
            continue
    if ints:
        return ints[-1]
    return None


def extract_amount_from_pdf(path):
    try:
        text = extract_text(path)
    except Exception as e:
        return None, f'pdf文本提取失败: {e}', None, [], None
    # 与匹配逻辑一致，收集文档中出现的金额候选项以便调试
    money_re = re.compile(r'[¥￥]?\s*([0-9]{1,3}(?:[,，][0-9]{3})*(?:\.[0-9]{1,2})?)')
    matches = [m.group(1) for m in money_re.finditer(text)]

    # 优先从 matches 中推断总金额（按位置语义）
    amt_str = extract_amount_from_matches(matches)
    # 如果 matches 推断失败，再退回到关键字附近的查找
    if not amt_str:
        amt_str = find_amount_near_keyword(text)

    amt = parse_amount_str(amt_str)
    if amt is None:
        return None, '未能解析到金额', text, matches, amt_str
    return amt, None, text, matches, amt_str

def main():
    p = argparse.ArgumentParser(description='从 PDF 提取“金额合计”并汇总到 CSV。')
    p.add_argument('path', help='PDF 文件或包含 PDF 的目录（非递归）')
    p.add_argument('-o', '--output', default='invoices_summary.csv', help='输出 CSV 文件名')
    p.add_argument('--dump-dir', default=None, help='保存解析结果的目录，默认在目标目录下创建 parsed_results')
    p.add_argument('--cleanup', action='store_true', help='处理完成后删除解析结果文件夹 parsed_results')
    args = p.parse_args()

    target = args.path
    files = []
    if os.path.isdir(target):
        for f in os.listdir(target):
            if f.lower().endswith('.pdf'):
                files.append(os.path.join(target, f))
    elif os.path.isfile(target) and target.lower().endswith('.pdf'):
        files = [target]
    else:
        print('输入既不是 PDF 文件也不是包含 PDF 的目录。')
        return

    # 确定解析结果输出目录
    if args.dump_dir:
        dump_dir = args.dump_dir
    else:
        # 若 target 是目录，则在其下创建 parsed_results，否则在文件所在目录创建
        if os.path.isdir(target):
            dump_dir = os.path.join(target, 'parsed_results')
        else:
            dump_dir = os.path.join(os.path.dirname(target), 'parsed_results')
    os.makedirs(dump_dir, exist_ok=True)

    # 确定输出 CSV 路径：若用户未指定输出文件名，默认把 invoices_summary.csv 保存到 target 路径下
    if args.output == 'invoices_summary.csv':
        if os.path.isdir(target):
            out_path = os.path.join(target, 'invoices_summary.csv')
        else:
            out_path = os.path.join(os.path.dirname(target), 'invoices_summary.csv')
    else:
        out_path = args.output

    rows = []
    total = Decimal('0.00')
    for fp in files:
        amt, err, text, matches, amt_str = extract_amount_from_pdf(fp)

        # 将解析结果写入文件（TXT + JSON）以便人工检查
        base = os.path.splitext(os.path.basename(fp))[0]
        try:
            txt_path = os.path.join(dump_dir, base + '.txt')
            with open(txt_path, 'w', encoding='utf-8') as tf:
                tf.write(text or '')
            json_path = os.path.join(dump_dir, base + '.json')
            info = {
                'filename': os.path.basename(fp),
                'amt_str': amt_str,
                'matches': matches,
                'amount': f'{amt:.2f}' if isinstance(amt, Decimal) else None,
                'text_preview': (text[:1000] + '...') if text and len(text) > 1000 else (text or '')
            }
            with open(json_path, 'w', encoding='utf-8') as jf:
                json.dump(info, jf, ensure_ascii=False, indent=2)
        except Exception as e:
            print(f'写入解析结果失败: {fp} -> {e}')

        if amt is not None:
            rows.append((os.path.basename(fp), f'{amt:.2f}'))
            total += amt
            print(f'已处理: {fp} -> {amt:.2f}')
        else:
            rows.append((os.path.basename(fp), f'ERROR: {err}'))
            print(f'处理失败: {fp} -> {err}')

    # 写 CSV，最后一行写总额
    with open(out_path, 'w', newline='', encoding='utf-8-sig') as f:
        writer = csv.writer(f)
        writer.writerow(['filename', 'amount'])
        for r in rows:
            writer.writerow(r)
        writer.writerow(['TOTAL', f'{total:.2f}'])

    print('--------------------------------')
    print(f'已写入: {out_path}')
    print(f'解析结果已保存到: {dump_dir}')
    print(f'总额 (合计): {total:.2f}')

    if args.cleanup:
        try:
            if os.path.exists(dump_dir) and os.path.isdir(dump_dir):
                shutil.rmtree(dump_dir)
                print(f'已删除解析结果文件夹: {dump_dir}')
        except Exception as e:
            print(f'删除解析结果失败: {e}')

if __name__ == '__main__':
    main()