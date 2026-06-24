#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Google 表單批次報名工具 (Google Form batch submitter)

設計目標：
  - 每週連結都會變、表單欄位代碼 (entry.xxx) 也跟著變 → 程式自動偵測欄位
  - 連結只開約 5 分鐘 → 事前把 people.csv 填好，連結一開就秒送
  - 只用 Python 內建套件，免安裝任何東西

兩個模式：
  1) inspect  : 讀取本週連結的所有欄位，並產生 people_template.csv（CSV 範本）
  2) submit   : 讀取 people.csv，逐筆把每位報名者送進表單

用法：
  # 步驟 1：連結一開，先看欄位 + 產生 CSV 範本
  python3 gform_signup.py inspect "https://forms.gle/xxxxxxxx"

  # 步驟 2：把 people_template.csv 改名 people.csv，填入所有人資料

  # 步驟 3：連結還開著時，批次送出
  python3 gform_signup.py submit "https://forms.gle/xxxxxxxx" --csv people.csv

  # 想先測試不真的送出（dry-run，只組好資料給你看）：
  python3 gform_signup.py submit "https://forms.gle/xxxxxxxx" --csv people.csv --dry-run
"""

import sys
import os
import re
import csv
import json
import argparse
import urllib.request
import urllib.parse
import urllib.error

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")

# Google 表單題型代碼
TYPE_NAMES = {
    0: "簡答 (short text)",
    1: "段落 (paragraph)",
    2: "單選 (radio)",
    3: "下拉 (dropdown)",
    4: "核取方塊/可複選 (checkbox)",
    5: "線性刻度 (scale)",
    7: "方格 (grid)",
    9: "日期 (date)",
    10: "時間 (time)",
}
# 這些題型沒有要填的輸入格（標題、圖片、分頁、影片）
NON_INPUT_TYPES = {6, 8, 11}


def http_get(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.geturl(), resp.read().decode("utf-8", "replace")


def resolve_form_url(url):
    """把 forms.gle 短網址解析成 docs.google.com 的 viewform 網址。"""
    final_url, html = http_get(url)
    # 確保是 viewform
    if "/viewform" not in final_url:
        if final_url.endswith("/edit"):
            final_url = final_url.replace("/edit", "/viewform")
        elif "/d/e/" in final_url and "/formResponse" not in final_url:
            final_url = final_url.rstrip("/")
            if not final_url.endswith("/viewform"):
                final_url += "/viewform"
    return final_url, html


def extract_public_load_data(html):
    """從表單 HTML 取出 FB_PUBLIC_LOAD_DATA_ 這個 JSON 結構。"""
    m = re.search(r"FB_PUBLIC_LOAD_DATA_\s*=\s*(\[.*?\])\s*;\s*</script>",
                  html, re.DOTALL)
    if not m:
        m = re.search(r"FB_PUBLIC_LOAD_DATA_\s*=\s*(\[.*?\])\s*;", html, re.DOTALL)
    if not m:
        raise RuntimeError("找不到表單資料 (FB_PUBLIC_LOAD_DATA_)。"
                           "這可能不是公開的 Google 表單，或連結已關閉。")
    return json.loads(m.group(1))


def extract_fbzx(html):
    m = re.search(r'name="fbzx"\s+value="(-?\d+)"', html)
    if m:
        return m.group(1)
    m = re.search(r'"fbzx"\s*:\s*"(-?\d+)"', html)
    return m.group(1) if m else None


def parse_fields(load_data):
    """
    解析出所有要填的欄位。
    回傳 list，每個元素是 dict：
      { entry_id, label, type, type_name, required, options, sub }
    grid（方格）題會展開成多列（每列一個 entry）。
    """
    fields = []
    try:
        questions = load_data[1][1]
    except (IndexError, TypeError):
        raise RuntimeError("表單結構無法解析（格式可能改變）。")

    for q in questions:
        if not isinstance(q, list) or len(q) < 4:
            continue
        label = q[1] or ""
        qtype = q[3]
        if qtype in NON_INPUT_TYPES:
            continue
        entries = q[4] if len(q) > 4 and isinstance(q[4], list) else None
        if not entries:
            continue
        for ent in entries:
            if not isinstance(ent, list) or not ent:
                continue
            entry_id = ent[0]
            # 選項（單選/下拉/核取）：ent[1] = [[optText,...], ...]
            options = []
            if len(ent) > 1 and isinstance(ent[1], list):
                for opt in ent[1]:
                    if isinstance(opt, list) and opt and opt[0] is not None:
                        options.append(str(opt[0]))
            required = bool(ent[2]) if len(ent) > 2 and ent[2] else False
            # grid 的列標題在 ent[3][0]
            sub = ""
            if len(ent) > 3 and isinstance(ent[3], list) and ent[3]:
                sub = str(ent[3][0]) if ent[3][0] is not None else ""
            fields.append({
                "entry_id": entry_id,
                "label": label.strip(),
                "sub": sub,
                "type": qtype,
                "type_name": TYPE_NAMES.get(qtype, f"type {qtype}"),
                "required": required,
                "options": options,
            })
    return fields


def count_pages(load_data):
    """計算分頁數（type 8 = 分頁），用來組 pageHistory。"""
    try:
        questions = load_data[1][1]
    except (IndexError, TypeError):
        return 1
    pages = 1
    for q in questions:
        if isinstance(q, list) and len(q) > 3 and q[3] == 8:
            pages += 1
    return pages


def column_name(f):
    """CSV 欄位標題：方格題用 '題目 [列]'，避免重複。"""
    if f["sub"]:
        return f"{f['label']} [{f['sub']}]"
    return f["label"]


# ---------------- inspect ----------------

def cmd_inspect(args):
    final_url, html = resolve_form_url(args.url)
    load_data = extract_public_load_data(html)
    fields = parse_fields(load_data)
    pages = count_pages(load_data)

    print(f"\n表單網址 (viewform): {final_url}")
    print(f"送出網址 (formResponse): {final_url.replace('/viewform', '/formResponse')}")
    print(f"分頁數: {pages}")
    print(f"\n共偵測到 {len(fields)} 個要填的欄位：\n")
    print("-" * 78)
    for i, f in enumerate(fields, 1):
        req = "★必填" if f["required"] else "  選填"
        print(f"{i:2d}. [{req}] {column_name(f)}")
        print(f"      代碼 entry.{f['entry_id']}  |  類型: {f['type_name']}")
        if f["options"]:
            print(f"      可選值: {' / '.join(f['options'])}")
    print("-" * 78)

    # 產生 CSV 範本
    out = args.out or "people_template.csv"
    headers = [column_name(f) for f in fields]
    with open(out, "w", newline="", encoding="utf-8-sig") as fp:
        w = csv.writer(fp)
        w.writerow(headers)
        # 放兩列空白範例供填寫
        w.writerow(["" for _ in headers])
        w.writerow(["" for _ in headers])
    print(f"\n已產生 CSV 範本：{out}")
    print("請把每位報名者填成一列（第一列是欄位標題，不要動），存成 people.csv。")
    print("核取/可複選欄位要填多個值時，用 | 分隔，例如：選項A|選項B")

    # 順便輸出「測試表單」用的欄位定義（貼進 Apps Script make_test_form.gs）
    defs = []
    for f in fields:
        defs.append({
            "type": f["type"],
            "label": column_name(f),
            "required": f["required"],
            "options": f["options"],
        })
    js_out = args.fields_out or "test_form_fields.js"
    with open(js_out, "w", encoding="utf-8") as fp:
        fp.write("// 由 gform_signup.py inspect 自動產生\n")
        fp.write("// 複製整段，貼進 make_test_form.gs 取代裡面的 var FIELDS = [...]\n")
        fp.write("var FIELDS = " + json.dumps(defs, ensure_ascii=False, indent=2) + ";\n")
    print(f"已產生測試表單欄位定義：{js_out}")
    print("（要建測試表單時，把這檔內容貼進 make_test_form.gs，詳見 README）")


# ---------------- submit ----------------

def build_payload(fields, row):
    """把 CSV 的一列資料，依欄位對應組成 Google 表單要的送出參數。"""
    payload = []  # list of (key, value) 以支援同 key 多值（複選）
    missing_required = []
    for f in fields:
        col = column_name(f)
        raw = row.get(col, "")
        val = (raw or "").strip()
        if not val:
            if f["required"]:
                missing_required.append(col)
            continue
        key = f"entry.{f['entry_id']}"
        if f["type"] == 4:  # 核取方塊/可複選
            for part in val.split("|"):
                part = part.strip()
                if part:
                    payload.append((key, part))
        elif f["type"] == 9:  # 日期 YYYY-MM-DD
            parts = re.split(r"[-/]", val)
            if len(parts) >= 3:
                payload.append((f"{key}_year", parts[0]))
                payload.append((f"{key}_month", parts[1]))
                payload.append((f"{key}_day", parts[2]))
            else:
                payload.append((key, val))
        elif f["type"] == 10:  # 時間 HH:MM
            parts = val.split(":")
            if len(parts) >= 2:
                payload.append((f"{key}_hour", parts[0]))
                payload.append((f"{key}_minute", parts[1]))
            else:
                payload.append((key, val))
        else:
            payload.append((key, val))
    return payload, missing_required


def post_form(response_url, payload, pages, fbzx):
    data = list(payload)
    data.append(("fvv", "1"))
    data.append(("pageHistory", ",".join(str(i) for i in range(pages))))
    if fbzx:
        data.append(("fbzx", fbzx))
    encoded = urllib.parse.urlencode(data, encoding="utf-8").encode("utf-8")
    req = urllib.request.Request(
        response_url, data=encoded,
        headers={"User-Agent": UA,
                 "Content-Type": "application/x-www-form-urlencoded",
                 "Referer": response_url.replace("/formResponse", "/viewform")},
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return resp.getcode(), resp.geturl()
    except urllib.error.HTTPError as e:
        return e.code, str(e)


def cmd_submit(args):
    if not os.path.exists(args.csv):
        sys.exit(f"找不到資料檔：{args.csv}（請先用 inspect 產生範本並填寫）")

    final_url, html = resolve_form_url(args.url)
    load_data = extract_public_load_data(html)
    fields = parse_fields(load_data)
    pages = count_pages(load_data)
    fbzx = extract_fbzx(html)
    response_url = final_url.replace("/viewform", "/formResponse")

    # 讀 CSV
    with open(args.csv, newline="", encoding="utf-8-sig") as fp:
        rows = [r for r in csv.DictReader(fp)]

    # 過濾整列空白
    def row_has_data(r):
        return any((v or "").strip() for v in r.values())
    rows = [r for r in rows if row_has_data(r)]

    if not rows:
        sys.exit("CSV 裡沒有任何報名資料。")

    # 檢查 CSV 欄位是否對得上表單
    form_cols = {column_name(f) for f in fields}
    csv_cols = set(rows[0].keys())
    unknown = csv_cols - form_cols
    if unknown:
        print("⚠ 注意：CSV 有些欄位在表單裡找不到（會被忽略），可能是表單這週改了：")
        for c in unknown:
            print(f"    - {c}")
    print(f"\n表單送出網址: {response_url}")
    print(f"準備送出 {len(rows)} 筆報名資料"
          + ("（dry-run，不會真的送出）" if args.dry_run else "") + "\n")

    ok, fail = 0, 0
    for i, row in enumerate(rows, 1):
        payload, missing = build_payload(fields, row)
        name_hint = next((v for v in row.values() if (v or "").strip()), "?")
        if missing:
            print(f"[{i}] ✗ 跳過（缺必填欄位: {', '.join(missing)}） - {name_hint}")
            fail += 1
            continue
        if args.dry_run:
            preview = ", ".join(f"{k}={v}" for k, v in payload[:6])
            print(f"[{i}] (dry-run) {name_hint}  →  {preview} ...")
            ok += 1
            continue
        code, info = post_form(response_url, payload, pages, fbzx)
        if code == 200:
            print(f"[{i}] ✓ 成功 - {name_hint}")
            ok += 1
        else:
            print(f"[{i}] ✗ 失敗 (HTTP {code}) - {name_hint}  {info}")
            fail += 1

    print(f"\n完成：成功 {ok} 筆，失敗/跳過 {fail} 筆。")
    if not args.dry_run and ok:
        print("建議：到表單的『回覆』或你的試算表確認筆數是否正確。")


def main():
    p = argparse.ArgumentParser(description="Google 表單批次報名工具")
    sub = p.add_subparsers(dest="cmd", required=True)

    pi = sub.add_parser("inspect", help="讀取表單欄位並產生 CSV 範本")
    pi.add_argument("url", help="表單連結 (forms.gle/... 或 docs.google.com/forms/...)")
    pi.add_argument("--out", help="輸出 CSV 範本檔名 (預設 people_template.csv)")
    pi.add_argument("--fields-out", help="輸出測試表單欄位定義檔名 (預設 test_form_fields.js)")
    pi.set_defaults(func=cmd_inspect)

    ps = sub.add_parser("submit", help="讀取 CSV 並批次送出報名")
    ps.add_argument("url", help="表單連結")
    ps.add_argument("--csv", default="people.csv", help="報名資料檔 (預設 people.csv)")
    ps.add_argument("--dry-run", action="store_true", help="只組資料不真的送出")
    ps.set_defaults(func=cmd_submit)

    args = p.parse_args()
    try:
        args.func(args)
    except urllib.error.URLError as e:
        sys.exit(f"連線失敗：{e}（請確認連結還開著、網路正常）")
    except RuntimeError as e:
        sys.exit(f"錯誤：{e}")


if __name__ == "__main__":
    main()
