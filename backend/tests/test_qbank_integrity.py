"""共享题库入库规范化与质检引擎（app.services.qbank_integrity）单元测试。"""
import os

from app.services.qbank_integrity import (
    detect_canonical_module,
    inspect_image_dimensions,
    inspect_question,
    is_missing_parent_material,
    is_missing_pct_in_options,
    is_missing_pct_in_stem,
    is_missing_required_figure,
    is_multi_chart_suspect,
    is_same_module_splice_mismatch,
    is_synthetic_leibi_expl_mismatch,
    is_tiny_formula_stem_hole,
    is_ziliao_missing_material,
    normalize_logic_fill_blanks,
    normalize_question,
    normalized_dedupe_key,
    parse_images_list,
    restore_logic_arrows_in_explanation,
    strict_answer_conflict,
    strip_embedded_options_in_stem,
    strip_prev_answer_leak,
    strip_spliced_material_prefix,
    unescape_html_entities,
)


def test_normalize_logic_fill_blanks_fills_only_verified_gaps():
    opts = {"A": "感悟 勾勒 探讨", "B": "领悟 描绘 思考", "C": "感受 勾画 探求", "D": "领会 描摹 思忖"}
    q = (
        "他的新著可以归入“灿烂的书”之列。他用自己的性情和心智， 先贤的思想，"
        "不仅 出文化的基本框架，还 了文化的核心问题。依次填入画横线部分最恰当的一项是："
    )
    fixed = normalize_logic_fill_blanks("yanyu", "逻辑填空", q, opts)
    assert fixed.count("________") == 3
    assert "，________先贤的思想" in fixed
    assert "不仅________出文化" in fixed
    assert "还________了文化" in fixed

    # 已有下划线或括号的正常题不得改动
    ok_q = "他用自己的性情和心智，________先贤的思想。依次填入画横线部分最恰当的一项是："
    assert normalize_logic_fill_blanks("yanyu", "逻辑填空", ok_q, opts) == ok_q

    # 空格数与选项词数不匹配时不盲改（fail-closed）
    mismatch_q = "①只有一处 空格。依次填入画横线部分最恰当的一项是："
    assert normalize_logic_fill_blanks("yanyu", "逻辑填空", mismatch_q, opts) == mismatch_q

    # 非逻辑填空不改
    assert normalize_logic_fill_blanks("changshi", "法律", q, opts) == q


def test_detect_canonical_module_is_symmetric_across_all_five_modules():
    # ziliao 里混入行政法常识 → changshi/法律
    assert detect_canonical_module(
        "ziliao",
        "经营烤鸭店的王某因卫生不达标，被当地县卫生监督部门罚款1000元，王某不服，欲提起行政复议。根据《行政复议法》的相关规定，下列说法正确的是（ ）。",
        "【正确率 60%｜考点：行政法】本题考查法律常识。根据《行政复议法》规定，王某对罚款不服可以申请行政复议。",
    ) == ("reclassify", "changshi", "法律")

    # yanyu 里混入逻辑常规翻译 → panduan/逻辑判断
    assert detect_canonical_module(
        "yanyu",
        "如果选购了股票，则不能投资期货；只有投资期货，才能投资邮票。据此可以推出：",
        "【正确率 85%｜考点：常规翻译】第一步：翻译题干。①选购股票[图]-投资期货；②投资邮票[图]投资期货。",
    ) == ("reclassify", "panduan", "逻辑判断")

    # ziliao 里混入行程相遇追及 → shuliang/行程问题
    assert detect_canonical_module(
        "ziliao",
        "甲乙两人从相距1000米的两地同时出发相向而行，甲速度每分钟60米，乙速度每分钟40米，几分钟相遇？",
        "【正确率 70%｜考点：相遇追及】根据题意，甲乙相向而行，路程和为1000米，速度和为60+40=100米/分。",
    ) == ("reclassify", "shuliang", "行程问题")

    # changshi 里混入错拼（题干和解析无关）→ disable_mismatch
    assert detect_canonical_module(
        "changshi",
        "人工智能近些年的快速发展与行业人才的需求特点，导致人工智能人才出现了巨大缺口。",
        "【正确率 85%｜考点：常规翻译】第一步：翻译题干。①选购股票[图]-投资期货；②投资邮票[图]投资期货；",
    ) == ("disable_mismatch", None, None)

    # 正常本模块题保持不变（含数量关系“本题考查经济利润问题”不得误判为经济常识）
    assert detect_canonical_module(
        "changshi",
        "下列选项中，构成法律上的不作为犯罪的是：",
        "【正确率 50%｜考点：刑法】本题考查法律常识。不作为是指行为人在能够履行自己应尽义务的情况下不履行该义务。",
    ) == ("keep", None, None)
    assert detect_canonical_module(
        "shuliang",
        "某种商品原价25元，每半天可销售20个，问全天销售额为多少元？",
        "第一步，本题考查经济利润问题，属于利润率折扣类。全天销售额为1940元。",
    ) == ("keep", None, None)


def test_normalize_question_chains_prefix_strip_reclassify_and_arrow_restore():
    raw = {
        "module": "changshi",
        "submodule": "科技",
        "question": (
            "近日，特拉维夫大学宣布该学校实验室3D打印出了一颗“心脏”，该心脏不仅具有外形，还有细胞、血管和其他支撑结构，甚至可以像心脏一样收缩。\n"
            "问题：如果选购了股票，则不能投资期货；只有投资期货，才能投资邮票。据此可以推出："
        ),
        "options": {"A": "投资邮票则不选购股票", "B": "B项", "C": "C项", "D": "D项"},
        "answer": "A",
        "explanation": "【正确率 85%｜考点：常规翻译】\n第一步：翻译题干。\n①选购股票[图]-投资期货；\n②投资邮票[图]投资期货；",
    }
    norm, actions = normalize_question(raw)
    assert norm["module"] == "panduan"
    assert norm["submodule"] == "逻辑判断"
    assert norm["question"].startswith("如果选购了股票")
    assert "特拉维夫" not in norm["question"]
    assert "①选购股票 → -投资期货；" in norm["explanation"]
    assert "R20_reclassified" in actions
    assert "R21_prefix_stripped" in actions
    assert "R23_logic_arrows_restored" in actions


def test_inspect_question_hard_errors_and_soft_flags(tmp_path):
    # R14 缺百分数
    res14 = inspect_question({
        "module": "ziliao",
        "question": "2018年，财产险业务原保险保费收入10770.08亿元，同比增长；问增速？",
        "options": {"A": "1%", "B": "2%", "C": "3%", "D": "4%"},
        "answer": "A",
        "explanation": "解析内容。",
    })
    assert "R14_missing_pct" in res14["hard_errors"]

    # R15 缺统计图 + 声明图片不存在
    res15 = inspect_question(
        {
            "module": "ziliao",
            "question": "2019年，中国IC先进封装市场规模约为多少亿元？",
            "options": {"A": "100", "B": "200", "C": "300", "D": "400"},
            "answer": "A",
            "explanation": "定位统计图可得：2019年中国IC封装市场规模为2349.7亿元",
            "image": "/qimg/does_not_exist.png",
        },
        qimg_dir=str(tmp_path),
    )
    assert "R15_missing_image_file" in res15["hard_errors"]

    # 图片存在且为单图但解析引用图2 → R19 软标（不硬拒）
    img_file = tmp_path / "chart1.png"
    img_file.write_bytes(b"\x89PNG\r\n\x1a\n")
    res19 = inspect_question(
        {
            "module": "ziliao",
            "question": "材料\n问题：2017-2021年汽油出口金额同比变化幅度最大的年份是？",
            "options": {"A": "2018", "B": "2019", "C": "2020", "D": "2021"},
            "answer": "A",
            "explanation": "定位图2可知2016-2021年我国汽油出口金额，2018年最大，故正确答案为A。",
            "image": "/qimg/chart1.png",
        },
        qimg_dir=str(tmp_path),
    )
    assert res19["hard_errors"] == []
    assert "R19_multi_chart_suspect" in res19["soft_flags"]

    # R17 解析结论字母与标准答案冲突
    res17 = inspect_question({
        "module": "changshi",
        "question": "关于我国基本法律制度，下列说法正确的是：",
        "options": {"A": "说法一", "B": "说法二", "C": "说法三", "D": "说法四"},
        "answer": "A",
        "explanation": "本题考查法律常识。经过分析，只有C项符合法律规定。故正确答案为C。",
    })
    assert "R17_answer_conflict" in res17["hard_errors"]

    # R18 解析残留公式 [图] → 软标（不硬拒存量，新入库可由门禁隔离待审）
    res18 = inspect_question({
        "module": "ziliao",
        "question": "2022年，我国国内废钢资源总供应量2.62亿吨，同比下降3.28%；加工废钢5423.61万吨，同比下降12.48%。问2022年加工废钢占比较去年约：",
        "options": {"A": "上升1.4个百分点", "B": "上升2.2个百分点", "C": "下降1.4个百分点", "D": "下降2.2个百分点"},
        "answer": "D",
        "explanation": "根据两期比重差公式[图]，计算可得下降2.2个百分点。故正确答案为D。",
    })
    assert res18["hard_errors"] == []
    assert "R18_expl_placeholder_tu" in res18["soft_flags"]


def test_inspect_question_does_not_false_positive_on_valid_or_w13_fixtures():
    # W13 既有测试夹具兼容
    res_w13_1 = inspect_question({
        "module": "ziliao",
        "submodule": "比重",
        "question": "W13 R8 题干乙，正常解析",
        "options": {"A": "1", "B": "2", "C": "3", "D": "4"},
        "answer": "A",
        "explanation": "解析。",
    })
    assert res_w13_1["hard_errors"] == []
    assert res_w13_1["soft_flags"] == []

    res_w13_2 = inspect_question({
        "module": "ziliao",
        "submodule": "增长率",
        "question": "W13 独立题干：某市 2024 年 GDP 为 100 亿元，同比增长 5%，问 2023 年？",
        "options": {"A": "1", "B": "2", "C": "3", "D": "4"},
        "answer": "A",
        "explanation": "解析。",
    })
    assert res_w13_2["hard_errors"] == []
    assert res_w13_2["soft_flags"] == []

    # 正常定性概述句不误判 R14
    assert not is_missing_pct_in_stem(
        "2022年3月，我国617种产品中有304种产品产量同比增长。钢材11689万吨，同比下降3.2%。"
    )
    # 正常短微材料资料题不误判 R15
    assert (
        is_ziliao_missing_material(
            "ziliao",
            "2017年，我国天然气消费总量2373亿立方米，同比增长15.8%；全年天然气进口量920亿立方米，同比增长27.5%。我国2016年天然气消费总量约为多少亿立方米？",
            None,
            "定位文字材料第二段可得“2017年，我国天然气消费总量2373亿立方米”",
        )
        is None
    )
    # 逻辑箭头还原不误伤数学算式，也不把“有[图]的降水率”误改成箭头
    math_expl = "【考点：简单加减计算】总排放量[图]废水排放量[图]化学需氧量"
    assert restore_logic_arrows_in_explanation(math_expl) == math_expl
    pct_in_logic = "【考点：推理形式】下雨 → 有[图]的降水率是对的"
    assert restore_logic_arrows_in_explanation(pct_in_logic) == pct_in_logic
    assert strip_spliced_material_prefix("短题干", "解析", "panduan", "逻辑判断") is None
    assert os.path.basename("x") == "x"


def test_content_gate_and_import_questions_enforce_structural_rules(client, monkeypatch):
    from app import db
    from app.api import deps
    from app.services import content_gate

    monkeypatch.setattr(deps, "IMPORT_TOKEN", "tok-integrity")
    bad_pct = {
        "module": "ziliao",
        "submodule": "增长率",
        "question": "2018年，某省GDP为10000亿元，同比增长；问增速？",
        "options": {"A": "1%", "B": "2%", "C": "3%", "D": "4%"},
        "answer": "A",
        "explanation": "解析。",
        "source": "2024真题",
    }
    good_with_tu = {
        "module": "ziliao",
        "submodule": "比重",
        "question": "2022年某市总产值26200万元，同比下降3.28%；其中加工产值5423万元，同比下降12.48%。问2022年占比变化？",
        "options": {"A": "上升1.4个百分点", "B": "上升2.2个百分点", "C": "下降1.4个百分点", "D": "下降2.2个百分点"},
        "answer": "D",
        "explanation": "根据两期比重公式[图]，下降2.2个百分点。故正确答案为D。",
        "source": "2024真题",
    }
    accepted, receipt = content_gate.gate_questions([bad_pct, good_with_tu])
    assert len(accepted) == 1
    assert receipt["rejected"] == [{"id": 0, "rule": "R14_missing_pct"}]
    assert any(f["id"] == 1 and "R18_expl_placeholder_tu" in f["rules"] for f in receipt["flagged"])

    # 直接调用 db.import_questions 也同样拦截 R14，并将 R18 隔离至 disabled=2 待审
    res = db.import_questions([bad_pct, good_with_tu])
    assert res["inserted"] == 1 and res["skipped"] == 1
    conn = db.get_conn()
    row = conn.execute("SELECT disabled FROM questions WHERE question=?", (good_with_tu["question"],)).fetchone()
    assert row is not None and row["disabled"] == 2
    conn.execute("DELETE FROM questions WHERE question=?", (good_with_tu["question"],))
    conn.commit()
    conn.close()


def test_governance_scan_exposes_integrity_summary():
    from app import db

    out = db._governance_scan_uncached()
    assert "integrity_summary" in out
    summary = out["integrity_summary"]
    assert set(summary) == {
        "expl_placeholder_tu",
        "multi_chart_suspect",
        "missing_pct",
        "missing_material",
        "cross_module_mismatch",
        "missing_fill_blanks",
    }
    assert all(isinstance(v, int) and v >= 0 for v in summary.values())


def _fake_png(w: int, h: int) -> bytes:
    import struct

    return b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR" + struct.pack(">II", w, h) + b"\x08\x06\x00\x00\x00"


def test_r24_to_r30_root_cause_normalizers_and_gates(tmp_path):
    # R27: HTML 实体解码、上题答案尾句剥离、题干末尾重复选项剥离
    assert unescape_html_entities("甲&lt;乙&lt;丙") == "甲<乙<丙"
    assert strip_prev_answer_leak("×2=120,因此，本题答案为 D。 1，-2，6，-24，（ ）。") == "1，-2，6，-24，（ ）。"
    # 正常题干含“正确答案为D项的题目”不得误剥
    normal_q = "若全部选C，得分将为1分。那么该项测验中正确答案为D项的题目有多少道？"
    assert strip_prev_answer_leak(normal_q) == normal_q
    assert (
        strip_embedded_options_in_stem(
            "盲动：一败涂地：重起炉灶 A、超速：风驰电掣：按部就班 B、跟风：鹦鹉学舌：真知灼见 C、熬夜：萎靡不振：养精蓄锐 D、传神：生动逼真：洛阳纸贵",
            {
                "A": "超速：风驰电掣：按部就班",
                "B": "跟风：鹦鹉学舌：真知灼见",
                "C": "熬夜：萎靡不振：养精蓄锐",
                "D": "传神：生动逼真：洛阳纸贵",
            },
        )
        == "盲动：一败涂地：重起炉灶"
    )

    # R24: xt `(材料 N)` 粘连剥离 & szt 单空格 `材料①... 问题：` 剥离
    xt_glued = (
        "(材料 1)12345市民服务热线是北京市政府设立的非紧急救助服务，前身是1987年设立的市长电话，通过接听市民来电为群众排忧解难。\n"
        "绿色食品是我国对无污染、安全的、优质的、营养类食品的总称。下列标志属于我国绿色食品标志的是："
    )
    xt_expl = "本题考查生活常识。绿色食品标志由太阳、叶片和蓓蕾三部分组成，象征自然生态。"
    assert strip_spliced_material_prefix(xt_glued, xt_expl, "changshi", "人文常识") == (
        "绿色食品是我国对无污染、安全的、优质的、营养类食品的总称。下列标志属于我国绿色食品标志的是："
    )
    szt_glued = (
        "材料①研究发现，古代北方游牧民族对黄金有着特殊的喜好，女真族建立政权后促进了织金锦的广泛应用并形成织金技术。"
        " 问题：某部门有甲、乙两个科室，甲科室的老王今年52岁，乙科室的小刘今年28岁，互换科室后甲科室平均年龄降低了4岁，问甲科室几人？"
    )
    szt_expl = "将老王和小刘互换科室后，甲科室总年龄降低了52-28=24岁，平均年龄降低了4岁，可知甲科室有6人。"
    assert strip_spliced_material_prefix(szt_glued, szt_expl, "shuliang", "年龄问题").startswith("某部门有甲、乙两个科室")

    # R28: 带年份括号的逻辑填空 + 全角单下划线 ＿
    q_yr = "（2012国考·通用卷）怀特海说：科学研究的概率是999个想法会没有任何结果。可见，好想法的产生不是 的。填入划线部分最恰当的一项是："
    fixed_yr = normalize_logic_fill_blanks(
        "yanyu", "逻辑填空", q_yr, {"A": "随心所欲", "B": "轻而易举", "C": "一蹴而就", "D": "信手拈来"}
    )
    assert "不是________的。" in fixed_yr
    q_fw = "（2017国考）语言中的抽象化能力是处理高级数学问题的＿，但是不少人＿这种观点的可靠性。"
    fixed_fw = normalize_logic_fill_blanks(
        "yanyu", "逻辑填空", q_fw, {"A": "前提 相信", "B": "关键 否认", "C": "条件 赞同", "D": "起点 质疑"}
    )
    assert fixed_fw.count("________") == 2 and "＿" not in fixed_fw

    # R25: 微缩公式图 ≤80x60 误当题干主图
    tiny = tmp_path / "formula-tiny.png"
    tiny.write_bytes(_fake_png(24, 18))
    big = tmp_path / "chart-big.png"
    big.write_bytes(_fake_png(620, 340))
    assert inspect_image_dimensions(str(tiny)) == (24, 18)
    assert is_tiny_formula_stem_hole("shuliang", "第年的维修费用为万元", "/qimg/formula-tiny.png", str(tmp_path)) is True
    assert is_tiny_formula_stem_hole("ziliao", "2024年某市工业总产值统计表", "/qimg/chart-big.png", str(tmp_path)) is False

    # 多图 extra_imgs 存在时，R19 多图疑缺不再触发
    assert parse_images_list("/qimg/chart-big.png", ["/qimg/chart2.png"]) == ["/qimg/chart-big.png", "/qimg/chart2.png"]
    assert is_multi_chart_suspect("ziliao", "/qimg/chart-big.png", "定位图2可知增速为12%") is True
    assert is_multi_chart_suspect("ziliao", "/qimg/chart-big.png", "定位图2可知增速为12%", extra_imgs=["/qimg/chart2.png"]) is False

    # R29: 同模块三边失联/张冠李戴错拼
    assert (
        is_same_module_splice_mismatch(
            "panduan",
            "逻辑判断",
            "材料①为帮助人类解决更根本问题，科学家需要让人工智能重新理解更为深层的社会。众所周知，人工智能的崛起经历了七十余年潮起潮落，其适用场景仍有局限。",
            {
                "A": "约有10%的孕妇患有不同程度的妊娠期牙龈炎，但是她们的胎儿都很健康",
                "B": "孕前口腔检查不如保持良好的口腔卫生行为对孕妇口腔的保护力度大",
                "C": "只有口腔疼痛严重引起感染才易引起流产或早产",
                "D": "因怀孕后的激素变化导致牙龈炎高发",
            },
            "第一步：找出论点和论据。论点：有必要在孕前做好充分的口腔检查。论据：孕妇在妊娠期很容易遇到口腔问题，严重者会导致胎儿畸形甚至流产早产。",
        )
        is True
    )

    # R30: 规范化近似去重键
    k1 = normalized_dedupe_key("（2023国考·副省级）1. 甲乙两人从相距1000米的两地同时出发相向而行，甲速度每分钟60米，几分钟相遇？")
    k2 = normalized_dedupe_key("甲乙两人从相距1000米的两地同时出发相向而行，甲速度每分钟60米，几分钟相遇?")
    assert k1 and k1 == k2


def test_precision_guards_prevent_false_positives_on_prod_edge_cases(tmp_path):
    # 1) 选非题的“故 D 选项正确”、双解法争议题、hs_explanation 警示句不得触发 strict_answer_conflict
    assert (
        strict_answer_conflict({
            "answer": "A",
            "explanation": "A项错误。B项表述正确，故 B 选项正确。C项表述正确，故 C 选项正确。D项表述正确，故 D 选项正确。",
            "hs_explanation": "不能据此选 C。",
        })
        is None
    )
    assert (
        strict_answer_conflict({
            "answer": "B",
            "explanation": "故正确答案为B。解析二：按笔画数选C。故正确答案为C。因此粉笔倾向于答案给B。",
        })
        is None
    )
    assert (
        strict_answer_conflict({
            "answer": "C",
            "explanation": "代入数值计算可得 CF=200。因此，选择D选项。",
        })
        == "D"
    )

    # 2) 常识短导语（九坛八庙/荀子）与定义判断（锚定效应）不得触发 is_same_module_splice_mismatch
    assert (
        is_same_module_splice_mismatch(
            "changshi",
            "历史人文",
            "《首都功能核心区控制性详细规划（街区层面）（2018-2035）》提出，要全面强化老城空间的整体性，加强九坛八庙保护。关于九坛八庙，下列说法中错误的是：",
            {"A": "天坛是明清两代皇帝祭天的地方", "B": "日坛在秋分祭祀太阳神", "C": "地坛位于北京安定门外", "D": "月坛建于明嘉靖年间"},
            "第一步，本题考查人文建筑并选错误项。第二步，明清时代的皇帝每年春分时都会率领文武百官在日坛祭祀太阳神，而非秋分。因此，选择 B 选项。拓展A 项：天坛是明清两代皇帝祭天和祈祷五谷丰收的地方。",
        )
        is False
    )
    assert (
        is_same_module_splice_mismatch(
            "panduan",
            "定义判断",
            "锚定效应是指人们在对某事物做出判断时，容易受最先获得的信息（锚）影响，即使该信息与判断对象并无必然联系，后续判断也会向其靠拢的现象。根据上述定义，下列最能体现锚定效应的是：",
            {"A": "商场把原价标高再打折让顾客觉得划算", "B": "理性比价买菜", "C": "按需购买日用品", "D": "查阅权威评测再下单"},
            "A中虚高原价作为锚影响了顾客对折后价的判断，符合定义。B、C、D均为基于信息的理性决策。",
        )
        is False
    )

    # 3) normalized_dedupe_key：不同选项或不同图形推理配图绝不撞键
    kt1 = normalized_dedupe_key(
        "（2017年国考）第76题从所给的四个选项中，选择最合适的一个填入问号处，使之呈现一定的规律性：",
        {"A": "见图A", "B": "见图B", "C": "见图C", "D": "见图D"},
        image="/qimg/tuxing_gk2017fs_76.png",
        submodule="图形推理",
    )
    kt2 = normalized_dedupe_key(
        "（2019年国考）第76题从所给的四个选项中，选择最合适的一个填入问号处，使之呈现一定的规律性：",
        {"A": "见图A", "B": "见图B", "C": "见图C", "D": "见图D"},
        image="/qimg/tuxing_gk2019sj_76.png",
        submodule="图形推理",
    )
    assert kt1 != kt2
    kd1 = normalized_dedupe_key(
        "破窗效应是指环境中的不良现象如果被放任存在，会诱使人们仿效甚至变本加厉的现象。根据上述定义，下列最能体现破窗效应的是：",
        {"A": "选项甲一", "B": "选项乙一", "C": "选项丙一", "D": "选项丁一"},
    )
    kd2 = normalized_dedupe_key(
        "破窗效应是指环境中的不良现象如果被放任存在，会诱使人们仿效甚至变本加厉的现象。根据上述定义，下列最能体现破窗效应的是：",
        {"A": "选项甲二", "B": "选项乙二", "C": "选项丙二", "D": "选项丁二"},
    )
    assert kd1 != kd2

    # 4) 解析依赖资料/表格时，strip_spliced_material_prefix 不得剥离真实材料
    assert (
        strip_spliced_material_prefix(
            "(材料 1)请阅读以下资料，回答第46至50题。资料1：2017年中国对美国主要进出口商品统计表，涵盖带壳花生与乳制品。\n2017年中国对带壳花生、乳制品和货车征收的关税分别比美国相应的关税低多少？",
            "定位资料4可得，中国对带壳花生的关税比美国低，故正确答案为D。",
            "yanyu",
            "语句表达",
        )
        is None
    )

    # 5) 双解法上题答案泄漏：有真题干则剥干净，若仅剩“方法二：...”则不产出残缺解析题干
    dual_ok = (
        "解析一：得 x=9.6%，因此，本题答案为 A 选项。"
        "解析二：解得 x=9.6，因此，本题答案为 A 选项。 甲乙丙丁四人做手工纸盒，已知甲乙丙三人平均每人做了28个，问丁做了几个？"
    )
    assert strip_prev_answer_leak(dual_ok).startswith("甲乙丙丁四人做手工纸盒")
    dual_dump = "所以至少买298瓶，因此，本题答案为 B 选项。方法二：代入排除法，题干问最少，将 A 代入得345<347。"
    assert strip_prev_answer_leak(dual_dump) == dual_dump

    # 6) 微缩图在完整常识/言语题上不误判挖空，仅在真缺数或挤掉图示时拦截
    tiny = tmp_path / "tiny.png"
    tiny.write_bytes(_fake_png(30, 19))
    assert is_tiny_formula_stem_hole("changshi", "唯物辩证法认为，“发展”的实质是（ ）。", "/qimg/tiny.png", str(tmp_path)) is False
    assert is_tiny_formula_stem_hole("changshi", "如图所示，电源电压保持不变，先闭合开关，下列分析错误的是（ ）。", "/qimg/tiny.png", str(tmp_path)) is True
    assert is_tiny_formula_stem_hole("shuliang", "5个足球队进行单循环比赛，第一名全胜，问第二名比第四名多几分？", "/qimg/tiny.png", str(tmp_path), require_hole_signal=True) is False

    # 7) 细长公式条（宽>80 高<=55）：资料缺表/几何挤图/公式多空必拦截，单化学式/宽图推/文字资料公式保留
    strip_chem = tmp_path / "ext-strip.png"
    strip_chem.write_bytes(_fake_png(220, 32))
    strip_ziliao = tmp_path / "ext-zformula.png"
    strip_ziliao.write_bytes(_fake_png(102, 48))
    strip_math_f = tmp_path / "formula-wide.png"
    strip_math_f.write_bytes(_fake_png(142, 18))
    wide_diag = tmp_path / "ext-tuxing600.png"
    wide_diag.write_bytes(_fake_png(600, 60))

    # 几何“如图所示”但主图仅为 220x32 公式条 → 拦截挤图
    assert is_tiny_formula_stem_hole("shuliang", "如图所示，梯形ABCD中AB平行CD，求面积。", "/qimg/ext-strip.png", str(tmp_path)) is True
    # 单化学方程式（未引用“如图”）→ 保留可解
    assert is_tiny_formula_stem_hole("changshi", "水煤气变换反应（）是重要反应，该反应为放热反应，下列说法正确的是：", "/qimg/ext-strip.png", str(tmp_path)) is False
    # 宽条图推 600x60 → 保留
    assert is_tiny_formula_stem_hole("panduan", "下列5个图形中，与其他4个规律不同的是：", "/qimg/ext-tuxing600.png", str(tmp_path)) is False
    # 数量 formula-*.png 142x18 → 拦截
    assert is_tiny_formula_stem_hole("shuliang", "某次会议每分钟退出人数满足，（）", "/qimg/formula-wide.png", str(tmp_path)) is True
    # 资料缺表但仅挂 102x48 离结比公式条 → 细长条不算统计表，识别为缺材料
    assert (
        is_ziliao_missing_material(
            "ziliao",
            "材料 问题：2023年1季度，全国婚姻登记离结比（离结比）较上年同期约：",
            "/qimg/ext-zformula.png",
            "定位统计表可得：2023年1季度...",
            qimg_dir=str(tmp_path),
        )
        == "ziliao_missing_table_or_chart"
    )
    # 纯文字资料 + 定义公式条（题干自带完整文字数据且解析定位文字材料）→ 保留
    assert (
        is_ziliao_missing_material(
            "ziliao",
            "2023年，我国企业发明专利产业化平均收益金额为829.6万元/件，较上年增长3.8%。其中，内资企业为811.4万元/件，民营企业为850万元/件。问2022年收益金额？",
            "/qimg/ext-zformula.png",
            "定位文字材料第一段可得：2023年收益金额为829.6万元/件，增长3.8%。",
            qimg_dir=str(tmp_path),
        )
        is None
    )


def test_xt_zhenti_parse_extracts_material_images_resets_material_and_keeps_html(tmp_path):
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "xt_zhenti_parse",
        os.path.join(os.path.dirname(__file__), "..", "scripts", "xt_zhenti_parse.py"),
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    md = tmp_path / "sample.md"
    md.write_text(
        """---
试卷: 2025年国考测试卷
年份: 2025
地区: 国考
---
## 材料 1
2024年某省出口额同比变化如下表与图：
<table><tr><th>年份</th><th>出口额</th></tr><tr><td>2024</td><td>100亿</td></tr></table>
<img src="../90-图片/mat_chart1.png" />
<img src="../90-图片/mat_chart2.png" />

### 第 1 题 <sub>qid 1001 · 增长率</sub>
2024年出口额比上年增长多少？
- **A**. 10%
- **B**. 20%
- **C**. 30%
- **D**. 40%
**答案**: B
查表可得增长20%。

## 第 2 题 <sub>qid 1002 · 逻辑填空</sub>
二氧化碳(CO<sub>2</sub>)面积达10m<sup>2</sup>，令人<u> </u>。
- **A**. 惊叹
- **B**. 困惑
- **C**. 茫然
- **D**. 欣喜
**答案**: A
解析正文。
""",
        encoding="utf-8",
    )
    _, qs = mod.parse_file(str(md))
    assert len(qs) == 2
    q1, q2 = qs[0], qs[1]
    assert "| 年份 | 出口额 |" in q1["material"]
    assert q1["images"] == ["90-图片/mat_chart1.png", "90-图片/mat_chart2.png"]
    # 第 2 题为二级标题独立题，严禁粘连前面材料和材料图片！
    assert q2["material"] == ""
    assert q2["images"] == []
    assert "CO₂" in q2["stem"]
    assert "10m²" in q2["stem"]
    assert "________" in q2["stem"]


def test_missing_required_figure_tuxing_reclassify_and_multiline_glued_strip():
    # 1. 全模块缺图/缺表拦截，同时零误杀文字描述图、文字型图推、内联数据表及正常含“示意图”题干
    assert (
        is_missing_required_figure(
            "changshi",
            "历史人文",
            "右图为第二次世界大战中某著名战役的示意图，下列关于这一战役的说法错误的是：",
            {"A": "1944年6月", "B": "英吉利海峡", "C": "规模最大", "D": "协约国"},
            None,
        )
        == "missing_figure"
    )
    assert (
        is_missing_required_figure(
            "panduan",
            "图形推理",
            "空缺图形应该是？",
            {"A": "上图第一项", "B": "上图第二项", "C": "上图第三项", "D": "上图第四项"},
            None,
        )
        == "tuxing_missing_image"
    )
    assert (
        is_missing_required_figure(
            "panduan",
            "逻辑判断",
            "某密闭容器内反应前后各物质质量如下表所示，下列说法正确的是：",
            {"A": "甲", "B": "乙", "C": "丙", "D": "丁"},
            None,
        )
        == "missing_table"
    )
    # 保留：含【图：...】文字描述、江苏字符型图推、内联“数据：...”文本表、正常词“逃生示意图”
    assert (
        is_missing_required_figure(
            "changshi",
            "物理",
            "如图所示，在一个装着水的杯子里放进一块冰。【图：一个装满水的杯子，水面上漂浮着一块冰】",
            {"A": "上升", "B": "下降", "C": "先升后降", "D": "不变"},
            None,
        )
        is None
    )
    assert (
        is_missing_required_figure(
            "panduan",
            "图形推理",
            "ddad7757KKLK",
            {"A": "ssds2332LLJL", "B": "pppe9919QQEQ", "C": "zzvz9929GGHG", "D": "kksk2282PPPG"},
            None,
        )
        is None
    )
    assert (
        is_missing_required_figure(
            "changshi",
            "物理",
            "根据下表中几种常见的储能介质的数据，最佳选用（ ）。数据：结晶水合物 CaCl2·6H2O：熔点29℃、吸热0.172；Na2SO4：熔点32℃",
            {"A": "CaCl2·6H2O", "B": "Na2SO4", "C": "C", "D": "D"},
            None,
        )
        is None
    )
    assert (
        is_missing_required_figure(
            "yanyu",
            "细节理解",
            "乡村民宿客房应当配备逃生示意图和必要的消防器材。下列说法正确的是：",
            {"A": "A", "B": "B", "C": "C", "D": "D"},
            None,
        )
        is None
    )

    # 2. 无图错分进“判断推理/图形推理”的类比推理与逻辑判断归正；错拼题隔离
    assert detect_canonical_module(
        "panduan",
        "正方形：立方体",
        "第一步：判断题干词语间的逻辑关系。正方形和立方体都可以通过边长确定形状。",
        options={"A": "三角形：棱形", "B": "直线：平面", "C": "圆：球", "D": "四边形：八面体"},
        submodule="图形推理",
        image=None,
    ) == ("reclassify", "panduan", "类比推理")
    assert detect_canonical_module(
        "panduan",
        "(材料 1)茶叶行业是中国传统的特色行业之一，2021年全国茶叶出口量36.94万吨。",
        "第一步：判断题干词语间逻辑关系。“纸张”可以“折叠”成“纸鹤”。",
        options={"A": "手链：珠子：装饰", "B": "玉镯：玉石：开采", "C": "中国结：红绳：编扎", "D": "火柴盒：火柴：摩擦"},
        submodule="图形推理",
        image=None,
    ) == ("disable_mismatch", None, None)

    # 3. 多行题干、类比短题干、带图图推模板问句的 `(材料 N)` 粘连剥离
    bike_prefix = (
        "(材料 1)在环太湖自行车比赛中，冲刺阶段排在前四位的是甲、乙、丙、丁四名选手（如图，圆圈表示选手），"
        "他们来自江苏、上海、浙江和安徽。\n（1）江苏选手在选手丙的东南面；\n（2）上海选手骑蓝色车。"
    )
    assert (
        strip_spliced_material_prefix(
            bike_prefix + "\n元宇宙：虚拟性",
            "第一步：判断题干词语间逻辑关系。元宇宙一定具有虚拟性，二者是必然属性对应关系。",
            "panduan",
            "类比推理",
            options={"A": "实验：前瞻性", "B": "决策：可行性", "C": "宣传：普遍性", "D": "总结：概括性"},
        )
        == "元宇宙：虚拟性"
    )
    multi_stem = (
        "“露从今夜白，月是故乡明。”唐代诗人杜甫这一千古名句表达了诗人在秋天对故乡的思念。"
        "有学者称，秋天人们更容易产生思乡情绪。\n以下哪项如果为真，最能支持上述学者的观点？"
    )
    assert (
        strip_spliced_material_prefix(
            bike_prefix + "\n" + multi_stem,
            "第一步：找出论点和论据。论点：秋天人们更容易产生思乡情绪。论据：杜甫诗句表达秋天对故乡的思念。",
            "panduan",
            "逻辑判断",
        )
        == multi_stem
    )
    tuxing_q = (
        "(材料 1)在400米跑比赛中，罗、方、许、吕、田、石6人被分在一组。\n（1）田和石的赛道相邻；\n"
        "请从所给的四个选项中，选出最恰当的一项填入问号处，使之呈现一定的规律性。"
    )
    assert (
        strip_spliced_material_prefix(
            tuxing_q,
            "元素组成不同，考虑数量规律，题干图形交点数分别为3、4、5、6、7。",
            "panduan",
            "图形推理",
            image="/qimg/16edfdb551f8fb8.png",
        )
        == "请从所给的四个选项中，选出最恰当的一项填入问号处，使之呈现一定的规律性。"
    )
    # 真正依赖材料的题绝不误剥
    assert (
        strip_spliced_material_prefix(
            bike_prefix + "\n如果丙所骑自行车是白色，则可以推出以下哪项？",
            "第一步：分析题干条件。（1）江苏选手在丙东南面；（2）上海选手骑蓝色车。",
            "panduan",
            "逻辑判断",
        )
        is None
    )
    # 合法多段篇章阅读（第一段与第二段同主题或序号续接 ①→②）绝不误切！
    assert (
        strip_spliced_material_prefix(
            "(材料 3)①今天，世界上超过15亿人使用筷子进餐。\n②但是在古代中国，筷子并不是主要取食工具，最早的是匕。",
            "填入画横线部分最恰当的一项是古代中国筷子与匕的演变。",
            "yanyu",
            "逻辑填空",
        )
        is None
    )


def test_r31_r32_option_pct_chart_displacement_and_dangxuan_conflicts(tmp_path):
    # 1) R14 选项缺失百分数
    assert (
        is_missing_pct_in_options(
            "ziliao",
            {
                "A": "由综合类排口排放的总磷占所有排口排放总磷的以下",
                "B": "生活类排口多于工业类排口",
                "C": "排口总数超过100个",
                "D": "平均排放量高于去年",
            },
        )
        is True
    )
    assert (
        is_missing_pct_in_options(
            "ziliao",
            {"A": "占总磷的75%以下", "B": "增长超过10%", "C": "下降不到5个百分点", "D": "约占一半"},
        )
        is False
    )

    # 2) R15 扩展：缺图结构图标题 + 仅含选项图（#6601229） + 仅含小题趋势图（#6582038）
    assert (
        is_ziliao_missing_material(
            "ziliao",
            "(材料 2)某总公司下属3个分公司职工意愿调查结构图\n根据该总公司所属3个分公司职工意愿调查结构的情况，下列说法正确的是：",
            None,
            "定位饼图可得三个分公司的比例分布。",
        )
        == "ziliao_missing_table_or_chart"
    )
    opt_pie = tmp_path / "opt-pie.png"
    opt_pie.write_bytes(_fake_png(671, 348))
    assert (
        is_ziliao_missing_material(
            "ziliao",
            "以下哪项最能准确描述2016年生活服务电商市场中，三个不同细分市场交易规模同比增量的比例关系？",
            "/qimg/opt-pie.png",
            "定位表格可得三个细分市场增量。",
            qimg_dir=str(tmp_path),
            options={"A": "A", "B": "B", "C": "C", "D": "D"},
        )
        == "ziliao_option_chart_only"
    )
    trend_small = tmp_path / "trend-small.png"
    trend_small.write_bytes(_fake_png(290, 169))
    assert (
        is_ziliao_missing_material(
            "ziliao",
            "2023年上半年全国规模以上工业发电量41680亿千瓦时，同比增长3.8%。以下折线图反映了2023年3—6月哪一指标变化趋势？",
            "/qimg/trend-small.png",
            "定位统计图可得3-6月日均发电量趋势。",
            qimg_dir=str(tmp_path),
        )
        == "ziliao_question_chart_only"
    )
    # 完整大图（高 >=500）不误判为仅选项图/仅趋势图
    full_composite = tmp_path / "full-comp.png"
    full_composite.write_bytes(_fake_png(700, 620))
    assert (
        is_ziliao_missing_material(
            "ziliao",
            "以下哪项最能准确描述2016年三个不同细分市场比例关系？",
            "/qimg/full-comp.png",
            "定位表格可得。",
            qimg_dir=str(tmp_path),
            options={"A": "A", "B": "B", "C": "C", "D": "D"},
        )
        is None
    )

    # 3) R31 孤立母材料缺失：言语篇章阅读 & 判断推理一拖五（排除独立对话真假推理）
    assert (
        is_missing_parent_material("yanyu", "细节理解", "对作者在第2段表达的观点理解不正确的是：", "定位第2段。")
        == "yanyu_orphan_passage"
    )
    assert (
        is_missing_parent_material(
            "panduan",
            "分析推理",
            "（2020国考·地市级）下列各部门办公楼按照从前到后的顺序排列，哪项符合上述要求？",
            "第一步：分析题干条件。（1）行政部在前；（2）财务部在后。",
        )
        == "panduan_orphan_material"
    )
    # 独立真假话对话题、独立前提翻译题与多逗号独立位置题不得误判
    assert (
        is_missing_parent_material(
            "panduan",
            "逻辑判断",
            "小张：不是我。小李：是小王。小王：不是我。只有一个人说的是真话，是谁做的？",
            "第一步：分析题干条件。（1）小张非；（2）小王。",
        )
        is None
    )
    assert (
        is_missing_parent_material(
            "panduan",
            "逻辑判断",
            "实践证明，当法律法规存在薄弱环节，数字生活就无法安定有序。坚持把法治作为基础性手段，数字红利才能充分释放。由此可以推出：",
            "第一步：分析题干条件。（1）薄弱→无法安定；（2）充分释放→法治。",
        )
        is None
    )
    assert (
        is_missing_parent_material(
            "panduan",
            "分析推理",
            "老鼠在猫的左边，狗在老鼠右边，老鼠正上方有只黄鹂，狗的正上方有只喜鹊，下列位置关系正确的是：",
            "第一步：分析题干条件。（1）鼠在猫左；（2）狗在鼠右。",
        )
        is None
    )

    # 4) R32 合成类比推理题解析与选项脱节
    assert (
        is_synthetic_leibi_expl_mismatch(
            "panduan",
            "类比推理",
            "板蓝根叶含质:割叶沤制打靛:染靛蓝土布用料。请选出与题干逻辑关系最为相似的一项。",
            {
                "A": "茶树叶含汁:采叶揉捻发酵:泡红茶饮品用料",
                "B": "大豆粒含油:脱壳压榨精炼:炒蔬菜烹饪用料",
                "C": "棉花絮含纤:采摘弹松纺纱:织纯棉布匹用料",
                "D": "竹子秆含浆:砍伐蒸煮打浆:造宣纸书写用料",
            },
            "题干呈现工艺流程关系。棉花、大豆、木材均属于常见原料但未体现该特征。",
        )
        is False
    )
    assert (
        is_synthetic_leibi_expl_mismatch(
            "panduan",
            "类比推理",
            "板蓝根叶含质:割叶沤制打靛:染靛蓝土布用料。请选出与题干逻辑关系最为相似的一项。",
            {
                "A": "茶树叶含汁:采叶揉捻发酵:泡红茶饮品用料",
                "B": "大豆粒含油:脱壳压榨精炼:炒蔬菜烹饪用料",
                "C": "甘蔗茎含糖:压榨熬煮结晶:制红糖甜品用料",
                "D": "蚕茧丝含蛋白:煮茧抽丝织绸:裁丝绸衣料用材",
            },
            "题干呈现特定逻辑关系。汽车、飞机、轮船均为交通工具，与题干不符。",
        )
        is True
    )

    # 5) R17 扩展：句首 X项...当选冲突 + 单选答案实为多选冲突，且不误伤 #274925 / #412398 / #329774
    assert (
        strict_answer_conflict({
            "answer": "A",
            "explanation": "B项表述正确，排除；C项文段并未明确指出非洲没有老龄化，选项表述错误，当选；D项表述正确，排除。",
        })
        == "C"
    )
    assert (
        strict_answer_conflict({
            "answer": "A",
            "explanation": "A项当选；B项当选；D项当选。故正确答案为 ABD。",
        })
        == "ABD"
    )
    # 对比句“力度强于A项，当选”不得误判
    assert (
        strict_answer_conflict({
            "answer": "D",
            "explanation": "D项拆桥削弱，力度强于A项他因削弱，当选。",
        })
        is None
    )
    # 含“A项：B项：D项：无法切出，当选”不得跨项误捕获 A
    assert (
        strict_answer_conflict({
            "answer": "D",
            "explanation": "A项：B项：D项：无法切出，当选。",
        })
        is None
    )
    # 原解析同时写了 B项当选 与 D项当选（已认可标准答案 D）不得误判
    assert (
        strict_answer_conflict({
            "answer": "D",
            "explanation": "B项：与题干一致，当选；D项：位置1和9相同；位置2和6相同，与题干一致，当选。",
        })
        is None
    )


def test_r31_and_r15_catch_author_emphasis_yanyu_and_ziliao_info_orphans():
    # R31 扩展：言语孤立篇章题（作者特别强调/作者认为）
    assert (
        is_missing_parent_material(
            "yanyu",
            "逻辑判断",
            "关于订单农业购销合同缺乏约束力的原因，作者特别强调的是：",
            "原文强调订单农业难以推行...",
        )
        == "yanyu_orphan_passage"
    )
    assert (
        is_missing_parent_material(
            "yanyu",
            "细节理解",
            "作者认为影响载人空间站发射和运行安全的最大因素在于",
            "定位文章第三段可得...",
        )
        == "yanyu_orphan_passage"
    )
    # 完整长文段中含“作者认为”不得误杀
    assert (
        is_missing_parent_material(
            "yanyu",
            "中心理解",
            "近年来，我国大力发展数字经济，推动制造业向智能化、绿色化转型升级。数字技术不仅提升了生产效率，还重塑了产业链协同模式。作者认为，未来推动经济高质量发展的核心在于：",
            "文段重点强调数字技术推动制造业转型。",
        )
        is None
    )
    # R15 扩展：资料分析缺失图表但题干以“关于…，以下信息能够从上述资料中推出”或“以下信息中，能够从上述资料中推出”开头
    assert (
        is_ziliao_missing_material(
            "ziliao",
            "关于2018年4月手机产量前12位的省市手机产量，以下信息能够从上述资料中推出的有几条？ ①2018年1~4月，有3个省市...",
            None,
            "全国56479.3万部...",
        )
        == "ziliao_missing_text_material"
    )
    assert (
        is_ziliao_missing_material(
            "ziliao",
            "以下信息中，能够从上述资料中推出的有几条？ ①2017年3月，国内手机市场上市新机型100多款 ②2018年3月...",
            None,
            "材料未给2017年3月数据...",
        )
        == "ziliao_missing_text_material"
    )




