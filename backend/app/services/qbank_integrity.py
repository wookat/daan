"""共享题库入库规范化与质量门禁核心引擎（Single Source of Truth）。

供以下全部链路共用，杜绝重复规则与局部补丁：
- API 批次入库门禁：`app/services/content_gate.py`
- DB 种子与导入层：`app/db/seed.py`
- 题库合批脚本：`scripts/merge_bank.py`
- 真题仓库导入脚本：`backend/scripts/xt_zhenti_apply.py`
- 管理台治理巡检：`app/db/admin.py`（`governance_scan`）
- 存量全库审计清洗 CLI：`backend/scripts/audit_and_clean_qbank.py`
"""

from __future__ import annotations

import html
import json
import os
import re
import struct
from typing import Any

from app.services import quality
from app.services import taxonomy

VALID_MODULES = frozenset({"ziliao", "shuliang", "yanyu", "panduan", "changshi"})

# ---------------------------------------------------------------------------
# 1. R14：题干关键百分数 / 增长率数值丢失检测
# ---------------------------------------------------------------------------

_MISSING_PCT_PATTERNS = [
    # 逗号/分号/冒号后紧跟 同比/环比/比上年 + 增长/下降 + 标点或括号（缺数值）
    # 排除“304种产品产量同比增长。”、“财政科技支出比上年下降。”这类无前置逗号的定性概述句
    re.compile(
        r"[，,；;：:]\s*(?:同比|环比|比上年(?:同期)?|较上年(?:同期)?|比上年末|比上月|较上月|较去年(?:同期)?|比\d{4}年|较\d{4}年)"
        r"(?:实际|名义)?(?:增长|下降|上涨|下跌|上升|减少|提高|降低)(?:约|了)?\s*[，。；、）)（(]"
    ),
    # “同比实际增长（以下...）” / “环比名义下降，” 这类明确带“实际/名义”的定量表述缺数值
    re.compile(
        r"(?:同比|环比)(?:实际|名义)(?:增长|下降|上涨|下跌)(?:约|了)?\s*[，。；、）)（(]"
    ),
    # 句中紧跟逗号/分号/顿号的 同比/环比增长下降（如“招聘需求人数环比下降，求职申请”）
    re.compile(
        r"(?:同比|环比|比上年(?:同期)?|较上年(?:同期)?|比上年末|比上月|较上月|较去年(?:同期)?)"
        r"(?:增长|下降|上涨|下跌|上升|减少)(?:约|了)?\s*[，；、]"
    ),
    # 金额/数量单位后紧跟 增长/下降 + 标点（如 "8538元，增长，扣除价格因素"）
    re.compile(
        r"(?:亿元|万元|万吨|亿吨|万人次|万户|亿件|万件|万辆|亿辆|元|千瓦时|立方米|万场|万场次|万次)"
        r"[，,](?:实际|名义)?(?:增长|下降|上涨|下跌|上升|减少)(?:约|了)?\s*[，。；、）)]"
    ),
    # 依次增长、。 / 分别比2010年增长、，
    re.compile(
        r"(?:依次|分别)(?:比\d{4}年|比上年(?:同期)?)?(?:增长|下降|上涨|下跌)(?:了|约)?[、，。；]"
    ),
    # 调查占比数字丢失（如 "调查结果显示：的受访市民表示效果明显，的表示效果一般"）
    re.compile(
        r"[：:，,]\s*的(?:受访|市民|学生|群众|网友|企业|人|表示|认为|选择|支持|反对|男性|女性|老年|青年|农村|城镇|用户|消费者)"
    ),
    # 占...的； / 占比为， / 比重为， / 在...中占，
    re.compile(
        r"占(?:全部|总|全球|全国|该|全省|全市)?[^，。；\n]{0,14}(?:比重|比例|份额|GDP|总人口|贸易总额|总量|总数|收入|支出|产量|销量|金额|申诉量)?(?:为|达|约为|的)\s*[，。；、）)]"
    ),
    re.compile(r"在[^，。；\n]{1,16}中占\s*[，。；、]"),
    # 概率为。 / 反之为。 / 计算方法是：。
    re.compile(
        r"(?:概率为|反之为|计算方法是[：:]|计算公式(?:为|是)[：:]|比重为|占比为|增长率为|同比增速为|扣除价格因素[，,]实际(?:增长|下降))\s*[，。；、）)]"
    ),
    # 数学/行程/工程题中“速度提高，/效率降低，”丢失百分数或分数
    re.compile(
        r"(?:速度|效率|产量|价格|销量|收入|成本)(?:提高|降低|上涨|下跌)(?:了)?\s*[，。；、]"
    ),
]


def is_missing_pct_in_stem(question: str | None) -> bool:
    """检测题干/材料中是否存在导入丢失百分数或关键数值的痕迹。"""
    if not question:
        return False
    text = str(question)
    for pat in _MISSING_PCT_PATTERNS:
        if pat.search(text):
            return True
    return False


_MISSING_PCT_OPTION_RE = re.compile(
    r"(?:的|了|约|超过|低于|高于|大于|小于|达|占|增长|下降|上升|提高|降低)\s*"
    r"(?:以上|以下|以内|不到|左右|个百分点)(?:$|[，。；、）)])"
)


def is_missing_pct_in_options(module: str | None, options: Any) -> bool:
    """检测资料分析/数量关系选项中丢失百分数或关键数值的痕迹（如“占总磷的以下”“增长了不到”）。"""
    if (module or "").strip() not in ("ziliao", "shuliang"):
        return False
    opts = _parse_options_dict(options)
    if not opts:
        return False
    return any(bool(_MISSING_PCT_OPTION_RE.search(v)) for v in opts.values())


# ---------------------------------------------------------------------------
# 2. R15：资料分析 / 数量缺图缺表缺材料检测 & 配图文件存在校验
# ---------------------------------------------------------------------------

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
    r"^\s*(?:以下信息[，,]?可从资料中推出|根据上述资料|能够从(?:上述)?资料中推出|关于[^，。]{1,24}[，,](?:能够从上述资料中推出|下列说法))"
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
_MULTI_CHART_REF_RE = re.compile(r"(?:定位|查看|由)(?:材料)?(?:图2|表2|图二|表二|第二张表|第二个图|图3|表3|图三|表三)")


def _has_inline_text_table(text: str) -> bool:
    if "\t" in text:
        return True
    if text.count("|") >= 6:
        return True
    if "数据：" in text and text.count("：") >= 3:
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


# ---------------------------------------------------------------------------
# 2b. R27：HTML 实体清理、上题答案尾句泄漏剥离、题干内嵌选项剥离 & R30 去重键
# ---------------------------------------------------------------------------

_HTML_ENTITY_RE = re.compile(r"&(?:lt|gt|amp|quot|nbsp|#\d+|#x[0-9a-fA-F]+);")
_PREV_ANS_LEAK_HEAD_RE = re.compile(
    r"^[^\n]{0,160}?(?:因此[，,]?\s*(?:本题)?(?:正确)?答案为\s*[A-D](?:\s*选项)?|故(?:本题)?选\s*[A-D](?:\s*选项)?|所以(?:本题)?(?:正确)?答案为\s*[A-D](?:\s*选项)?|本题(?:正确)?答案为\s*[A-D](?:\s*选项)?)\s*[。\.，,、；;：:\s]+"
)
_EXPLANATION_HEAD_RE = re.compile(r"^(?:【?(?:解法|方法|解析|思路)[一二三四五1-5]】?[：:\s]*|拓展[：:\s])")
_EMBEDDED_OPTS_TAIL_RE = re.compile(
    r"\s+A[.、．]\s*(.+?)\s+B[.、．]\s*(.+?)\s+C[.、．]\s*(.+?)\s+D[.、．]\s*(.+?)\s*$"
)
_DEDUPE_LEAD_NOISE_RE = re.compile(
    r"^(?:[（(](?:19|20)\d{2}[^）)]{0,28}[）)]\s*|\(材料\s*\d+\)\s*|（材料\s*\d+）\s*|材料\s*[①②③④⑤1-9]?\s*|\d+[.、．]\s*)+"
)
_DEDUPE_NON_WORD_RE = re.compile(r"[^\u4e00-\u9fffA-Za-z0-9]+")
_TRIVIAL_OPT_RE = re.compile(r"^(?:见?图?[A-D]|[A-D]|[①②③④⑤⑥，,、]+)$")
_FIGURE_STEM_RE = re.compile(r"(?:下图|如图|左图|右图|见图|上面图形|六个图形|立体图形|图形|左边|右边|左侧|右侧|折叠而成|展开图|俯视图|左视图|主视图|正视图)")

_STRICT_FINAL_ANS_RE = re.compile(
    r"(?:故(?:本题)?正确答案为|因此[，,]?\s*(?:本题)?选择|故(?:本题)?选|所以(?:本题)?选择|因此[，,]?\s*本题答案为|本题(?:正确)?答案为)\s*[：:]?\s*[（(]?\s*([A-Da-d])\s*[）)]?(?:\s*(?:项|选项))?(?![A-Za-z])"
)
_STRICT_MULTI_FINAL_ANS_RE = re.compile(
    r"(?:故(?:本题)?正确答案为|本题(?:正确)?答案为|因此[，,]?\s*(?:本题)?(?:正确)?答案为)\s*[：:]?\s*([A-D]{2,4})(?![A-Za-z])"
)
_STRICT_OPT_DANGXUAN_RE = re.compile(
    r"(?:^|[。；！？\n])\s*([A-D])\s*项"
    r"(?!\s*[和及、])"
    r"(?:(?![A-D]\s*项)[^。！？\n]){0,220}?[，,；]当选(?=[。；！？\n\s【]|$)"
)
_DISPUTED_EXPL_RE = re.compile(
    r"(?:解析二|思路二|方法二|解法二|争议题|粉笔倾向|粉笔建议|两种规律|二种解法|存在歧义|在[^\n，。]{1,8}卷中此题|按此思路答案|本题不严谨|若理解为)"
)


def strict_answer_conflict(row: dict) -> str | None:
    """高置信度标准答案冲突检测（专用于自动隔离，零误杀选非题与争议题）。

    仅检查原始 explanation（不看 hs_explanation 中的反例/提醒句），
    支持三类高置信冲突：
    1) 单选答案却在解析终局明确给出多选答案（如 ans=A 但解析写 `故正确答案为 ABD`）；
    2) 解析终局结论句（`故正确答案为 X` / `因此，选择 X 选项` 等）与标准答案不一致；
    3) 无终局结论句时，唯一明确以 `X项...，当选` 收束的选项与标准答案不一致且标准答案未被认可。
    """
    ans = (row.get("answer") or "").strip().upper()
    if len(ans) != 1 or ans not in "ABCD":
        return None
    expl = (row.get("explanation") or "").strip()
    if not expl or _DISPUTED_EXPL_RE.search(expl):
        return None

    m_multi = _STRICT_MULTI_FINAL_ANS_RE.search(expl)
    if m_multi:
        return m_multi.group(1).upper()

    matches = [m.group(1).upper() for m in _STRICT_FINAL_ANS_RE.finditer(expl)]
    if matches:
        if ans in matches:
            return None
        return matches[-1]

    dx = {m.group(1).upper() for m in _STRICT_OPT_DANGXUAN_RE.finditer(expl)}
    if len(dx) == 1:
        pick = next(iter(dx))
        if pick != ans:
            if re.search(rf"(?:正确答案为|答案为|故选|应选|选择)\s*[（(]?\s*{ans}(?![A-Za-z])", expl):
                return None
            if re.search(rf"(?:^|[。；！？\n])\s*{ans}\s*项(?:(?![A-D]\s*项)[^。！？\n]){{0,240}}?当选", expl):
                return None
            return pick
    return None


# ---------------------------------------------------------------------------
# 2c. R31：孤立母材料缺失（言语篇章阅读 / 判断推理一拖五） & R32：合成类比解析选项脱节
# ---------------------------------------------------------------------------

_YANYU_ORPHAN_REF_RE = re.compile(
    r"(?:上文|文中|第\s*[1-9一二三四五]\s*段|这篇文章|本篇文章|短文|以上文字|原文中独立的一段)"
)
_PANDUAN_SELF_CONTAINED_RE = re.compile(
    r"(?:（\s*1\s*）|\(\s*1\s*\)|①|已知|说的是真话|说的是假话|只有一[个人]|只有两[个人]?|只有一个|由此可以推出|据此可以推出)"
)
_PANDUAN_EXPL_MULTI_COND_RE = re.compile(
    r"(?:第一步[：:，,]\s*(?:分析|整理)题干条件)"
    r"|(?:第一步[：:，,][\s\S]{0,60}(?:条件\s*[（(][1-4][）)]|（1）[^。]{2,60}（2）|\(1\)[^。]{2,60}\(2\)))"
)


def is_missing_parent_material(
    module: str | None,
    submodule: str | None,
    question: str | None,
    explanation: str | None,
) -> str | None:
    """R31：检测言语篇章阅读与判断推理一拖五缺失公共母材料的孤立子题。"""
    mod = (module or "").strip()
    sub = (submodule or "").strip()
    q = (question or "").strip()
    e = (explanation or "").strip()
    if not q:
        return None

    if mod == "yanyu" and len(q) < 75 and _YANYU_ORPHAN_REF_RE.search(q):
        return "yanyu_orphan_passage"

    if mod == "panduan" and sub in ("逻辑判断", "分析推理", "") and len(q) < 100:
        q_body = q[:-1] if q.endswith(("：", ":")) else q
        q_trim = q.rstrip("。？！?：: ")
        # 排除含独立前提句（句号分句）、多逗号陈述条件（如“老鼠在猫的左边，狗在老鼠右边...”）、人物对话或自带条件的完整独立题
        if "。" in q_trim:
            return None
        if q.count("，") + q.count(",") >= 4 and not any(k in q for k in ("如果", "上述", "以上")):
            return None
        if (
            not _PANDUAN_SELF_CONTAINED_RE.search(q)
            and "：" not in q_body
            and ":" not in q_body
            and _PANDUAN_EXPL_MULTI_COND_RE.search(e)
        ):
            return "panduan_orphan_material"

    return None


_LEIBI_DISTRACTOR_TRIPLE_RE = re.compile(
    r"[。；，,\s]([\u4e00-\u9fff]{1,8})、([\u4e00-\u9fff]{1,8})、([\u4e00-\u9fff]{1,8})均"
)
_LEIBI_META_TERMS = frozenset({
    "主谓", "动宾", "偏正", "并列", "种属", "组成", "交叉", "全同", "对应",
    "近义", "反义", "因果", "条件", "时间", "空间", "材料", "功能", "属性",
    "必然", "或然", "形容词", "名词", "动词", "成语", "主语", "谓语", "宾语",
    "贬义", "褒义", "中性", "具体", "抽象", "实体", "概念",
})


def _term_hits_text(term: str, text: str) -> bool:
    if not term or not text:
        return False
    if term in text:
        return True
    if len(term) >= 2:
        for i in range(len(term) - 1):
            if term[i : i + 2] in text:
                return True
    return False


def is_synthetic_leibi_expl_mismatch(
    module: str | None,
    submodule: str | None,
    question: str | None,
    options: Any,
    explanation: str | None,
) -> bool:
    """R32：检测合成类比推理题改写选项后未同步更新解析（解析点名的三项干扰词在题干与选项中均不存在）。"""
    if (module or "").strip() != "panduan":
        return False
    sub = (submodule or "").strip()
    q = (question or "").strip()
    if sub != "类比推理" and "与题干逻辑关系最为相似" not in q:
        return False
    if "与题干逻辑关系最为相似" not in q:
        return False
    e = (explanation or "").strip()
    if not e:
        return False
    m = _LEIBI_DISTRACTOR_TRIPLE_RE.search(e)
    if not m:
        return False
    terms = [m.group(1), m.group(2), m.group(3)]
    if any(t in _LEIBI_META_TERMS for t in terms):
        return False
    opts = _parse_options_dict(options)
    if len(opts) < 3:
        return False
    haystack = q + " " + " ".join(opts.values())
    return not any(_term_hits_text(t, haystack) for t in terms)


def unescape_html_entities(text: str | None) -> str:
    if not text or "&" not in text:
        return text or ""
    if not _HTML_ENTITY_RE.search(text):
        return text
    return html.unescape(text).replace("\xa0", " ")


def strip_prev_answer_leak(question: str | None) -> str:
    """剥离上一题解析尾句泄漏到本题开头的残留（支持连续多解法尾句，如 `解析一...因此，本题答案为A。解析二...因此，本题答案为A。 <真实题干>`）。"""
    orig = question or ""
    q = orig.strip()
    if not q:
        return orig
    cur = q
    stripped_any = False
    for _ in range(3):
        m = _PREV_ANS_LEAK_HEAD_RE.match(cur)
        if not m:
            break
        nxt = cur[m.end() :].strip()
        if not nxt:
            break
        cur = nxt
        stripped_any = True
    if not stripped_any:
        return orig
    # 防误伤正常题干（如“正确答案为D项的题目有多少道”），且剥离后不得仍是残缺解析块（解法二/方法二）
    if len(cur) < 10 or cur[0] in "的是有中为":
        return orig
    if _EXPLANATION_HEAD_RE.match(cur) or _PREV_ANS_LEAK_HEAD_RE.search(cur[:200]):
        return orig
    if "答 案 ：" in cur or "【 解 析 】" in cur:
        return orig
    return cur


def strip_embedded_options_in_stem(question: str | None, options: Any) -> str:
    """当题干末尾把与 options 完全重复的 `A、... B、... C、... D、...` 拼进题干时安全剥离。"""
    orig = question or ""
    q = orig.strip()
    if not q:
        return orig
    opts = _parse_options_dict(options)
    if not all(k in opts for k in ("A", "B", "C", "D")):
        return orig
    m = _EMBEDDED_OPTS_TAIL_RE.search(q)
    if not m:
        return orig
    head = q[: m.start()].strip()
    if len(head) < 4:
        return orig
    matched = 0
    for idx, k in enumerate(("A", "B", "C", "D"), start=1):
        a = _DEDUPE_NON_WORD_RE.sub("", m.group(idx))
        b = _DEDUPE_NON_WORD_RE.sub("", opts[k])
        if a and b and (a == b or a in b or b in a):
            matched += 1
    return head if matched >= 3 else orig


def normalized_dedupe_key(
    question: str | None,
    options: Any = None,
    *,
    image: str | None = None,
    option_imgs: Any = None,
    submodule: str | None = None,
) -> str:
    """R30：全库统一的近似重复题规范化指纹（始终纳入选项指纹，绝不误并不同配图/不同选项题目）。"""
    q = _DEDUPE_LEAD_NOISE_RE.sub("", (question or "").strip())
    q_norm = _DEDUPE_NON_WORD_RE.sub("", q).lower()
    if len(q_norm) < 15:
        return ""

    opts = _parse_options_dict(options)
    opt_vals = [str(v).strip() for v in opts.values() if str(v).strip()]
    opt_sig = "|".join(sorted(_DEDUPE_NON_WORD_RE.sub("", v).lower() for v in opt_vals))

    has_img = bool((image and str(image).strip()) or option_imgs)
    if has_img:
        is_trivial_opts = (
            not opt_vals
            or all(_TRIVIAL_OPT_RE.match(v) or len(v) <= 2 for v in opt_vals)
            or (submodule or "").strip() == "图形推理"
        )
        # 图形推理 / 依赖图示的题目：仅当题干、选项、图片路径全部一致时才视为重复，绝不跨图误并
        if is_trivial_opts or _FIGURE_STEM_RE.search(q):
            img_sig = f"{str(image or '').strip()}::{str(option_imgs or '').strip()}"
            return f"{q_norm}##{opt_sig}##IMG:{img_sig}"

    return f"{q_norm}##{opt_sig}" if opt_sig else q_norm


# ---------------------------------------------------------------------------
# 3. 言语逻辑填空单空格缺横线自动补全
# ---------------------------------------------------------------------------

_FILL_PROMPT_TAIL_RE = re.compile(
    r"(?:依次)?填入[画划]?(?:横线|划线)部分最恰当的一项是[：:]?\s*(?:（\s*）|\(\s*\))?\s*$"
)
_EXISTING_BLANK_RE = re.compile(r"_{2,}|＿{2,}|[（(]\s*[)）]|【\s*】|\[\s*\]")
_SINGLE_FULLWIDTH_UNDER_RE = re.compile(r"(?<!＿)＿(?!＿)")
_MULTI_SPACE_GAP_RE = re.compile(
    r"(?<=[\u4e00-\u9fff，,；;：:、“”\"'‘’])[ \u3000]{2,}(?=[\u4e00-\u9fff，,。；;：:、”\"'’])"
)
# 匹配正文内汉字/中文标点之间的单/多空格，排除句末标点后紧接序号（如 “。 ②”）
_FILL_GAP_RE = re.compile(
    r"(?<=[\u4e00-\u9fff，,；;：:、“”\"'‘’])[ \u3000]+(?=[\u4e00-\u9fff，,。；;：:、”\"'’])"
)
_YEAR_PREFIX_RE = re.compile(r"^(?:[（(][^）)]{1,28}[）)]\s*)+")
_OPT_SPLIT_RE = re.compile(r"[\s、/]+")


def _parse_options_dict(options: Any) -> dict[str, str]:
    if isinstance(options, dict):
        return {str(k).strip().upper(): str(v) for k, v in options.items() if v is not None}
    if isinstance(options, str) and options.strip():
        try:
            d = json.loads(options)
            if isinstance(d, dict):
                return {str(k).strip().upper(): str(v) for k, v in d.items() if v is not None}
        except Exception:
            return {}
    return {}


def normalize_logic_fill_blanks(
    module: str | None,
    submodule: str | None,
    question: str | None,
    options: Any,
) -> str:
    """将言语逻辑填空导入时丢失横线的空格/全角单下划线安全还原为 `________`。"""
    q = question or ""
    if not q or (module or "").strip() != "yanyu":
        return q
    sub = (submodule or "").strip()
    is_fill = sub == "逻辑填空" or bool(_FILL_PROMPT_TAIL_RE.search(q))
    if not is_fill:
        return q

    m_tail = _FILL_PROMPT_TAIL_RE.search(q)
    body = q[: m_tail.start()] if m_tail else q
    tail = q[m_tail.start() :] if m_tail else ""

    # 1) 全角单下划线 ＿ → ________（如 #234888）
    if _SINGLE_FULLWIDTH_UNDER_RE.search(body) and not _EXISTING_BLANK_RE.search(body):
        return _SINGLE_FULLWIDTH_UNDER_RE.sub("________", body) + tail

    # 仅检查真正的空位标记（不因题头年份括号 `(2016国考)` 放弃修复！）
    if _EXISTING_BLANK_RE.search(body):
        return q

    opts = _parse_options_dict(options)
    if len(opts) < 3:
        return q
    counts = [len([w for w in _OPT_SPLIT_RE.split(v.strip()) if w]) for v in opts.values() if v.strip()]
    if len(counts) < 3:
        return q
    expected = max(set(counts), key=counts.count)
    if counts.count(expected) < 3 or not (1 <= expected <= 5):
        return q

    # 忽略题头年份/出处括号内与紧随其后的空格
    m_yr = _YEAR_PREFIX_RE.match(body)
    scan_start = m_yr.end() if m_yr else 0

    def _collect_gaps(regex: re.Pattern) -> list[re.Match]:
        cands: list[re.Match] = []
        for m in regex.finditer(body, scan_start):
            nxt = body[m.end() : m.end() + 1]
            if nxt in "①②③④⑤⑥⑦⑧⑨⑩":
                continue
            if body[m.end() :].startswith(("依次填入", "填入")):
                continue
            cands.append(m)
        return cands

    # 优先匹配明确的多空格空位（>=2 空格），若精确等于选项词数则优先还原；否则回退单空格精确匹配
    candidates = _collect_gaps(_MULTI_SPACE_GAP_RE)
    if len(candidates) != expected:
        candidates = _collect_gaps(_FILL_GAP_RE)
    if len(candidates) != expected:
        return q

    out_parts: list[str] = []
    pos = 0
    for m in candidates:
        out_parts.append(body[pos : m.start()])
        out_parts.append("________")
        pos = m.end()
    out_parts.append(body[pos:])
    return "".join(out_parts) + tail


# ---------------------------------------------------------------------------
# 4. 全五模块对称纠偏 + 无关前缀剥离 + 错拼检测（R16）
# ---------------------------------------------------------------------------

_KAODIAN_MAP: dict[str, tuple[str, str]] = {
    # 判断推理 - 定义判断
    "常规问法": ("panduan", "定义判断"),
    "主客体": ("panduan", "定义判断"),
    "拆词": ("panduan", "定义判断"),
    "故事类": ("panduan", "定义判断"),
    "多定义": ("panduan", "定义判断"),
    "单定义": ("panduan", "定义判断"),
    "方式目的": ("panduan", "定义判断"),
    "原因结果": ("panduan", "定义判断"),
    "条件结果": ("panduan", "定义判断"),
    "同构选项": ("panduan", "定义判断"),
    "列举排除": ("panduan", "定义判断"),
    "定义判断": ("panduan", "定义判断"),
    # 判断推理 - 逻辑判断
    "搭桥": ("panduan", "逻辑判断"),
    "常规翻译": ("panduan", "逻辑判断"),
    "组合排列-材料": ("panduan", "逻辑判断"),
    "组合排列": ("panduan", "逻辑判断"),
    "日常结论": ("panduan", "逻辑判断"),
    "必要条件": ("panduan", "逻辑判断"),
    "拆桥": ("panduan", "逻辑判断"),
    "从确定信息开始推": ("panduan", "逻辑判断"),
    "从最大信息开始推": ("panduan", "逻辑判断"),
    "原因解释": ("panduan", "逻辑判断"),
    "假设": ("panduan", "逻辑判断"),
    "只有一真/一假": ("panduan", "逻辑判断"),
    "两真两假": ("panduan", "逻辑判断"),
    "推理形式": ("panduan", "逻辑判断"),
    "框架题": ("panduan", "逻辑判断"),
    "代入法": ("panduan", "逻辑判断"),
    "集合推理": ("panduan", "逻辑判断"),
    "因果倒置": ("panduan", "逻辑判断"),
    "他因削弱": ("panduan", "逻辑判断"),
    "否定论点": ("panduan", "逻辑判断"),
    "直接否定论点": ("panduan", "逻辑判断"),
    "削弱论据": ("panduan", "逻辑判断"),
    "补充论据": ("panduan", "逻辑判断"),
    "对比实验": ("panduan", "逻辑判断"),
    "双观点": ("panduan", "逻辑判断"),
    "翻译推理": ("panduan", "逻辑判断"),
    "真假推理": ("panduan", "逻辑判断"),
    "平行结构": ("panduan", "逻辑判断"),
    "前提假设": ("panduan", "逻辑判断"),
    "加强论证": ("panduan", "逻辑判断"),
    "削弱论证": ("panduan", "逻辑判断"),
    "归因论证": ("panduan", "逻辑判断"),
    "逻辑错误": ("panduan", "逻辑判断"),
    # 判断推理 - 类比推理
    "语义关系-近义关系": ("panduan", "类比推理"),
    "语义关系-反义关系": ("panduan", "类比推理"),
    "语义关系-比喻象征义": ("panduan", "类比推理"),
    "语义-其他": ("panduan", "类比推理"),
    "拆分思维": ("panduan", "类比推理"),
    "语法关系": ("panduan", "类比推理"),
    "并列关系": ("panduan", "类比推理"),
    "包容关系": ("panduan", "类比推理"),
    "交叉关系": ("panduan", "类比推理"),
    "全同关系": ("panduan", "类比推理"),
    "种属关系": ("panduan", "类比推理"),
    "组成关系": ("panduan", "类比推理"),
    "对应关系": ("panduan", "类比推理"),
    "功能对应": ("panduan", "类比推理"),
    "材料对应": ("panduan", "类比推理"),
    "因果对应": ("panduan", "类比推理"),
    "时间顺承": ("panduan", "类比推理"),
    "属性对应": ("panduan", "类比推理"),
    "地点对应": ("panduan", "类比推理"),
    "职业对应": ("panduan", "类比推理"),
    "目的对应": ("panduan", "类比推理"),
    # 数量关系
    "相遇追及": ("shuliang", "行程问题"),
    "流水行船": ("shuliang", "行程问题"),
    "火车过桥": ("shuliang", "行程问题"),
    "环形追及": ("shuliang", "行程问题"),
    "比例行程": ("shuliang", "行程问题"),
    "平均速度": ("shuliang", "行程问题"),
    "行程问题": ("shuliang", "行程问题"),
    "三集合": ("shuliang", "容斥原理"),
    "两集合": ("shuliang", "容斥原理"),
    "容斥原理": ("shuliang", "容斥原理"),
    "给完工时间型": ("shuliang", "工程问题"),
    "给效率比例型": ("shuliang", "工程问题"),
    "给具体单位型": ("shuliang", "工程问题"),
    "工程问题": ("shuliang", "工程问题"),
    "最不利构造": ("shuliang", "最值问题"),
    "数列构造": ("shuliang", "最值问题"),
    "多集合反向构造": ("shuliang", "最值问题"),
    "最值问题": ("shuliang", "最值问题"),
    "相邻问题": ("shuliang", "排列组合与概率"),
    "不相邻问题": ("shuliang", "排列组合与概率"),
    "捆绑法": ("shuliang", "排列组合与概率"),
    "插空法": ("shuliang", "排列组合与概率"),
    "隔板法": ("shuliang", "排列组合与概率"),
    "分类分步": ("shuliang", "排列组合与概率"),
    "古典概率": ("shuliang", "排列组合与概率"),
    "概率问题": ("shuliang", "排列组合与概率"),
    "排列组合": ("shuliang", "排列组合与概率"),
    "经济利润": ("shuliang", "经济利润"),
    "分段计费": ("shuliang", "经济利润"),
    "利润率折扣": ("shuliang", "经济利润"),
    "几何问题": ("shuliang", "几何问题"),
    "几何计算": ("shuliang", "几何问题"),
    "几何特性": ("shuliang", "几何问题"),
    "浓度问题": ("shuliang", "浓度问题"),
    "溶液问题": ("shuliang", "浓度问题"),
    "两溶液混合": ("shuliang", "浓度问题"),
    "年龄问题": ("shuliang", "年龄问题"),
    "星期日期": ("shuliang", "周期与日期"),
    "周期问题": ("shuliang", "周期与日期"),
    "方程法": ("shuliang", "计算问题"),
    "不定方程": ("shuliang", "计算问题"),
    "赋值法": ("shuliang", "计算问题"),
    "倍数特性": ("shuliang", "计算问题"),
    "牛吃草": ("shuliang", "计算问题"),
    "鸡兔同笼": ("shuliang", "计算问题"),
    "植树问题": ("shuliang", "植树与方阵"),
    "方阵问题": ("shuliang", "植树与方阵"),
    # 资料分析
    "综合分析": ("ziliao", "综合分析"),
    "综合资料": ("ziliao", "综合分析"),
    "比值计算": ("ziliao", "平均数与倍数"),
    "比值比较": ("ziliao", "平均数与倍数"),
    "现期平均数": ("ziliao", "平均数与倍数"),
    "基期平均数": ("ziliao", "平均数与倍数"),
    "两期平均数": ("ziliao", "平均数与倍数"),
    "现期倍数": ("ziliao", "平均数与倍数"),
    "基期倍数": ("ziliao", "平均数与倍数"),
    "直接找数": ("ziliao", "简单计算与读数"),
    "简单加减计算": ("ziliao", "简单计算与读数"),
    "排序类": ("ziliao", "简单计算与读数"),
    "现期计算": ("ziliao", "简单计算与读数"),
    "现期比重": ("ziliao", "比重"),
    "基期比重": ("ziliao", "比重"),
    "两期比重": ("ziliao", "比重"),
    "一般增长率": ("ziliao", "增长率"),
    "间隔增长率": ("ziliao", "增长率"),
    "混合增长率": ("ziliao", "增长率"),
    "年均增长率": ("ziliao", "增长率"),
    "增长率比较": ("ziliao", "增长率"),
    "增长量计算": ("ziliao", "增长量"),
    "增长量比较": ("ziliao", "增长量"),
    "年均增长量": ("ziliao", "增长量"),
    "基期计算": ("ziliao", "基期与现期"),
    "间隔基期": ("ziliao", "基期与现期"),
    "基期和差": ("ziliao", "基期与现期"),
    "基期比较": ("ziliao", "基期与现期"),
    "现期量计算": ("ziliao", "基期与现期"),
    # 言语理解
    "接语选择题": ("yanyu", "语句表达"),
    "语句排序": ("yanyu", "语句表达"),
    "语句填空": ("yanyu", "语句表达"),
    "主题词": ("yanyu", "中心理解"),
    "行文脉络": ("yanyu", "中心理解"),
    "转折关系": ("yanyu", "中心理解"),
    "因果关系": ("yanyu", "中心理解"),
    "词的辨析-搭配对象": ("yanyu", "逻辑填空"),
    "词的辨析-词义侧重": ("yanyu", "逻辑填空"),
    "实词填空": ("yanyu", "逻辑填空"),
    "成语辨析": ("yanyu", "逻辑填空"),
    "细节判断": ("yanyu", "细节理解"),
    "标题填入": ("yanyu", "标题填入"),
    # 常识判断（用于把误分进 ziliao/yanyu 等模块的常识题归正回来）
    "行政法": ("changshi", "法律"),
    "民法典": ("changshi", "法律"),
    "刑法": ("changshi", "法律"),
    "宪法": ("changshi", "法律"),
    "诉讼法": ("changshi", "法律"),
    "法理学": ("changshi", "法律"),
    "劳动法和经济法": ("changshi", "法律"),
    "其他法律法规": ("changshi", "法律"),
    "重要文件": ("changshi", "政治"),
    "重要会议讲话": ("changshi", "政治"),
    "时事政治": ("changshi", "政治"),
    "时政热点": ("changshi", "政治"),
    "政治常识": ("changshi", "政治"),
    "新思想总论": ("changshi", "政治"),
    "党的历史": ("changshi", "政治"),
    "党章党纪": ("changshi", "政治"),
    "唯物辩证法": ("changshi", "政治"),
    "唯物史观": ("changshi", "政治"),
    "唯物论": ("changshi", "政治"),
    "认识论": ("changshi", "政治"),
    "经济建设": ("changshi", "政治"),
    "社会建设": ("changshi", "政治"),
    "生态文明建设": ("changshi", "政治"),
    "文化建设": ("changshi", "政治"),
    "政治建设": ("changshi", "政治"),
    "宏观经济与调控政策": ("changshi", "经济"),
    "微观经济": ("changshi", "经济"),
    "市场经济": ("changshi", "经济"),
    "文化常识": ("changshi", "历史人文"),
    "文学常识": ("changshi", "历史人文"),
    "人文常识": ("changshi", "历史人文"),
    "中国历史": ("changshi", "历史人文"),
    "中国地理": ("changshi", "地理国情"),
    "自然地理": ("changshi", "地理国情"),
    "世界地理": ("changshi", "地理国情"),
    "科技常识": ("changshi", "科技"),
    "科技理论与成就": ("changshi", "科技"),
    "物理常识": ("changshi", "科技"),
    "化学常识": ("changshi", "科技"),
    "生物常识": ("changshi", "科技"),
    "生活常识": ("changshi", "科技"),
    "管理常识": ("changshi", "管理与公文"),
    "管理学常识": ("changshi", "管理与公文"),
    "公文写作与处理": ("changshi", "管理与公文"),
    "行政管理": ("changshi", "管理与公文"),
}

_STOP_BIGRAMS = {
    "以下", "哪项", "如果", "为真", "下列", "说法", "正确", "错误", "一项", "题干",
    "材料", "根据", "可以", "推出", "最能", "解释", "削弱", "加强", "关于", "属于",
    "上述", "定义", "选项", "本题", "考查", "第一", "第二", "第三", "第四", "答案",
    "可知", "因为", "所以", "因此", "但是", "然而", "那么", "或者", "并且", "以及",
    "其中", "分别", "同时", "通过", "进行", "使用", "出现", "表示", "认为", "指出",
    "说明", "表明", "情况", "问题", "方式", "方法", "过程", "结果", "影响", "作用",
    "发展", "变化", "分析", "对比", "比较", "排除", "保留", "当选", "符合", "题意",
    "文意", "语境", "对应", "关系", "逻辑", "特征", "规律", "条件", "信息", "结论",
    "论点", "论据", "前提", "假设", "矛盾", "不是", "不能", "不会", "没有", "一个",
    "一种", "这些", "那些", "他们", "我们", "自己", "这个", "那个", "什么", "如何",
    "主要", "重要", "可能", "一定", "必须", "应该", "需要", "已经", "开始", "成为",
    "具有", "存在", "由于", "对于", "而言", "之间", "之上", "之下", "前后", "左右",
    "的是", "是指", "意思", "含义", "词语", "词义", "成语", "填入", "画横",
    "横线", "部分", "恰当", "依次", "一段", "文字", "文段", "作者", "意图", "观点",
    "故正", "确答", "案为", "步：", "项：", "项错", "项正", "一步", "二步",
    "三步", "逐一", "代入", "判断", "关键", "找出", "确定", "可得",
    "计算", "公式", "数值", "数据", "比例", "比重", "增长", "下降", "同比",
    "环比", "平均", "总量", "数量", "时间", "程度", "范围", "内容", "形式", "性质",
}

_KAODIAN_RE = re.compile(r"考点：([^】\n]+)")
_EXPL_STRIP_HEADER_RE = re.compile(r"^【[^】]*】\s*")
_EXPL_STRIP_FOOTER_RE = re.compile(r"\n?考点[^\n]*$")
_CHINESE_RUN_RE = re.compile(r"[\u4e00-\u9fff]{2,}")
_NUM_TOKEN_RE = re.compile(r"\d+(?:\.\d+)?")
_PROBLEM_SPLIT_RE = re.compile(r"(?:\n|\s{1,})问题[：:]\s*")
_XT_GLUED_MAT_RE = re.compile(r"^\(材料\s*\d+\)([\s\S]+?)\n([^\n]{12,})$")
_SZT_GLUED_LEAD_RE = re.compile(r"^(?:材料[①一1]|资料[①一1])")
_BACKREF_TO_MATERIAL_RE = re.compile(r"(?:上述材料|根据材料|材料中|根据上文|上文|该文|这段文字|上述文字|文中|文章|短文|第[一二三四五1-5]段)")
_EXPL_USES_MATERIAL_RE = re.compile(r"(?:定位(?:文字|表格|图形)?(?:材料|资料|图\s*\d|表\s*\d)|根据(?:文字|表格|图形)?(?:材料|资料)|由(?:材料|资料|表格)可知)")


def _extract_bigrams(text: str) -> set[str]:
    grams: set[str] = set()
    for run in _CHINESE_RUN_RE.findall(text):
        for i in range(len(run) - 1):
            bg = run[i : i + 2]
            if bg not in _STOP_BIGRAMS:
                grams.add(bg)
    return grams


def _stem_expl_coherent(
    question: str,
    explanation: str,
    target_mod: str,
    target_sub: str,
    options: Any = None,
) -> bool:
    """判断题目文本与解析是否来自同一道题（而非导入时错拼两道无关题）。"""
    q = (question or "").strip()
    e_body = _EXPL_STRIP_HEADER_RE.sub("", (explanation or "").strip())
    e_body = _EXPL_STRIP_FOOTER_RE.sub("", e_body)
    if not q or not e_body:
        return True

    if target_sub == "类比推理":
        q_clean = re.sub(r"[（）()：:、，,。？?对于相当于\s]", "", q)
        if len(q_clean) >= 2:
            hit_chars = sum(1 for ch in set(q_clean) if ch in e_body)
            return hit_chars >= max(2, int(len(set(q_clean)) * 0.5))

    # 常识题短题干（如“下列说法错误的是：”）的核心实体常在选项中
    compare_q = q
    if target_mod == "changshi" and options:
        opts = _parse_options_dict(options)
        if opts:
            compare_q = q + "\n" + "\n".join(opts.values())

    q_grams = _extract_bigrams(compare_q)
    e_grams = _extract_bigrams(e_body)
    overlap = q_grams & e_grams
    q_nums = set(_NUM_TOKEN_RE.findall(compare_q))
    e_nums = set(_NUM_TOKEN_RE.findall(e_body))
    meaningful_nums = (q_nums & e_nums) - {"1", "2", "3", "4", "5", "6", "7", "8", "9", "10"}

    if len(overlap) >= 3:
        return True
    if len(overlap) >= 2 and (len(meaningful_nums) >= 1 or len(compare_q) < 120):
        return True
    if target_mod in ("shuliang", "ziliao") and len(meaningful_nums) >= 2 and len(overlap) >= 1:
        return True
    if len(compare_q) <= 35 and len(overlap) >= 1:
        return True
    return False


def strip_spliced_material_prefix(
    question: str | None,
    explanation: str | None,
    target_mod: str,
    target_sub: str,
    options: Any = None,
    *,
    image: str | None = None,
) -> str | None:
    """剥离两类无关阅读材料粘连前缀：
    1) `szt` 错拼结构：`无关阅读文章\\n问题：完整真题`（或 `材料①... 问题：完整真题`）
    2) `xt-20261117` 解析器未清空 material 导致的 `(材料 N)<无关文章>\\n<独立真题>`（支持多行题干、类比短题干及图推标准问句）。
    """
    if target_mod == "ziliao" or not question or not explanation:
        return None
    if _EXPL_USES_MATERIAL_RE.search(explanation):
        return None
    q = str(question).strip()

    candidates: list[tuple[str, str, bool]] = []
    matches = list(_PROBLEM_SPLIT_RE.finditer(q))
    if matches:
        m = matches[-1]
        pref = q[: m.start()].strip()
        tail = q[m.end() :].strip()
        # 单空格 `问题：` 仅在前缀明确以 `材料①/一/1` 开头时作为分隔，防止误切正文句内“问题：”
        sep_text = m.group(0)
        if "\n" in sep_text or len(sep_text) >= 5 or _SZT_GLUED_LEAD_RE.match(pref):
            candidates.append((pref, tail, False))

    if re.match(r"^[（(]材料\s*\d+[）)]", q) and "\n" in q:
        lines = q.split("\n")
        # 从最靠后的换行位向前尝试（优先剥离整段含编号条件（1）..（5）的无关材料前缀，避免半截残留）
        seen_tails: set[str] = set()
        for k in range(len(lines) - 1, 0, -1):
            pref = "\n".join(lines[:k]).strip()
            tail = "\n".join(lines[k:]).strip()
            if pref and tail and tail not in seen_tails:
                seen_tails.add(tail)
                candidates.append((pref, tail, True))

    if not candidates:
        return None

    e_body = _EXPL_STRIP_HEADER_RE.sub("", (explanation or "").strip())
    e_body = _EXPL_STRIP_FOOTER_RE.sub("", e_body)
    e_grams = _extract_bigrams(e_body)
    e_nums = set(_NUM_TOKEN_RE.findall(e_body))

    for prefix, actual_q, is_xt_mat in candidates:
        min_pref_len = 20 if is_xt_mat else 40
        min_q_len = 4 if (is_xt_mat and target_sub == "类比推理" and ("：" in actual_q or ":" in actual_q)) else 12
        if len(prefix) < min_pref_len or len(actual_q) < min_q_len:
            continue
        if _BACKREF_TO_MATERIAL_RE.search(actual_q):
            continue
        # 绝不从篇章阅读序号段（①... \n ②...）中间误切
        if is_xt_mat and re.match(r"^[②③④⑤⑥⑦⑧⑨⑩（(][2-9一二三四五]|[②③④⑤⑥⑦⑧⑨⑩]", actual_q):
            continue

        p_grams = _extract_bigrams(prefix)
        a_grams = _extract_bigrams(actual_q)
        opt_grams = (
            _extract_bigrams(" ".join(_parse_options_dict(options).values())) if options else set()
        )
        ref_grams = e_grams | opt_grams
        actual_overlap = (a_grams | opt_grams) & e_grams
        prefix_only_overlap = (p_grams - a_grams - opt_grams) & ref_grams
        prefix_stem_overlap = p_grams & a_grams
        p_nums = set(_NUM_TOKEN_RE.findall(prefix)) - set(_NUM_TOKEN_RE.findall(actual_q))
        prefix_num_overlap = (p_nums & e_nums) - {"1", "2", "3", "4", "5", "6", "7", "8", "9", "10"}

        # 带图图形推理标准问句（问句本身为模板句，与几何规律解析无 bigram 重合）：前缀与解析/题干零重合即安全剥离
        if (
            is_xt_mat
            and target_mod == "panduan"
            and target_sub == "图形推理"
            and image
            and _TUXING_PROMPT_RE.search(actual_q)
            and "\n" not in actual_q
            and len(prefix_only_overlap) == 0
            and len(prefix_stem_overlap) == 0
            and len(prefix_num_overlap) == 0
        ):
            return actual_q

        if not _stem_expl_coherent(actual_q, explanation, target_mod, target_sub, options=options):
            continue

        # `(材料 N)` 多段切分严格门禁：前缀与正文/选项/解析不得共享主题词，彻底杜绝误切篇章阅读/材料分析第一段！
        if is_xt_mat:
            if len(prefix_stem_overlap) > 0:
                continue
            if len(p_grams & ref_grams) > 0 or len(prefix_num_overlap) > 0:
                continue
            # 言语/常识合法篇章材料极多，仅允许切出明显独立题干（且非段落续接，前缀自身不带同一主题）
            if target_mod in ("yanyu", "changshi") and len(a_grams & e_grams) < 3:
                continue
            return actual_q

        if len(prefix_only_overlap) <= 1 and len(prefix_num_overlap) == 0:
            return actual_q
        prefix_density = len(prefix_only_overlap) / max(1, len(p_grams))
        if (
            len(prefix) >= 200
            and len(actual_overlap) >= 4
            and len(prefix_only_overlap) <= 4
            and prefix_density < 0.025
            and len(prefix_only_overlap) * 3 <= len(actual_overlap)
            and len(prefix_num_overlap) == 0
        ):
            return actual_q
    return None


_SPLICE_SKIP_SUBS = frozenset({"图形推理", "数字推理", "语句表达", "语句排序", "逻辑填空", "标题填入", "定义判断"})
_ACTOR_SINGLE_CHARS = tuple("甲乙丙丁戊己庚辛")


def is_same_module_splice_mismatch(
    module: str | None,
    submodule: str | None,
    question: str | None,
    options: Any,
    explanation: str | None,
    image: str | None = None,
) -> bool:
    """R29：跨/同模块题干与解析完全错拼（高置信零误杀版本，如 #6545512、#298056、#6593650、#6604882）。"""
    if image:
        return False
    mod = (module or "").strip()
    sub = (submodule or "").strip()
    if sub in _SPLICE_SKIP_SUBS:
        return False
    q = (question or "").strip()
    e_body = _EXPL_STRIP_HEADER_RE.sub("", (explanation or "").strip())
    e_body = _EXPL_STRIP_FOOTER_RE.sub("", e_body)
    if len(q) < 40 or len(e_body) < 40:
        return False
    opts = _parse_options_dict(options)
    opt_text = " ".join(opts.values())
    qt = _extract_bigrams(q)
    ot = _extract_bigrams(opt_text)
    et = _extract_bigrams(e_body)
    if len(qt) < 10 or len(et) < 12:
        return False
    ov_qe = len(qt & et)
    ov_qo = len(qt & ot)
    ov_oe = len(ot & et)

    q_nums = set(_NUM_TOKEN_RE.findall(q))
    e_nums = set(_NUM_TOKEN_RE.findall(e_body))
    meaningful_nums = (q_nums & e_nums) - {"1", "2", "3", "4", "5", "6", "7", "8", "9", "10"}
    shared_actors = sum(1 for ch in _ACTOR_SINGLE_CHARS if ch in q and ch in e_body)

    # 情况 1：题干、选项 与 解析 三边完全失联（且非短解析、非公式[图]解析、无数字/甲乙丙丁共用）
    if (
        ov_qe == 0
        and ov_oe == 0
        and len(ot) >= 4
        and len(e_body) >= 65
        and "[图]" not in e_body
        and not meaningful_nums
        and shared_actors < 2
        and (ov_qo <= 1 or "设总工程量" in e_body or "第一步：判断题干词语间逻辑关系" in e_body)
    ):
        return True

    # 情况 2：较长题干/材料前缀与选项、解析几乎零重合，但选项与解析高度重合（题干张冠李戴）
    # 排除常识短导语题（len<130 的“关于九坛八庙，下列说法错误的是”类正常结构）
    is_mat_lead = q.startswith(("(材料", "（材料", "材料"))
    min_len = 60 if is_mat_lead else (140 if mod == "changshi" else 110)
    if len(q) >= min_len and ov_qe <= (1 if len(q) >= 150 or is_mat_lead else 0) and ov_qo <= 1 and ov_oe >= 4 and not meaningful_nums:
        return True
    return False


def _detect_target_from_explanation(explanation: str) -> tuple[str, str] | None:
    """从解析【考点】或强结构句式推断题目真实所属 (module, submodule)。"""
    e = (explanation or "").strip()
    if not e:
        return None
    m = _KAODIAN_RE.search(e)
    if m:
        raw = m.group(1).strip()
        if raw in _KAODIAN_MAP:
            return _KAODIAN_MAP[raw]
        for part in raw.split():
            if part in _KAODIAN_MAP:
                return _KAODIAN_MAP[part]

    if _CHANGSHI_EXPL_RE.search(e):
        if "法律" in e[:80]:
            return ("changshi", "法律")
        if "政治" in e[:80] or "时事政治" in e[:80] or "马克思主义" in e[:80] or "新思想" in e[:80]:
            return ("changshi", "政治")
        if "经济" in e[:80]:
            return ("changshi", "经济")
        if "科技" in e[:80]:
            return ("changshi", "科技")
        if "地理" in e[:80]:
            return ("changshi", "地理国情")
        if "人文" in e[:80] or "历史" in e[:80]:
            return ("changshi", "历史人文")
        if "管理" in e[:80] or "公文" in e[:80]:
            return ("changshi", "管理与公文")
        return ("changshi", "政治")
    if "第一步：找出定义关键词" in e:
        return ("panduan", "定义判断")
    if re.search(r"第一步：判断题干词语间的?逻辑关系", e):
        return ("panduan", "类比推理")
    if re.search(r"第一步：(?:找出论点和论据|翻译题干|找出题干矛盾|分析题干条件|整理题干条件|分析题干推理形式)", e):
        return ("panduan", "逻辑判断")
    if "日常结论题，根据题干信息" in e:
        return ("panduan", "逻辑判断")
    if "本题为接语选择题" in e:
        return ("yanyu", "语句表达")
    return None


def detect_canonical_module(
    module: str | None,
    question: str | None,
    explanation: str | None,
    options: Any = None,
    *,
    submodule: str | None = None,
    image: str | None = None,
) -> tuple[str, str | None, str | None]:
    """全五模块对称分类校验（含判断推理无图误入图形推理的子类归正）：
    - ('keep', None, None): 分类与内容一致，保持不变
    - ('reclassify', target_mod, target_sub): 题干解析一致但错分模块/子类，归正
    - ('disable_mismatch', None, None): 题干与解析错拼自两道不同题目
    """
    cur_mod = (module or "").strip()
    cur_sub = (submodule or "").strip()
    q = (question or "").strip()
    e = (explanation or "").strip()
    if not q or not e:
        return ("keep", None, None)

    target = _detect_target_from_explanation(e)
    if target is None or target[0] == cur_mod:
        # 无图却错分进「判断推理/图形推理」的非图推题（如类比推理、逻辑判断、定义判断）
        if (
            target is not None
            and cur_mod == "panduan"
            and cur_sub == "图形推理"
            and not (image and str(image).strip())
            and target[1] != "图形推理"
        ):
            if _stem_expl_coherent(q, e, target[0], target[1], options=options):
                return ("reclassify", target[0], target[1])
            return ("disable_mismatch", None, None)
        if re.match(r"^(?:材料①|材料根据下图|材料因)", q) and len(q) >= 80:
            if not _stem_expl_coherent(q, e, cur_mod or "changshi", "", options=options):
                return ("disable_mismatch", None, None)
        return ("keep", None, None)

    target_mod, target_sub = target
    # 排除言语理解中“逻辑填空/中心理解”偶用“因果关系/转折关系”标签误判
    if cur_mod == "yanyu" and target_mod == "yanyu":
        return ("keep", None, None)
    if not _stem_expl_coherent(q, e, target_mod, target_sub, options=options):
        return ("disable_mismatch", None, None)
    return ("reclassify", target_mod, target_sub)


def classify_changshi_defect(
    question: str | None,
    explanation: str | None,
) -> tuple[str, str | None, str | None]:
    """兼容接口：等价于 detect_canonical_module('changshi', ...)。"""
    return detect_canonical_module("changshi", question, explanation)


# ---------------------------------------------------------------------------
# 5. 逻辑翻译解析中的 [图] 箭头还原
# ---------------------------------------------------------------------------

_LOGIC_TRANSLATION_RE = re.compile(
    r"(?:考点：(?:常规翻译|翻译推理|集合推理|推理形式|逆否等价|假言命题|联言选言)|第一步：翻译|翻译题干|逆否等价|肯前必肯后|否后必否前)"
)
_MATH_GUARD_RE = re.compile(r"考点：(?:简单加减计算|方程|计算|增长|比重|平均数|倍数|基期|现期|工程|行程|几何|浓度)")


def restore_logic_arrows_in_explanation(explanation: str | None) -> str:
    """仅对逻辑翻译解析还原 [图] 占位符为推出箭头 → 与前置否定 ¬。"""
    if not explanation or "[图]" not in explanation:
        return explanation or ""
    if not _LOGIC_TRANSLATION_RE.search(explanation):
        return explanation
    if _MATH_GUARD_RE.search(explanation):
        return explanation

    out = explanation
    out = re.sub(
        r"([^\s①②③④⑤⑥⑦⑧⑨⑩（(）)：:、；;，,\n有占为])\[图\]\[图\]([^\s；;，,。\n的个倍元万亿%])",
        r"\1 → ¬\2",
        out,
    )
    out = re.sub(
        r"([^\s①②③④⑤⑥⑦⑧⑨⑩（(）)：:、；;，,\n有占为])\[图\]([^\s；;，,。\n的个倍元万亿%])",
        r"\1 → \2",
        out,
    )
    out = re.sub(
        r"([①②③④⑤⑥⑦⑧⑨⑩（(）)：:、；;，,\n]\s*)\[图\](?=[\u4e00-\u9fffA-Za-z])",
        r"\1¬",
        out,
    )
    return out


# ---------------------------------------------------------------------------
# 6. 统一两阶段入口：normalize_question + inspect_question
# ---------------------------------------------------------------------------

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


def _bad_options_structural(opts: dict[str, str]) -> str | None:
    if len(opts) < 2:
        return "options_too_few"
    vals = [str(v).strip() for v in opts.values()]
    if any(not v for v in vals):
        return "options_empty_value"
    # 纯图推题选项可能都是 "A"/"B"/"C"/"D"，但任意两项内容完全相同（如 B=C）说明错乱
    if len(set(vals)) < len(vals):
        return "options_duplicate_value"
    return None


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
            # 答案字母必须在选项键内（支持单选与多选）
            letters = [ch for ch in ans if ch in "ABCDEFGH"]
            if not letters or any(ch not in opts for ch in letters):
                hard.append("R17_structural_broken")

    # R17 解析结论与标准答案冲突（单选题高置信规则）
    if strict_answer_conflict(item):
        hard.append("R17_answer_conflict")

    # R14 题干或选项丢失关键百分数/增长率
    if mod in ("ziliao", "shuliang") and (is_missing_pct_in_stem(q_text) or is_missing_pct_in_options(mod, opts)):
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

    # R16 题干与解析错拼（跨模块 + 同模块三边失联/张冠李戴）
    if mod in VALID_MODULES and q_text and e_text:
        act, _, _ = detect_canonical_module(mod, q_text, e_text, options=opts, submodule=sub, image=img)
        if act == "disable_mismatch" or is_same_module_splice_mismatch(mod, sub, q_text, opts, e_text, img):
            hard.append("R16_splice_mismatch")

    # R18 解析残留 [图] 占位符（软标：新入库转待审，存量降权追踪）
    if "[图]" in e_text:
        soft.append("R18_expl_placeholder_tu")

    # R19 单图资料题但解析引用图2/表2（已有 ≥2 张图时不触发；新入库转待审，存量隔离）
    if is_multi_chart_suspect(mod, img, e_text, extra_imgs=extra_imgs):
        soft.append("R19_multi_chart_suspect")

    return {"hard_errors": hard, "soft_flags": soft}
