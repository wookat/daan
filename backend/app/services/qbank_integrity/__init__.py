"""共享题库入库规范化与质量门禁核心引擎（Single Source of Truth）。

按职责拆分为四个子模块，本入口保留 100% 兼容导出：
- `text_rules.py`：文本结构清洗、百分数/公式缺失、水印/旧法、去重键、填空与箭头规范化
- `media.py`：配图存在性、尺寸探测、微缩公式图与资料分析/全模块缺图缺材料检测
- `splice_rules.py`：全五模块对称分类纠偏、无关材料前缀剥离与同/跨模块错拼检测
- `logic_rules.py`：标准答案冲突、孤立母材料缺失、类比解析脱节与跨篇错拼检测
"""

from __future__ import annotations

from app.services import quality
from app.services import taxonomy

from .logic_rules import (
    _term_hits_text,
    is_missing_parent_material,
    is_synthetic_leibi_expl_mismatch,
    is_xt_passage_mismatch,
    strict_answer_conflict,
)
from .media import (
    _has_inline_text_table,
    inspect_image_dimensions,
    is_missing_required_figure,
    is_multi_chart_suspect,
    is_thin_formula_strip,
    is_tiny_formula_stem_hole,
    is_tiny_image,
    is_ziliao_missing_material,
    missing_image_files,
    parse_images_list,
)
from .splice_rules import (
    _detect_target_from_explanation,
    _extract_bigrams,
    _stem_expl_coherent,
    classify_changshi_defect,
    detect_canonical_module,
    is_same_module_splice_mismatch,
    strip_spliced_material_prefix,
)
from .text_rules import (
    COMPETITOR_WATERMARK_RE,
    DEPRECATED_CIVIL_LAW_RE,
    VALID_MODULES,
    _DEDUPE_NON_WORD_RE,
    _FIGURE_STEM_RE,
    _PREV_ANS_LEAK_HEAD_RE,
    _bad_options_structural,
    _parse_options_dict,
    detect_deprecated_civil_laws,
    has_competitor_watermark,
    is_missing_pct_in_options,
    is_missing_pct_in_stem,
    is_stem_formula_hole,
    normalize_answer_text,
    normalize_logic_fill_blanks,
    normalized_dedupe_key,
    option_value_hash,
    restore_logic_arrows_in_explanation,
    strip_competitor_watermark,
    strip_embedded_options_in_stem,
    strip_prev_answer_leak,
    unescape_html_entities,
)


def normalize_question(item: dict) -> tuple[dict, list[str]]:
    """无损、确定性的入库前规范化（不修改原字典，返回副本与命中动作码列表）。"""
    out = dict(item or {})
    actions: list[str] = []

    mod = (out.get("module") or "").strip()
    sub = (out.get("submodule") or "").strip() or None
    q_text = out.get("question") or ""
    e_text = out.get("explanation") or ""
    opts = out.get("options")

    # 0) HTML 实体解码 + 上题尾句答案泄漏剥离 + 题干末尾重复选项剥离（R27）
    if q_text:
        q_unesc = unescape_html_entities(q_text)
        if q_unesc != q_text:
            q_text = q_unesc
            out["question"] = q_text
            actions.append("R27_html_unescaped")
        q_noleak = strip_prev_answer_leak(q_text)
        if q_noleak != q_text:
            q_text = q_noleak
            out["question"] = q_text
            actions.append("R27_prev_ans_stripped")
        q_noopt = strip_embedded_options_in_stem(q_text, opts)
        if q_noopt != q_text:
            q_text = q_noopt
            out["question"] = q_text
            actions.append("R27_embedded_opts_stripped")
    if e_text:
        e_unesc = unescape_html_entities(e_text)
        if e_unesc != e_text:
            e_text = e_unesc
            out["explanation"] = e_text
            if "R27_html_unescaped" not in actions:
                actions.append("R27_html_unescaped")

    # 1) 解析抓取源前缀/广告清洗（安全保底）
    if e_text:
        cleaned_e = quality.sanitize_explanation(e_text)
        if cleaned_e and cleaned_e != e_text:
            e_text = cleaned_e
            out["explanation"] = e_text
            actions.append("R24_expl_sanitized")

    # 2) 全五模块对称分类检测 + 无关材料前缀剥离（含 szt 问题：与 xt (材料 N)）
    if mod in VALID_MODULES and q_text and e_text:
        act, target_mod, target_sub = detect_canonical_module(
            mod, q_text, e_text, options=opts, submodule=sub, image=out.get("image")
        )
        if act == "reclassify" and target_mod and target_sub:
            mod = target_mod
            sub = target_sub
            out["module"] = mod
            out["submodule"] = sub
            if "tag3" in out:
                out["tag3"] = None
            actions.append("R20_reclassified")

        stripped = strip_spliced_material_prefix(
            q_text, e_text, mod, sub or "", options=opts, image=out.get("image")
        )
        if stripped is not None and stripped != q_text:
            q_text = stripped
            out["question"] = q_text
            actions.append("R21_prefix_stripped")

    # 3) 逻辑填空空位补全横线（支持年份前缀、全角＿、多空格与单空格）
    if mod == "yanyu" and q_text:
        filled = normalize_logic_fill_blanks(mod, sub, q_text, opts)
        if filled != q_text:
            q_text = filled
            out["question"] = q_text
            actions.append("R22_blanks_filled")

    # 4) 逻辑翻译解析箭头还原
    if e_text and "[图]" in e_text:
        arrowed = restore_logic_arrows_in_explanation(e_text)
        if arrowed != e_text:
            e_text = arrowed
            out["explanation"] = e_text
            actions.append("R23_logic_arrows_restored")

    # 5) 规范二级题型名对齐 taxonomy.json
    if mod in VALID_MODULES and sub:
        canon_sub = taxonomy.group_name(mod, sub)
        if canon_sub and canon_sub != sub:
            out["submodule"] = canon_sub

    return out, actions


def inspect_question(item: dict, *, qimg_dir: str | None = None) -> dict[str, list[str]]:
    """对（已规范化的）题目执行结构与内容完整性检查，返回 hard_errors 与 soft_flags。"""
    hard: list[str] = []
    soft: list[str] = []

    mod = (item.get("module") or "").strip()
    q_text = (item.get("question") or "").strip()
    e_text = (item.get("explanation") or "").strip()
    ans = (item.get("answer") or "").strip().upper()
    opts = _parse_options_dict(item.get("options"))
    img = item.get("image")
    extra_imgs = item.get("extra_imgs") or item.get("images")
    opt_imgs = item.get("option_imgs")
    sub = (item.get("submodule") or "").strip()

    # R17 基础结构完整性
    if mod not in VALID_MODULES or not q_text or not ans:
        hard.append("R17_structural_broken")
    else:
        opt_err = _bad_options_structural(opts)
        if opt_err and not opt_imgs:
            hard.append("R17_structural_broken")
        elif opts:
            letters = [ch for ch in ans if ch in "ABCDEFGH"]
            if not letters or any(ch not in opts for ch in letters):
                hard.append("R17_structural_broken")

    # R17 解析结论与标准答案冲突（单选题高置信规则）
    if strict_answer_conflict(item):
        hard.append("R17_answer_conflict")

    # R14 题干或选项丢失关键百分数/增长率 或 数学公式挖空
    if mod in ("ziliao", "shuliang") and (
        is_missing_pct_in_stem(q_text)
        or is_missing_pct_in_options(mod, opts)
        or is_stem_formula_hole(mod, q_text, img)
    ):
        hard.append("R14_missing_pct")

    # R15 缺统计图表/文字材料，或全模块必配图/表缺失，或声明配图文件不存在
    if is_ziliao_missing_material(
        mod, q_text, img, e_text, qimg_dir=qimg_dir, extra_imgs=extra_imgs, options=opts
    ):
        hard.append("R15_missing_material")
    if is_missing_required_figure(
        mod, sub, q_text, opts, img, option_imgs=opt_imgs, extra_imgs=extra_imgs, qimg_dir=qimg_dir
    ):
        hard.append("R15_missing_figure")
    if missing_image_files(img, opt_imgs, qimg_dir, extra_imgs=extra_imgs):
        hard.append("R15_missing_image_file")

    # R31 孤立母材料缺失（言语篇章阅读 / 判断推理一拖五）
    if is_missing_parent_material(mod, sub, q_text, e_text):
        hard.append("R31_missing_parent_material")

    # R32 合成类比推理题解析与选项脱节
    if is_synthetic_leibi_expl_mismatch(mod, sub, q_text, opts, e_text):
        hard.append("R32_leibi_expl_mismatch")

    # R25 微缩行内公式小图被误作题干主图导致挖空/挤掉统计图
    if is_tiny_formula_stem_hole(mod, q_text, img, qimg_dir, extra_imgs=extra_imgs):
        hard.append("R25_tiny_formula_stem_hole")

    # R16 题干与解析错拼（跨模块 + 同模块三边失联/张冠李戴 + xt 跨篇错拼）
    if mod in VALID_MODULES and q_text and e_text:
        act, _, _ = detect_canonical_module(mod, q_text, e_text, options=opts, submodule=sub, image=img)
        if (
            act == "disable_mismatch"
            or is_same_module_splice_mismatch(mod, sub, q_text, opts, e_text, img)
            or is_xt_passage_mismatch(
                mod, sub, q_text, opts, e_text, material_hash=item.get("material_hash"), image=img
            )
        ):
            hard.append("R16_splice_mismatch")

    # R18 解析残留 [图] 占位符（软标：新入库转待审，存量降权追踪）
    if "[图]" in e_text:
        soft.append("R18_expl_placeholder_tu")

    # R19 单图资料题但解析引用图2/表2（已有 ≥2 张图时不触发；新入库转待审，存量隔离）
    if is_multi_chart_suspect(mod, img, e_text, extra_imgs=extra_imgs):
        soft.append("R19_multi_chart_suspect")

    return {"hard_errors": hard, "soft_flags": soft}


__all__ = [
    "COMPETITOR_WATERMARK_RE",
    "DEPRECATED_CIVIL_LAW_RE",
    "VALID_MODULES",
    "_DEDUPE_NON_WORD_RE",
    "_FIGURE_STEM_RE",
    "_PREV_ANS_LEAK_HEAD_RE",
    "_bad_options_structural",
    "_detect_target_from_explanation",
    "_extract_bigrams",
    "_has_inline_text_table",
    "_parse_options_dict",
    "_stem_expl_coherent",
    "_term_hits_text",
    "classify_changshi_defect",
    "detect_canonical_module",
    "detect_deprecated_civil_laws",
    "has_competitor_watermark",
    "inspect_image_dimensions",
    "inspect_question",
    "is_missing_parent_material",
    "is_missing_pct_in_options",
    "is_missing_pct_in_stem",
    "is_missing_required_figure",
    "is_multi_chart_suspect",
    "is_same_module_splice_mismatch",
    "is_stem_formula_hole",
    "is_synthetic_leibi_expl_mismatch",
    "is_thin_formula_strip",
    "is_tiny_formula_stem_hole",
    "is_tiny_image",
    "is_xt_passage_mismatch",
    "is_ziliao_missing_material",
    "missing_image_files",
    "normalize_answer_text",
    "normalize_logic_fill_blanks",
    "normalize_question",
    "normalized_dedupe_key",
    "option_value_hash",
    "parse_images_list",
    "restore_logic_arrows_in_explanation",
    "strict_answer_conflict",
    "strip_competitor_watermark",
    "strip_embedded_options_in_stem",
    "strip_prev_answer_leak",
    "strip_spliced_material_prefix",
    "unescape_html_entities",
]
