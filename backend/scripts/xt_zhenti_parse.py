#!/usr/bin/env python3
"""解析 xt 真题仓库（模块目录 → 每卷一篇 md）为统一 jsonl。

输入：ERRRC/xingcezhenti 稀疏克隆目录（仅 .md，无 90-图片/）。
输出：每行一个题目：
  {paper, year, region, mod, no, qid, subtype, material, stem, options, answer,
   explanation, images(含材料图与题干图，按序去重保留多图), option_imgs(按选项字母), exp_images}
模块目录映射：政治理论/常识判断→changshi，言语→yanyu，数量→shuliang，
判断→panduan，资料→ziliao（与本库 MODULE_ORDER 一致）。
用法：
    python backend/scripts/xt_zhenti_parse.py --src D:/xt_src --out /tmp/xt.jsonl
"""
import argparse
import html
import json
import os
import re
import sys

MOD_MAP = {
    "01-政治理论": "changshi",
    "02-常识判断": "changshi",
    "03-言语理解与表达": "yanyu",
    "04-数量关系": "shuliang",
    "05-判断推理": "panduan",
    "06-资料分析": "ziliao",
}
HEAD_Q = re.compile(r"^(#{2,3})\s*第\s*(\d+)\s*题")
HEAD_MAT = re.compile(r"^#{2}\s*材料\s*(\d+)")
HEAD_SECTION = re.compile(r"^#{1,2}\s+(?!材料\s*\d+|第\s*\d+\s*题)\S")
QID_RE = re.compile(r"<sub>\s*qid\s*(\d+)\s*(?:·\s*([^<]+?))?\s*</sub>")
OPT_RE = re.compile(r"^-\s*\*\*([A-Z])\*\*\s*[.、．]?\s*(.*)$")
ANS_RE = re.compile(r"\*\*答案\*\*\s*[::：]\s*(.+)")
IMG_RE = re.compile(r'src="(\.\./)?(90-图片/[^"]+)"')
TAG_RE = re.compile(r"<[^>]+>")

_SUP_MAP = str.maketrans("0123456789+-=()", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾")
_SUB_MAP = str.maketrans("0123456789+-=()", "₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎")
_STANDALONE_SUBTYPES = frozenset({"类比推理", "定义判断", "图形推理", "数字推理"})


def _html_table_to_text(m: re.Match) -> str:
    tbl = m.group(0)
    rows: list[str] = []
    for tr in re.findall(r"<tr\b[^>]*>([\s\S]*?)</tr>", tbl, re.IGNORECASE):
        cells = [
            html.unescape(TAG_RE.sub("", c)).replace("\xa0", " ").strip()
            for c in re.findall(r"<t[hd]\b[^>]*>([\s\S]*?)</t[hd]>", tr, re.IGNORECASE)
        ]
        if any(cells):
            rows.append("| " + " | ".join(cells) + " |")
    return "\n" + "\n".join(rows) + "\n" if rows else ""


def clean_html(s: str) -> str:
    # 1) 保留表格为管道文本表，不把单元格文字揉成一团
    s = re.sub(r"<table\b[^>]*>[\s\S]*?</table>", _html_table_to_text, s, flags=re.IGNORECASE)
    # 2) 保留逻辑填空下划线标记（<u> </u> / 空下划线 span → ________）
    s = re.sub(r"<u\b[^>]*>[\s\xa0\u3000]*</u>", "________", s, flags=re.IGNORECASE)
    s = re.sub(
        r'<span\b[^>]*underline[^>]*>[\s\xa0\u3000]*</span>',
        "________",
        s,
        flags=re.IGNORECASE,
    )
    # 3) 保留简单数字/符号上下标（如 CO₂ / m² / 10³）
    s = re.sub(
        r"<sup\b[^>]*>\s*([0-9+\-=()]+)\s*</sup>",
        lambda m: m.group(1).translate(_SUP_MAP),
        s,
        flags=re.IGNORECASE,
    )
    s = re.sub(
        r"<sub\b[^>]*>\s*([0-9+\-=()]+)\s*</sub>",
        lambda m: m.group(1).translate(_SUB_MAP),
        s,
        flags=re.IGNORECASE,
    )
    s = re.sub(r"<p\b[^>]*>\s*", "\n", s, flags=re.IGNORECASE)
    s = re.sub(r"</p>", "", s, flags=re.IGNORECASE)
    s = re.sub(r"<br\s*/?>", "\n", s, flags=re.IGNORECASE)
    s = TAG_RE.sub("", s)
    s = html.unescape(s)
    s = s.replace("　", " ").replace("\xa0", " ")
    lines = [ln.strip() for ln in s.split("\n")]
    return "\n".join(ln for ln in lines if ln).strip()


def _dedupe_order(items: list[str]) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for x in items:
        if x and x not in seen:
            seen.add(x)
            out.append(x)
    return out


def parse_file(path: str):
    """返回 (meta, [questions])；meta 取 frontmatter 的试卷/年份/地区。"""
    text = open(path, encoding="utf-8").read()
    meta = {}
    if text.startswith("---"):
        end = text.find("\n---", 3)
        if end > 0:
            for ln in text[3:end].splitlines():
                m = re.match(r"(\S+?)\s*[:：]\s*\"?(.+?)\"?\s*$", ln)
                if m:
                    meta[m.group(1)] = m.group(2)
    # 切块：材料/题头驱动状态机
    cur_mat_txt: list[str] = []  # 当前材料原文片段
    mat_imgs: list[str] = []     # 当前材料配图（图表/表格图片，随材料重置）
    material = ""                # 已完成的当前材料文本
    mat_no = 0                   # 当前材料编号（## 材料 N）
    q: dict | None = None
    out: list[dict] = []
    stage = "pre"                # pre | mat | stem | opt | ans | exp
    exp_buf: list[str] = []
    exp_imgs: list[str] = []

    def reset_material():
        nonlocal material, mat_no
        material = ""
        mat_no = 0
        cur_mat_txt.clear()
        mat_imgs.clear()

    def flush_exp():
        q["explanation"] = clean_html("".join(exp_buf))
        q["exp_images"] = _dedupe_order(list(exp_imgs))
        exp_buf.clear()
        exp_imgs.clear()

    def flush_q():
        nonlocal q
        if q is None:
            return
        flush_exp()
        q["material"] = material
        q["mat_no"] = mat_no
        if mat_imgs:
            q["images"] = _dedupe_order(list(mat_imgs) + list(q["images"]))
        else:
            q["images"] = _dedupe_order(list(q["images"]))
        out.append(q)
        q = None

    for raw in text.splitlines():
        line = raw.rstrip()
        mm = HEAD_MAT.match(line)
        mq = HEAD_Q.match(line)
        if mm:
            flush_q()
            reset_material()
            mat_no = int(mm.group(1))
            stage = "mat"
            continue
        if HEAD_SECTION.match(line):
            # 新的二级章节标题出现时，强制清空上一材料上下文，杜绝材料向后粘连
            flush_q()
            reset_material()
            stage = "pre"
            continue
        if mq:
            flush_q()
            hashes, q_no = mq.group(1), int(mq.group(2))
            m_qid = QID_RE.search(line)
            subtype = (m_qid.group(2) or "").strip() if m_qid else ""
            # 与 `## 材料 N` 同级的 `## 第 N 题` 或独立题型（类比/定义/图推/数推）属于独立题，立刻重置材料
            if len(hashes) == 2 or subtype in _STANDALONE_SUBTYPES:
                reset_material()
            q = {
                "no": q_no,
                "qid": int(m_qid.group(1)) if m_qid else None,
                "subtype": subtype,
                "stem_parts": [],
                "options": {},
                "answer": "",
                "images": [],
                "option_imgs": {},
            }
            stage = "stem"
            continue
        if q is None:
            if stage == "mat":
                for im in IMG_RE.findall(line):
                    mat_imgs.append(im[1])
                cur_mat_txt.append(line + "\n")
                material = clean_html("".join(cur_mat_txt))
            continue
        m_opt = OPT_RE.match(line)
        m_ans = ANS_RE.search(line)
        if line.strip() == "---":
            flush_q()
            stage = "pre"
            continue
        if m_opt:
            stage = "opt"
            letter, otxt = m_opt.group(1), m_opt.group(2)
            oimgs = [im[1] for im in IMG_RE.findall(otxt)]
            if oimgs:
                q["option_imgs"][letter] = oimgs
            otxt = re.sub(r"✅", "", clean_html(otxt)).strip()
            q["options"][letter] = otxt
            continue
        if m_ans:
            stage = "exp"
            q["answer"] = re.sub(r"[^A-Z对错误√×ABCD]", "", m_ans.group(1).strip()) or m_ans.group(1).strip()
            continue
        if stage == "exp":
            if re.fullmatch(r"\s*\*{0,2}官方解析\*{0,2}\s*", line):
                continue
            for im in IMG_RE.findall(line):
                exp_imgs.append(im[1])
            exp_buf.append(line + "\n")
        elif stage == "opt":
            if q["options"]:
                k = list(q["options"])[-1]
                for im in IMG_RE.findall(line):
                    q["option_imgs"].setdefault(k, []).append(im[1])
                q["options"][k] = (q["options"][k] + " " + clean_html(line)).strip()
        else:
            for im in IMG_RE.findall(line):
                q["images"].append(im[1])
            q["stem_parts"].append(line)
    flush_q()

    for q in out:
        q["stem"] = clean_html("\n".join(q.pop("stem_parts")))
        q["paper"] = meta.get("试卷") or os.path.basename(path)[:-3]
        q["year"] = meta.get("年份") or ""
        q["region"] = meta.get("地区") or ""
    return meta, out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    n_q = 0
    n_files = 0
    bad = []
    with open(args.out, "w", encoding="utf-8") as f:
        for d, mod in MOD_MAP.items():
            dp = os.path.join(args.src, d)
            if not os.path.isdir(dp):
                print(f"缺目录 {d}，跳过", file=sys.stderr)
                continue
            for fn in sorted(os.listdir(dp)):
                if not fn.endswith(".md"):
                    continue
                n_files += 1
                try:
                    _, qs = parse_file(os.path.join(dp, fn))
                except Exception as e:  # noqa: BLE001 批量解析容错，坏文件收集后人工看
                    bad.append((d, fn, str(e)))
                    continue
                for q in qs:
                    q["mod"] = mod
                    f.write(json.dumps(q, ensure_ascii=False) + "\n")
                    n_q += 1
    print(f"解析 {n_files} 文件 → {n_q} 题 -> {args.out}")
    if bad:
        print(f"解析失败 {len(bad)} 文件：")
        for d, fn, e in bad[:20]:
            print(f"  {d}/{fn}: {e}")


if __name__ == "__main__":
    main()
