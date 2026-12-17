"""共享题库入库规范化与质检引擎（app.services.qbank_integrity）单元测试。"""
import os

from app.services.qbank_integrity import (
    detect_canonical_module,
    inspect_question,
    is_missing_pct_in_stem,
    is_ziliao_missing_material,
    normalize_logic_fill_blanks,
    normalize_question,
    restore_logic_arrows_in_explanation,
    strip_spliced_material_prefix,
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

