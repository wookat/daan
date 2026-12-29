"""配图文件校验、尺寸探测、微缩公式图检测与资料分析/全模块缺图缺材料规则（R15/R19/R25）。"""

from __future__ import annotations

import json
import os
import re
import struct
from typing import Any

from .text_rules import _parse_options_dict

_EXPL_NEEDS_TABLE_OR_CHART = re.compile(
    r"(?:定位|查看)(?:材料)?(?:统计[图表]|(?:柱状|折线|饼状?|条形|扇形|趋势)图|图形|图[123一二三]|表格(?:材料)?[123一二三]?|第[一二三]张表格|表[123一二三](?:第|[，,：:\s]|可得|可知|与))"
    r"|由(?:材料)?(?:统计[图表]|(?:柱状|折线|饼状?|条形|扇形|趋势)图|图形|图[123一二三]|表格(?:材料)?|表[123一二三])"
    r"|表\s*[12一二]\s*为"
)
_STEM_CHART_TITLE_ONLY_RE = re.compile(
    r"(?:结构图|趋势图|统计图|分布图|柱状图|折线图|饼状?图|统计表)\s*\n"
)
_ZILIAO_OPT_CHART_VAL_RE = re.compile(r"^(?:见?图?[A-D]|[A-D])$")
_ZILIAO_QUESTION_TREND_RE = re.compile(
    r"(?:以下|下列)(?:折线|柱状|饼状?|条形|趋势)图(?:最能|能准确)?反映|下图(?:最能|能准确)?反映"
)
_STEM_REFS_TABLE_OR_CHART = re.compile(
    r"(?:表[一二三123]中|表格中|上表中|下表中|统计表中|统计图中|柱状图中|折线图中|从上图|从下图|根据下图|根据上图)"
)
_STEM_NEEDS_FIGURE_RE = re.compile(
    r"(?:如图所示|如下图所示|如右图|如左图|如图[，,：:为是]|"
    r"右图为|右图是|右图中|左图为|左图是|左图中|"
    r"下图为|下图是|下图中|下图所示|下图反映|"
    r"见下图|见上图|见右图|见左图|见图\s*[1234一二三四]|"
    r"示意图如下|示意图如下所示|微观示意图如下|题干与选项见图)"
)
_STEM_NEEDS_TABLE_RE = re.compile(r"(?:如下表|下表为|下表是|下表中|下表所示|见下表|如表所示)")
_INLINE_FIG_DESC_RE = re.compile(r"【图[：:]")
_TUXING_MISSING_FIG_STEM_RE = re.compile(
    r"(?:空缺图形|问号处|填入问号|左图|右图|下图|上图|上面图形|下面四个图形|六个图形)"
)
_TUXING_PROMPT_RE = re.compile(
    r"(?:从所给的四个选项中|下面四个图形中|填入问号处|呈现一定的规律性|平面拼合|由上[面边]的四个图形拼合|折叠而成|展开图|正视图|左视图|俯视图|选项中.*拼合|空缺图形)"
)
_EXPL_NEEDS_TEXT_MATERIAL = re.compile(
    r"(?:定位(?:文字)?材料第|定位材料[一二三四五1-5]|定位第[一二三四五]段|查找材料|根据材料(?:文字|内容))"
)
_STEM_REF_ONLY_PREFIX = re.compile(
    r"^\s*(?:以下信息(?:中)?[，,]?(?:能够|可)从(?:上述)?资料中推出|根据上述资料|能够从(?:上述)?资料中推出"
    r"|关于[^，。]{1,36}[，,](?:(?:以下信息(?:中)?)?(?:能够|可)从(?:上述)?资料中推出|下列说法))"
)
_TRUNCATED_GROWTH_BEFORE_Q = re.compile(r"分别(?:增长|下降)[^，。；\n]{1,12}[，,]\s*【问题】")
_NON_YEAR_NUM_RE = re.compile(
    r"(?<!\d)(?!19\d\d\s*年|20\d\d\s*年)\d+(?:\.\d+)?\s*"
    r"(?:%|％|亿立方米|万立方米|立方米|平方公里|万公顷|公顷|万亩|亩|亿千瓦时|万千瓦时|千瓦时|万千瓦|千瓦|"
    r"亿元|万元|亿吨|万吨|吨|亿人次|万人次|人次|万户|亿件|万件|万辆|亿辆|万株|万台|万套|万张|万个|万家|万项|万人|万名|"
    r"家|个|元|倍|个百分点|百分点)"
)
_ZILIAO_QUERY_SIGNAL_RE = re.compile(
    r"(?:[？?:：]|（\s*）|\(\s*\)|多少|最高|最低|最快|最慢|最大|最小|占比|比重|增长|减少|同比|环比|倍|平均|20\d\d年|19\d\d年|上述|表中|图中)"
)
_CHANGSHI_EXPL_RE = re.compile(
    r"本题考查(?:政治常识|法律常识|人文常识|科技常识|经济常识|地理国情|管理常识|管理学常识|时事政治|公文写作|马克思主义|新思想|毛中特|理论与政策)"
)
_MULTI_CHART_REF_RE = re.compile(
    r"(?:定位|查看|由)(?:材料)?(?:图2|表2|图二|表二|第二张表|第二个图|图3|表3|图三|表三)"
)
_HOLLOW_FORMULA_HOLE_RE = re.compile(
    r"(?:如图所示|如下图所示|见下图|见下表|下图中|如右图|如左图|菱形表示|如图[，,]|左侧|右侧|立体图形|展开图|长方体|正方体|三视图)"
    r"|(?:比率|概率|几率|增长率|出生率|死亡率|自然增长率|比重|比例|读数|温度|浓度|密度|电压|电流|电阻|增速|利润率|通过率|次品率|优品率|仰角|俯角|效率|速度|产量|收入|面积|体积|半径|直径|恩格尔系数)(?:分别)?(?:为|是|达|高于|低于|超过|不足|增加|减少|上升|下降|提高|降低)\s*[，。；、）)和与]"
    r"|(?:增长|下降|减少|增加|上升|提高|降低)了\s*[，。；、]"
    r"|(?:高于|低于|超过|不足|仅为|约有|比[^，。；\n]{1,10}(?:快|慢|多|少|高|低|长|短))\s*[，。；、]"
    r"|(?:^|[，、。\s])的(?:被调查者|化学品|学生|人|受访者|同学|职工|员工|果篮|货量|进货量|路程|画笔|小球|苹果)"
    r"|(?:总量的|剩余[^，。；\n]{0,6}的|总进货量的|甲处室的|外语成绩的|小明年龄的|乙堆的|甲堆的|画笔占|在[A-Z]{2}的处|分别为和|塑料有都)\s*[，。；、后高消]?"
    r"|有\d+人[，,]有\d+人"
    r"|(?:③|④)纬线"
    r"|，[，。]|（\s*，\s*）|传输了次|问的最小值|从点同时出发"
)
_DISPLACED_FIG_REF_RE = re.compile(
    r"(?:如图所示|如下图所示|如图[，,]|下图所示|下图为|见下图|见下表|下图中|如右图|如左图|左侧|右侧)"
)
_MULTI_FORMULA_HOLE_RE = re.compile(
    r"(?:分别(?:增长|下降|为|是)[，。；、和]|与之间|比上月增长和|同比分别增长和|方程式为[，。].*方程式为|反应式为[，。].*反应式为|，[，。]|（\s*，\s*）|；[，。])"
)


def _has_inline_text_table(text: str) -> bool:
    if "\t" in text:
        return True
    if text.count("|") >= 6:
        return True
    if "数据：" in text and text.count("：") >= 3:
        return True
    return False


def parse_images_list(image: Any, extra_imgs: Any = None) -> list[str]:
    """统一合并单图 `image` 与多图 `extra_imgs`（JSON 数组或列表），按序去重。"""
    out: list[str] = []
    seen: set[str] = set()

    def _add(val: Any) -> None:
        if not val:
            return
        if isinstance(val, list):
            for x in val:
                _add(x)
            return
        s = str(val).strip()
        if not s:
            return
        if s.startswith("["):
            try:
                parsed = json.loads(s)
                if isinstance(parsed, list):
                    _add(parsed)
                    return
            except Exception:
                pass
        if s not in seen:
            seen.add(s)
            out.append(s)

    _add(image)
    _add(extra_imgs)
    return out


def inspect_image_dimensions(path: str) -> tuple[int, int] | None:
    """无第三方依赖读取本地 PNG/JPG/GIF 像素宽高 (w, h)。"""
    if not path or not os.path.isfile(path):
        return None
    try:
        with open(path, "rb") as f:
            data = f.read(65536)
    except OSError:
        return None
    if len(data) >= 24 and data[:8] == b"\x89PNG\r\n\x1a\n":
        w, h = struct.unpack(">II", data[16:24])
        return (int(w), int(h))
    if len(data) >= 10 and data[:6] in (b"GIF87a", b"GIF89a"):
        w, h = struct.unpack("<HH", data[6:10])
        return (int(w), int(h))
    if len(data) >= 4 and data[:2] == b"\xff\xd8":
        i = 2
        while i + 9 < len(data):
            if data[i] != 0xFF:
                i += 1
                continue
            m = data[i + 1]
            if m in (0xC0, 0xC1, 0xC2):
                h, w = struct.unpack(">HH", data[i + 5 : i + 9])
                return (int(w), int(h))
            if m in (0xD8, 0xD9) or (0xD0 <= m <= 0xD7):
                i += 2
                continue
            seg = struct.unpack(">H", data[i + 2 : i + 4])[0]
            if seg < 2:
                break
            i += 2 + seg
    return None


def is_multi_chart_suspect(
    module: str | None,
    image: str | None,
    explanation: str | None,
    extra_imgs: Any = None,
) -> bool:
    """仅存 1 张图的资料题但解析引用图2/表2等次级图表；已有 ≥2 张图时不触发。"""
    if (module or "").strip() != "ziliao":
        return False
    imgs = parse_images_list(image, extra_imgs)
    if len(imgs) != 1:
        return False
    return bool(_MULTI_CHART_REF_RE.search(explanation or ""))


def missing_image_files(
    image: str | None,
    option_imgs: Any,
    qimg_dir: str | None,
    extra_imgs: Any = None,
) -> list[str]:
    """当提供 qimg_dir 时，校验 /qimg/ 本地配图文件真实存在。"""
    if not qimg_dir:
        return []
    paths: list[str] = []
    for p in parse_images_list(image, extra_imgs):
        if p.startswith("/qimg/"):
            paths.append(p)
    if option_imgs:
        parsed = option_imgs
        if isinstance(option_imgs, str):
            try:
                parsed = json.loads(option_imgs)
            except Exception:
                parsed = None
        if isinstance(parsed, dict):
            for v in parsed.values():
                if isinstance(v, str) and v.strip().startswith("/qimg/"):
                    paths.append(v.strip())
                elif isinstance(v, list):
                    for item in v:
                        if isinstance(item, str) and item.strip().startswith("/qimg/"):
                            paths.append(item.strip())
    missing: list[str] = []
    for p in paths:
        fn = p.split("/qimg/", 1)[1].lstrip("/")
        if not fn or not os.path.exists(os.path.join(qimg_dir, fn)):
            missing.append(p)
    return missing


def is_thin_formula_strip(
    image: str | None,
    qimg_dir: str | None,
    extra_imgs: Any = None,
    *,
    max_width: int = 400,
    max_height: int = 55,
) -> bool:
    """判断唯一主图是否为细长行内公式条（高度 ≤55px 且宽 <400px，非完整统计图表或宽条图推）。"""
    if not qimg_dir:
        return False
    imgs = parse_images_list(image, extra_imgs)
    if len(imgs) != 1 or not imgs[0].startswith("/qimg/"):
        return False
    fn = imgs[0].split("/qimg/", 1)[1].lstrip("/")
    dims = inspect_image_dimensions(os.path.join(qimg_dir, fn))
    if not dims:
        return False
    w, h = dims
    return 0 < w < max_width and 0 < h <= max_height


def is_tiny_image(
    image: str | None,
    qimg_dir: str | None,
    extra_imgs: Any = None,
) -> bool:
    """判断题目唯一主图是否为 ≤80×60px 的微缩行内公式/符号小图。"""
    if not qimg_dir:
        return False
    imgs = parse_images_list(image, extra_imgs)
    if len(imgs) != 1 or not imgs[0].startswith("/qimg/"):
        return False
    fn = imgs[0].split("/qimg/", 1)[1].lstrip("/")
    dims = inspect_image_dimensions(os.path.join(qimg_dir, fn))
    if not dims:
        return False
    w, h = dims
    return 0 < w <= 80 and 0 < h <= 60


def is_tiny_formula_stem_hole(
    module: str | None,
    question: str | None,
    image: str | None,
    qimg_dir: str | None,
    extra_imgs: Any = None,
    *,
    require_hole_signal: bool = False,
) -> bool:
    """R25：检测行内公式小图（≤80×60px 或宽条公式挤图/多空挖空）误存为题干主图。"""
    if not qimg_dir:
        return False
    imgs = parse_images_list(image, extra_imgs)
    if len(imgs) != 1 or not imgs[0].startswith("/qimg/"):
        return False
    fn = imgs[0].split("/qimg/", 1)[1].lstrip("/")
    dims = inspect_image_dimensions(os.path.join(qimg_dir, fn))
    if not dims:
        return False
    w, h = dims
    mod = (module or "").strip()
    q = (question or "").strip()

    # 1) 微缩公式图（≤80×60px）
    if 0 < w <= 80 and 0 < h <= 60:
        if mod in ("ziliao", "shuliang") and not require_hole_signal:
            return True
        return bool(_HOLLOW_FORMULA_HOLE_RE.search(q))

    # 2) 细长公式条（高 ≤55px 且宽 <360px）：保留单公式定义/单化学方程式，仅拦截挤掉配图、数量/资料 formula-*.png 及多空挖空
    if 0 < w < 360 and 0 < h <= 55:
        if _DISPLACED_FIG_REF_RE.search(q):
            return True
        if fn.startswith("formula-") and mod in ("shuliang", "ziliao"):
            return True
        if _MULTI_FORMULA_HOLE_RE.search(q):
            return True
    return False


def is_missing_required_figure(
    module: str | None,
    submodule: str | None,
    question: str | None,
    options: Any,
    image: str | None,
    *,
    option_imgs: Any = None,
    extra_imgs: Any = None,
    qimg_dir: str | None = None,
) -> str | None:
    """全模块缺失必配图/表检测（需在剥离粘连无关材料前缀之后调用，防止误杀可恢复好题）。"""
    has_img = bool(parse_images_list(image, extra_imgs))
    if has_img and qimg_dir and is_thin_formula_strip(image, qimg_dir, extra_imgs=extra_imgs):
        has_img = False
    if has_img:
        return None
    q = (question or "").strip()
    if not q or _INLINE_FIG_DESC_RE.search(q):
        return None

    has_oimg = False
    if option_imgs:
        parsed = option_imgs
        if isinstance(option_imgs, str):
            try:
                parsed = json.loads(option_imgs)
            except Exception:
                parsed = None
        if isinstance(parsed, dict):
            has_oimg = any(bool(v) for v in parsed.values())

    if _STEM_NEEDS_FIGURE_RE.search(q):
        return "missing_figure"

    if _STEM_NEEDS_TABLE_RE.search(q) and not _has_inline_text_table(q):
        return "missing_table"

    mod = (module or "").strip()
    sub = (submodule or "").strip()
    if mod == "panduan" and sub == "图形推理" and not has_oimg:
        opts = _parse_options_dict(options)
        if _TUXING_MISSING_FIG_STEM_RE.search(q) or any(
            ("上图第" in v or "见图" in v) for v in opts.values()
        ):
            return "tuxing_missing_image"

    return None


def is_ziliao_missing_material(
    module: str | None,
    question: str | None,
    image: str | None,
    explanation: str | None,
    *,
    qimg_dir: str | None = None,
    extra_imgs: Any = None,
    options: Any = None,
) -> str | None:
    """检测资料分析（及错分进数量的资料题）是否缺失必需图表或文字材料。

    - 当提供 qimg_dir 且唯一配图只是高度 ≤55px 的行内公式细长条时，绝不将其误认为统计图表。
    - 当资料分析仅存 1 张图，但该图仅为 A/B/C/D 选项图或小题趋势示意图导致原统计图表缺失时，亦拦截。
    """
    imgs = parse_images_list(image, extra_imgs)
    has_img = bool(imgs)
    if has_img and qimg_dir and is_thin_formula_strip(image, qimg_dir, extra_imgs=extra_imgs):
        has_img = False
    q = (question or "").strip()
    e = (explanation or "").strip()
    mod = (module or "").strip()

    if has_img:
        if mod == "ziliao" and len(imgs) == 1 and not _has_inline_text_table(q) and not _CHANGSHI_EXPL_RE.search(e):
            img_h: int | None = None
            if qimg_dir and imgs[0].startswith("/qimg/"):
                fn = imgs[0].split("/qimg/", 1)[1].lstrip("/")
                dims = inspect_image_dimensions(os.path.join(qimg_dir, fn))
                if dims:
                    img_h = dims[1]
            n_metrics = len(_NON_YEAR_NUM_RE.findall(q))
            # 1) 唯一图片仅为 A/B/C/D 选项图（如 4 个饼图选项），且题干无数据材料
            opts = _parse_options_dict(options)
            if (
                len(opts) == 4
                and all(_ZILIAO_OPT_CHART_VAL_RE.match(v.strip()) for v in opts.values())
                and n_metrics < 2
                and len(q) < 150
                and (img_h is None or img_h < 500)
            ):
                return "ziliao_option_chart_only"
            # 2) 唯一图片仅为小题趋势示意图（高 <350px），原统计图/统计表丢失
            if (
                _ZILIAO_QUESTION_TREND_RE.search(q)
                and _EXPL_NEEDS_TABLE_OR_CHART.search(e)
                and (img_h is None or img_h < 350)
            ):
                return "ziliao_question_chart_only"
        return None

    if mod == "shuliang":
        is_mat_lead = q.startswith(("(材料", "（材料"))
        if (len(q) < 150 or is_mat_lead) and _EXPL_NEEDS_TABLE_OR_CHART.search(e) and not _has_inline_text_table(q):
            return "shuliang_missing_chart"
        return None

    if mod != "ziliao":
        return None

    if _CHANGSHI_EXPL_RE.search(e):
        return None

    if _TRUNCATED_GROWTH_BEFORE_Q.search(q):
        return "ziliao_missing_text_material"

    if _EXPL_NEEDS_TABLE_OR_CHART.search(e) and not _has_inline_text_table(q):
        return "ziliao_missing_table_or_chart"

    if len(q) < 120 and _STEM_REFS_TABLE_OR_CHART.search(q) and not _has_inline_text_table(q):
        return "ziliao_missing_table_or_chart"

    if _STEM_REF_ONLY_PREFIX.search(q):
        return "ziliao_missing_text_material"

    n_metrics = len(_NON_YEAR_NUM_RE.findall(q))

    if n_metrics < 2 and _STEM_CHART_TITLE_ONLY_RE.search(q) and not _has_inline_text_table(q):
        return "ziliao_missing_table_or_chart"

    if len(q) < 120 and n_metrics < 2 and _EXPL_NEEDS_TEXT_MATERIAL.search(e):
        return "ziliao_missing_text_material"

    if len(q) < 90 and n_metrics < 2 and _ZILIAO_QUERY_SIGNAL_RE.search(q):
        return "ziliao_missing_text_material"

    return None
