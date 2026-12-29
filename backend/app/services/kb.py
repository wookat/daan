"""知识库：花生十三主体系 + 补充名师体系（申论名师 shenlun-skill、小P判断推理），均来自公开开源整理。"""
import functools
import os

_KNOW = os.path.join(os.path.dirname(__file__), "..", "..", "..", "knowledge")
KB_DIR = os.path.join(_KNOW, "references")

# 补充方法库：模块 -> (体系名, 目录, 文件列表)
EXTRA_SCHOOLS = {
    "shenlun": [
        (
            "申论名师体系（李梦圆/小马哥/白鹭/袁东等，源自开源 shenlun-skill）",
            os.path.join(_KNOW, "shenlun-mingshi"),
            ["danyiti-guina.md", "zonghe-fenxi.md", "duice-tichu.md", "gongwen-xiezuo.md", "dazuowen.md", "guifan-biaoda.md"],
        ),
        (
            "小马哥/白鹭/袁东方法论（源自开源 Shenlun.skill）",
            os.path.join(_KNOW, "shenlun-smbl"),
            ["xiaoma-methodology.md", "bai-lu-methodology.md", "yuan-dong-methodology.md", "writing-rules.md", "scoring-rules.md"],
        ),
    ],
    "yanyu": [
        (
            "郭熙言语复盘法（源自开源 kaogong-review-skill，MIT）",
            os.path.join(_KNOW, "fupan"),
            ["言语复盘流程.md"],
        ),
    ],
    "panduan": [
        (
            "小P考场排除法体系（源自开源 xiaop-judgment-reasoning）",
            os.path.join(_KNOW, "xiaop"),
            ["formal-logic-arrangement.md", "argumentation.md", "analogy-definition.md", "graphics-spatial.md"],
        ),
        (
            "薛睿/刘义恒复盘法（源自开源 kaogong-review-skill，MIT）",
            os.path.join(_KNOW, "fupan"),
            ["判断推理复盘流程.md", "图推复盘流程.md"],
        ),
    ],
    "changshi": [
        (
            "通用公考体系（源自开源 KeWang0622/kaogong-skill，MIT）",
            os.path.join(_KNOW, "kw-general"),
            ["kaogong-skill.md"],
        ),
    ],
    "时政": [
        (
            "通用公考体系（源自开源 KeWang0622/kaogong-skill，MIT）",
            os.path.join(_KNOW, "kw-general"),
            ["kaogong-skill.md"],
        ),
    ],
}

MODULES = {
    "ziliao": {
        "name": "资料分析",
        "files": ["ziliao-fenxi.md", "ziliao-susuan.md", "ziliao-zonghe.md"],
        "keywords": ["增长率", "增长量", "基期", "现期", "比重", "平均数", "同比", "环比", "统计", "图表", "万元", "亿元"],
    },
    "shuliang": {
        "name": "数量关系",
        "files": ["shuliang-guanxi.md", "shuliang-gongshi.md"],
        "keywords": ["工程", "行程", "利润", "排列", "组合", "概率", "容斥", "年龄", "几何", "溶液", "牛吃草", "鸡兔同笼", "最值"],
    },
    "yanyu": {
        "name": "言语理解",
        "files": ["yanyu-lianjie.md", "yanyu-ciyu.md", "yanyu-zhuanxiang.md"],
        "keywords": ["填入", "横线", "画线", "这段文字", "主旨", "意在", "标题", "排序", "衔接", "语句"],
    },
    "panduan": {
        "name": "判断推理",
        "files": ["panduan-tuili.md", "panduan-guilv.md", "panduan-tuxing.md"],
        "keywords": ["定义", "类比", "图形", "推理", "加强", "削弱", "前提", "结论", "翻译", "真假", "逻辑"],
    },
    "changshi": {
        "name": "常识判断",
        "files": ["changshi-panduan.md", "shizheng-redian.md"],
        "keywords": ["下列说法", "正确的是", "错误的是", "法律", "历史", "地理", "科技", "时政"],
    },
    "时政": {
        "name": "时政",
        "files": ["shizheng-redian.md", "changshi-panduan.md"],
        "keywords": ["中央一号文件", "政府工作报告", "十五五", "三中全会", "二十大", "新质生产力", "两会"],
    },
    "shenlun": {
        "name": "申论",
        "files": ["shenlun.md", "shenlun-biaoda.md", "shenlun-sucai.md"],
        "keywords": ["申论", "概括", "对策", "公文", "大作文", "给定资料"],
    },
}


# 按子题型关键词对方法文件做优先级排序，避免每道题都无差别塞入 30k–45k 无关子题型文本拖慢首字延迟
_FILE_HINTS: dict[str, tuple[str, ...]] = {
    "ziliao-susuan.md": ("增长率", "增长量", "基期", "现期", "直除", "百化分", "415", "假设分配", "比重", "平均数", "倍"),
    "ziliao-fenxi.md": ("增长", "同比", "环比", "比重", "平均数", "顺差", "逆差", "百分点", "翻番"),
    "ziliao-zonghe.md": ("综合", "下列说法", "能够推出", "正确的是", "错误的是", "不能推出"),
    "shuliang-guanxi.md": ("工程", "行程", "利润", "溶液", "容斥", "排列", "组合", "概率", "最值", "牛吃草", "几何"),
    "shuliang-gongshi.md": ("公式", "等差", "等比", "年龄", "时钟", "星期", "余数", "植树", "数列", "几何"),
    "yanyu-ciyu.md": ("填入", "横线", "画横线", "词语", "成语", "最恰当"),
    "yanyu-lianjie.md": ("排序", "衔接", "下文", "接在", "填入画横线", "最合适"),
    "yanyu-zhuanxiang.md": ("主旨", "意在", "概括", "标题", "细节", "符合作者", "这段文字", "主要"),
    "panduan-tuxing.md": ("图形", "立体", "折叠", "截面", "视图", "展开图", "九宫格", "黑白", "对称", "一笔画"),
    "graphics-spatial.md": ("图形", "立体", "折叠", "截面", "视图", "展开图", "九宫格", "黑白", "对称", "一笔画"),
    "图推复盘流程.md": ("图形", "立体", "折叠", "截面", "视图", "展开图"),
    "panduan-guilv.md": ("类比", "定义", "属于", "不属于", "逻辑关系"),
    "analogy-definition.md": ("类比", "定义", "属于", "不属于", "逻辑关系"),
    "panduan-tuili.md": ("加强", "削弱", "前提", "质疑", "支持", "结论", "推出", "真假", "翻译", "排列", "逻辑"),
    "argumentation.md": ("加强", "削弱", "前提", "质疑", "支持", "解释", "论证"),
    "formal-logic-arrangement.md": ("推出", "真假", "翻译", "如果", "只有", "除非", "排列", "所有", "有的"),
    "shizheng-redian.md": ("党的", "二十大", "三中全会", "两会", "中央", "习近平", "新质生产力", "高质量发展", "政府工作报告"),
    "danyiti-guina.md": ("概括", "归纳", "总结", "梳理", "特点", "原因", "问题", "变化", "举措"),
    "zonghe-fenxi.md": ("分析", "理解", "谈谈", "启示", "评价", "观点", "关系"),
    "duice-tichu.md": ("对策", "建议", "措施", "解决办法", "整改"),
    "gongwen-xiezuo.md": ("倡议书", "公开信", "讲话稿", "发言稿", "调研报告", "简报", "通知", "汇报", "宣传稿", "编者按", "公文"),
    "dazuowen.md": ("大作文", "自拟题目", "议论文", "写一篇文章", "字左右", "1000字", "1200字"),
}


@functools.lru_cache(maxsize=64)
def _read_kb_file(path: str) -> str:
    if not os.path.exists(path):
        return ""
    with open(path, encoding="utf-8") as f:
        return f.read()


def _file_score(fname: str, query: str) -> int:
    hints = _FILE_HINTS.get(fname)
    if not hints or not query:
        return 0
    return sum(1 for h in hints if h in query)


@functools.lru_cache(maxsize=32)
def load_method_text(module_key: str, max_chars: int = 24000) -> str:
    mod = MODULES.get(module_key)
    if not mod:
        return ""
    parts = []
    budget = max_chars
    for fname in mod["files"]:
        text = _read_kb_file(os.path.join(KB_DIR, fname))
        if not text:
            continue
        take = text[: budget // len(mod["files"]) + 4000]
        parts.append(f"<<< 方法文件：{fname} >>>\n{take}")
        budget -= len(take)
        if budget <= 0:
            break
    for school, sdir, files in EXTRA_SCHOOLS.get(module_key, []):
        sparts = []
        sbudget = 12000
        for fname in files:
            text = _read_kb_file(os.path.join(sdir, fname))
            if not text:
                continue
            take = text[: sbudget // len(files) + 1000]
            sparts.append(f"<<< {fname} >>>\n{take}")
            sbudget -= len(take)
            if sbudget <= 0:
                break
        if sparts:
            parts.append(f"=== 补充体系：{school}（可作第二解法视角，引用时须标明体系名）===\n" + "\n\n".join(sparts))
    return "\n\n".join(parts)


def load_method_text_for(
    module_key: str,
    question_text: str = "",
    question_type: str | None = None,
    max_chars: int = 12000,
) -> str:
    """按题目/题型按需裁剪并优先加载最相关方法文件（控制 prompt 在 ~12k 字内，显著缩短 TTFT 且不丢核心技巧）。"""
    mod = MODULES.get(module_key)
    if not mod:
        return ""
    query = f"{question_type or ''} {question_text or ''}"
    parts: list[str] = []
    # 主体系（花生十三）占 70% 预算，补充体系占 30% 预算
    main_budget = int(max_chars * 0.72)
    ranked_main = sorted(
        enumerate(mod["files"]),
        key=lambda item: (-_file_score(item[1], query), item[0]),
    )
    main_files = [fn for _, fn in ranked_main]
    for idx, fname in enumerate(main_files):
        text = _read_kb_file(os.path.join(KB_DIR, fname))
        if not text:
            continue
        # 命中子题型的首位文件给足额度，其余作为补充截短
        share = int(main_budget * 0.65) if idx == 0 and len(main_files) > 1 else main_budget
        take = text[: min(main_budget, max(share, 2400))]
        parts.append(f"<<< 方法文件：{fname} >>>\n{take}")
        main_budget -= len(take)
        if main_budget <= 400:
            break

    extra_budget = max_chars - sum(len(p) for p in parts)
    if extra_budget > 800:
        for school, sdir, files in EXTRA_SCHOOLS.get(module_key, []):
            if extra_budget <= 600:
                break
            ranked_extra = sorted(
                enumerate(files),
                key=lambda item: (-_file_score(item[1], query), item[0]),
            )
            matched = [fn for _, fn in ranked_extra if _file_score(fn, query) > 0]
            pick_files = matched[:2] if matched else [fn for _, fn in ranked_extra[:2]]
            sparts: list[str] = []
            sbudget = min(extra_budget, 4200)
            for fname in pick_files:
                text = _read_kb_file(os.path.join(sdir, fname))
                if not text:
                    continue
                take = text[: min(sbudget, max(sbudget // len(pick_files) + 800, 1800))]
                sparts.append(f"<<< {fname} >>>\n{take}")
                sbudget -= len(take)
                if sbudget <= 300:
                    break
            if sparts:
                block = f"=== 补充体系：{school}（可作第二解法视角，引用时须标明体系名）===\n" + "\n\n".join(sparts)
                parts.append(block)
                extra_budget -= len(block)
    return "\n\n".join(parts)


def guess_module(question_text: str) -> str | None:
    scores = {}
    for key, mod in MODULES.items():
        scores[key] = sum(1 for kw in mod["keywords"] if kw in question_text)
    best = max(scores, key=lambda k: scores[k])
    return best if scores[best] > 0 else None
