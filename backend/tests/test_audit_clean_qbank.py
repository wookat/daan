"""Task 6 回归测试：题库脏数据审计与安全清洗脚本（audit_and_clean_qbank.py）。"""
import sqlite3

from scripts.audit_and_clean_qbank import (
    classify_changshi_defect,
    is_missing_pct_in_stem,
    is_ziliao_missing_material,
    restore_logic_arrows_in_explanation,
    run_cleanup,
)


def test_is_missing_pct_in_stem_catches_real_defects_without_false_positives():
    # 真实受损题（来自站内高频纠错）
    assert is_missing_pct_in_stem(
        "(材料 3)2018年，财产险业务原保险保费收入10770.08亿元，同比增长；人身险原保险保费收入27246.54亿元，同比下降；"
    )
    assert is_missing_pct_in_stem(
        "(材料 4)对“公共场所控烟状况改善效果”问题的调查结果显示：的受访市民表示效果明显，的表示效果一般。"
    )
    assert is_missing_pct_in_stem(
        "2014年，国家下拨农村义务教育经费保障资金为878.97亿元，2013、2014年依次增长、。"
    )
    assert is_missing_pct_in_stem(
        "已知客户接受方案A的概率为。如果接受方案A，则接受方案B的概率为，反之为。"
    )
    assert is_missing_pct_in_stem(
        "CIER指数用来反映就业市场景气程度，其计算方法是：。2018年第三季度，招聘需求人数环比下降，求职申请"
    )
    assert is_missing_pct_in_stem(
        "小李和小王分别从A、B两地同时出发相向而行，过了20分钟，小李的速度提高，小王的速度提高。"
    )

    # 正常完整题不得误判
    assert not is_missing_pct_in_stem(
        "2022年，我国国内废钢资源总供应量2.62亿吨，同比下降3.28%。其中，加工废钢约5423.61万吨，同比下降12.48%。"
    )
    assert not is_missing_pct_in_stem(
        "2024年，某市树木修剪养护行业收入1.728亿元，同比增长28%。备案养护企业69家，同比增加23家（2023年为46家）。"
    )
    assert not is_missing_pct_in_stem(
        "2024年，该省新能源产量实现大幅增长，成为拉动经济的新引擎。"
    )
    # 定性概述句（无前置逗号数值且全文已有正常百分数）不得误判
    assert not is_missing_pct_in_stem(
        "2022年3月，我国617种产品中有304种产品产量同比增长。钢材11689万吨，同比下降3.2%；水泥18655万吨，下降5.6%。"
    )
    assert not is_missing_pct_in_stem(
        "2020年，G省科技经费投入力度持续加大。全省共投入研究与试验发展经费3479.88亿元，比上年增长12.3%。但受新冠肺炎疫情等因素影响，财政科技支出比上年下降。全省财政科学技术支出为955.73亿元，同比下降18.2%。"
    )


def test_is_ziliao_missing_material_distinguishes_broken_and_complete():
    # 缺失统计图/表且无图
    assert (
        is_ziliao_missing_material(
            "ziliao",
            "2019年，中国IC先进封装市场规模约为多少亿元?",
            None,
            "定位统计图可得：2019年中国IC封装市场规模为2349.7亿元",
        )
        == "ziliao_missing_table_or_chart"
    )
    # 缺文字材料短题干
    assert (
        is_ziliao_missing_material(
            "ziliao",
            "与2019年相比，2020年占全行业收入比重上升的是：",
            None,
            "定位材料第二段至第五段可得：2020年软件产品...",
        )
        == "ziliao_missing_text_material"
    )
    # 数量题错分实为缺失统计表资料题
    assert (
        is_ziliao_missing_material(
            "shuliang",
            "2015年第三季度，有（ ）个周五进口铁矿石国内港口总库存多于上个周五。",
            None,
            "定位统计表可知2015年第三季度各周五进口铁矿石国内港口总库存。",
        )
        == "shuliang_missing_chart"
    )
    # 有完整文字材料的纯文字资料分析题不得误判
    assert (
        is_ziliao_missing_material(
            "ziliao",
            "根据下列材料回答问题。2024年，某市树木修剪养护行业收入1.728亿元，同比增长28%。备案养护企业69家，同比增加23家（2023年为46家）；全年修剪树木51.84万株，同比增长20%。问题：2024年该市备案养护企业数量同比增长率为：",
            None,
            "2024年该市备案养护企业69家，2023年为46家，增长率23/46=50%。",
        )
        is None
    )
    # 短自包含微材料（题干自带足够数据且无图表依赖）不得误判
    assert (
        is_ziliao_missing_material(
            "ziliao",
            "2017年，我国天然气消费总量2373亿立方米，同比增长15.8%；全年天然气进口量920亿立方米，同比增长27.5%。我国2016年天然气消费总量约为多少亿立方米？",
            None,
            "定位文字材料第二段可得“2017 年，我国天然气消费总量 2373 亿立方米”",
        )
        is None
    )
    # 以“以下信息，可从资料中推出”开头的缺材料长题干必须判缺材料
    assert (
        is_ziliao_missing_material(
            "ziliao",
            "以下信息，可从资料中推出的有几条： ①2012-2016年，每年“一带一路”沿线国家对外贸易占全球份额均低于上年水平②2016年东南亚“一带一路”沿线国家GDP占全球GDP的比重在4%-6%之间 ③人口最多的2个国家进出口总额均未排进前三",
            None,
            "",
        )
        == "ziliao_missing_text_material"
    )
    # 错归入 ziliao 的法律常识题不得被误判为“资料分析缺材料”
    assert (
        is_ziliao_missing_material(
            "ziliao",
            "经营烤鸭店的王某因卫生不达标，被当地县卫生监督部门罚款1000元，王某不服，欲提起行政复议。下列说法正确的是（ ）。",
            None,
            "【正确率 60%｜考点：行政法】本题考查法律常识。根据《行政复议法》规定...",
        )
        is None
    )
    # 已附统计图配图不得误判
    assert (
        is_ziliao_missing_material(
            "ziliao",
            "材料 问题：2020年全国粮食产量同比增长率为：",
            "/qimg/chart_ok.png",
            "定位统计图可得：2020年...",
        )
        is None
    )


def test_classify_changshi_defect_separates_splice_mismatch_and_clean_reclassify():
    # 题干是人工智能人才，解析却是股票期货常规翻译 → 错拼下架
    act, mod, sub = classify_changshi_defect(
        "人工智能近些年的快速发展与行业人才的需求特点，导致人工智能人才出现了巨大缺口。据数据显示，中国人工智能人才缺口已超过500万。",
        "【正确率 85%｜考点：常规翻译】\n第一步：翻译题干。\n①选购股票[图]-投资期货；\n②投资邮票[图]投资期货；",
    )
    assert act == "disable_mismatch" and mod is None

    # 题干和解析完全一致，只是被错分进常识的判断推理题 → 归正分类
    act2, mod2, sub2 = classify_changshi_defect(
        "城市停车难问题日益凸显，某市今年5月上线了“智慧停车”服务模块。APP研发商称市民使用这项服务可以直接查询目的地车位并节约时间，但实际拥堵并未缓解。以下哪项如果为真，最能解释上述现象？",
        "【正确率 92%｜考点：原因解释】\n第一步：找出题干矛盾。\nAPP研发商称通过使用智能APP可以节约停车时间，但实际拥堵并未缓解。",
    )
    assert (act2, mod2, sub2) == ("reclassify", "panduan", "逻辑判断")

    # 正常法律常识题 → 保持不变
    act3, mod3, sub3 = classify_changshi_defect(
        "下列选项中，构成法律上的不作为犯罪的是：",
        "【正确率 50%｜考点：刑法】本题考查法律常识。不作为是指行为人在能够履行自己应尽义务的情况下不履行该义务。",
    )
    assert (act3, mod3, sub3) == ("keep", None, None)

    # 题干前面错拼了无关阅读文章 + "\n问题：真实完整题干" → 判为可剥离前缀归正或独立动作
    from scripts.audit_and_clean_qbank import strip_spliced_material_prefix

    spliced_q = (
        "近日，特拉维夫大学宣布该学校实验室3D打印出了一颗“心脏”，该心脏不仅具有外形，还有细胞、血管和其他支撑结构，甚至可以像心脏一样收缩。\n"
        "问题：丙地为甲、乙两地之间高速公路上的一个测速点，其与甲地之间的距离是与乙地之间距离的一半。A、B两车分别从甲地和乙地同时出发匀速相向而行，第一次迎面相遇的位置距离丙地500米，问第二次相遇的位置一定："
    )
    spliced_e = (
        "【正确率 35%｜考点：相遇追及】\n"
        "第一次相遇地点距离丙地500米分为两种情况，分别为相遇点在甲丙之间和在乙丙之间。如果相遇点在甲丙之间，说明此时B车路程超过A车的2倍。"
    )
    stripped = strip_spliced_material_prefix(spliced_q, spliced_e, "shuliang", "行程问题")
    assert stripped is not None
    assert stripped.startswith("丙地为甲、乙两地之间高速公路上的一个测速点")
    assert "特拉维夫" not in stripped


def test_restore_logic_arrows_only_touches_logic_translation():
    src = "【正确率 85%｜考点：常规翻译】\n第一步：翻译题干。\n①选购股票[图]-投资期货；\n②投资邮票[图]投资期货；\n（3）[图]丙第三天在南岗亭[图][图]丁在北岗亭；"
    fixed = restore_logic_arrows_in_explanation(src)
    assert "①选购股票 → -投资期货；" in fixed
    assert "②投资邮票 → 投资期货；" in fixed
    assert "（3）¬丙第三天在南岗亭 → ¬丁在北岗亭；" in fixed

    # 数学算式中的 [图] 不误改成箭头
    math_expl = "【考点：简单加减计算】总排放量[图]废水排放量[图]化学需氧量"
    assert restore_logic_arrows_in_explanation(math_expl) == math_expl


def test_run_cleanup_dry_run_and_apply_with_backup(tmp_path):
    db_file = tmp_path / "test.db"
    conn = sqlite3.connect(db_file)
    conn.execute(
        """CREATE TABLE questions (
            id INTEGER PRIMARY KEY, module TEXT, submodule TEXT, question TEXT UNIQUE,
            options TEXT, answer TEXT, explanation TEXT, hs_explanation TEXT,
            image TEXT, disabled INTEGER DEFAULT 0, import_batch TEXT, tag3 TEXT
        )"""
    )
    conn.execute(
        """CREATE TABLE question_reports (
            id INTEGER PRIMARY KEY AUTOINCREMENT, created_at REAL, question_id INTEGER,
            uid TEXT, reason TEXT, detail TEXT, status TEXT DEFAULT 'open',
            note TEXT, handled_at REAL
        )"""
    )
    # 1: 缺百分数资料题
    conn.execute(
        "INSERT INTO questions VALUES (1,'ziliao','增长','2018年收入100亿元，同比增长；','{}','A','解析',NULL,NULL,0,'xt-20261117','ZL-01')"
    )
    # 2: 正常资料题
    conn.execute(
        "INSERT INTO questions VALUES (2,'ziliao','增长','2024年某市总收入100亿元，同比增长10%，2023年为90.9亿元，2022年为80亿元。问题：2024年增量约为多少亿元？','{}','B','增量约9.1亿元',NULL,NULL,0,'szt','ZL-01')"
    )
    # 3: 常识错拼题
    conn.execute(
        "INSERT INTO questions VALUES (3,'changshi','科技','人工智能人才缺口超过500万，高校教育不能缺位。','{}','B','【正确率 85%｜考点：常规翻译】第一步：翻译题干。①选购股票[图]-投资期货；',NULL,NULL,0,'szt','CS-01')"
    )
    # 4 & 5: 已有完整真题 + 常识中带无关前缀的同题错拼副本（剥离后若直接 UPDATE 会撞 UNIQUE(question)，应自动下架副本）
    clean_q = "丙地为甲、乙两地之间高速公路上的一个测速点，其与甲地之间的距离是与乙地之间距离的一半。A、B两车分别从甲地和乙地同时出发匀速相向而行，第一次迎面相遇的位置距离丙地500米，问第二次相遇的位置一定："
    spliced_dup = (
        "近日，特拉维夫大学宣布该学校实验室3D打印出了一颗“心脏”，该心脏不仅具有外形，还有细胞、血管和其他支撑结构，甚至可以像心脏一样收缩。\n"
        "问题：" + clean_q
    )
    expl_dup = "【正确率 35%｜考点：相遇追及】\n第一次相遇地点距离丙地500米分为两种情况，分别为相遇点在甲丙之间和在乙丙之间。如果相遇点在甲丙之间，说明此时B车路程超过A车的2倍。"
    conn.execute(
        "INSERT INTO questions VALUES (4,'shuliang','行程问题',?,'{}','A',?,NULL,NULL,0,'szt','SL-01')",
        (clean_q, expl_dup),
    )
    conn.execute(
        "INSERT INTO questions VALUES (5,'changshi','科技',?,'{}','A',?,NULL,NULL,0,'szt','CS-01')",
        (spliced_dup, expl_dup),
    )
    conn.execute("INSERT INTO question_reports (created_at, question_id, reason, detail, status) VALUES (1, 1, '题干或选项错字', '没增长率', 'open')")
    conn.commit()
    conn.close()

    # dry-run 不改库
    rep_dry = run_cleanup(str(db_file), apply=False, resolve_reports=True)
    assert rep_dry["disabled_missing_pct"] == 1
    assert rep_dry["disabled_changshi_mismatch"] == 1
    assert rep_dry["disabled_changshi_duplicate_after_strip"] == 1
    conn = sqlite3.connect(db_file)
    assert conn.execute("SELECT disabled FROM questions WHERE id=1").fetchone()[0] == 0
    assert conn.execute("SELECT status FROM question_reports WHERE question_id=1").fetchone()[0] == "open"
    conn.close()

    # apply 落库并建备份表 + 闭环对应纠错（不触发 UNIQUE 冲突）
    rep_apply = run_cleanup(str(db_file), apply=True, resolve_reports=True)
    assert rep_apply["disabled_missing_pct"] == 1
    assert rep_apply["disabled_changshi_duplicate_after_strip"] == 1
    conn = sqlite3.connect(db_file)
    assert conn.execute("SELECT disabled FROM questions WHERE id=1").fetchone()[0] == 1
    assert conn.execute("SELECT disabled FROM questions WHERE id=2").fetchone()[0] == 0
    assert conn.execute("SELECT disabled FROM questions WHERE id=3").fetchone()[0] == 1
    assert conn.execute("SELECT disabled FROM questions WHERE id=4").fetchone()[0] == 0
    assert conn.execute("SELECT disabled FROM questions WHERE id=5").fetchone()[0] == 1
    assert conn.execute("SELECT status FROM question_reports WHERE question_id=1").fetchone()[0] == "fixed"
    assert conn.execute("SELECT COUNT(*) FROM qbank_fix_backup_20261218").fetchone()[0] == 3
    conn.close()


def test_run_cleanup_preserves_distinct_questions_and_recovers_glued_tiny_img(tmp_path):
    import json
    import struct

    def _png(w: int, h: int) -> bytes:
        return b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR" + struct.pack(">II", w, h) + b"\x08\x06\x00\x00\x00"

    qimg = tmp_path / "qimg"
    qimg.mkdir()
    (qimg / "tiny.png").write_bytes(_png(30, 19))
    (qimg / "formula119.png").write_bytes(_png(119, 48))
    (qimg / "chart600.png").write_bytes(_png(600, 300))
    (qimg / "tx1.png").write_bytes(_png(500, 200))
    (qimg / "tx2.png").write_bytes(_png(500, 200))

    db_file = tmp_path / "edge.db"
    conn = sqlite3.connect(db_file)
    conn.execute(
        """CREATE TABLE questions (
            id INTEGER PRIMARY KEY, module TEXT, submodule TEXT, question TEXT UNIQUE,
            options TEXT, answer TEXT, explanation TEXT, hs_explanation TEXT,
            image TEXT, disabled INTEGER DEFAULT 0, import_batch TEXT, tag3 TEXT,
            material_hash TEXT, option_imgs TEXT, extra_imgs TEXT, is_real INTEGER DEFAULT 0
        )"""
    )
    conn.execute(
        """CREATE TABLE question_reports (
            id INTEGER PRIMARY KEY AUTOINCREMENT, created_at REAL, question_id INTEGER,
            uid TEXT, reason TEXT, detail TEXT, status TEXT DEFAULT 'open',
            note TEXT, handled_at REAL
        )"""
    )
    # 1: 已存在通用短题干（不同选项）
    conn.execute(
        "INSERT INTO questions VALUES (1,'changshi','历史人文','下列说法正确的是（ ）。',?,'A','本题考查文学常识，《京华烟云》作者是林语堂。',NULL,NULL,0,'szt',NULL,NULL,NULL,NULL,0)",
        (json.dumps({"A": "《京华烟云》作者是林语堂", "B": "选项二", "C": "选项三", "D": "选项四"}, ensure_ascii=False),),
    )
    # 2: 带粘连无关材料 + 遗留微缩图的完整科技题，剥离后撞 #1 的通用短题干但选项不同 → 应消歧保留且清空 tiny.png！
    glued_cs = (
        "金属历来都是通过采矿、冶金制取的，可是80年代初期，科学家发现在聚乙炔中加入强氧化剂或还原剂后，它的导电性能大大提高，被称为人造金属。\n"
        "问题：下列说法正确的是（ ）。"
    )
    conn.execute(
        "INSERT INTO questions VALUES (2,'changshi','科技',?,?,'B','本题考查化学常识。二氧化碳溶于水生成碳酸呈酸性，故B项正确。',NULL,'/qimg/tiny.png',0,'szt',NULL,NULL,NULL,NULL,0)",
        (glued_cs, json.dumps({"A": "铁矿石含碳高", "B": "二氧化碳溶于水呈酸性", "C": "水银是银", "D": "干冰是冰"}, ensure_ascii=False)),
    )
    # 3 & 4: 两道不同图形推理题（同题干模板不同配图）绝不得被 Pass 2 误并！
    tx_opts = json.dumps({"A": "见图A", "B": "见图B", "C": "见图C", "D": "见图D"}, ensure_ascii=False)
    conn.execute(
        "INSERT INTO questions VALUES (3,'panduan','图形推理','（2017年国考）第76题从所给的四个选项中，选择最合适的一个填入问号处，使之呈现一定的规律性：',?,'A','图形规律一',NULL,'/qimg/tx1.png',0,NULL,NULL,NULL,NULL,NULL,1)",
        (tx_opts,),
    )
    conn.execute(
        "INSERT INTO questions VALUES (4,'panduan','图形推理','（2019年国考）第76题从所给的四个选项中，选择最合适的一个填入问号处，使之呈现一定的规律性：',?,'B','图形规律二',NULL,'/qimg/tx2.png',0,NULL,NULL,NULL,NULL,NULL,1)",
        (tx_opts,),
    )
    # 5 & 6: 同 material_hash 资料题：119x48 公式图不得回填；7 & 8: 600x300 完整图表正常回填
    z_opts = json.dumps({"A": "10%", "B": "20%", "C": "30%", "D": "40%"}, ensure_ascii=False)
    conn.execute(
        "INSERT INTO questions VALUES (5,'ziliao','比重','2022年1-10月全国规模以上食品工业增加值占全国工业增加值比重为6.2%，同比增长5.1%。问题一：2022年1-10月比重是多少？',?,'A','定位文字材料第一段可得2022年1-10月食品工业增加值比重为6.2%。',NULL,'/qimg/formula119.png',0,'szt',NULL,'mh_bad',NULL,NULL,0)",
        (z_opts,),
    )
    conn.execute(
        "INSERT INTO questions VALUES (6,'ziliao','比重','2022年1-10月全国规模以上食品工业增加值占全国工业增加值比重为6.2%，同比增长5.1%。问题二：2022年1-10月增速是多少？',?,'B','定位文字材料第一段可得2022年1-10月食品工业增加值同比增长5.1%。',NULL,NULL,0,'szt',NULL,'mh_bad',NULL,NULL,0)",
        (z_opts,),
    )
    conn.execute(
        "INSERT INTO questions VALUES (7,'ziliao','增长','2023年10月全国共销售彩票473.41亿元，同比增长59.3%，其中福利彩票154.88亿元，体育彩票318.53亿元。问题一：2023年10月销售彩票同比增速约多少？',?,'A','定位统计图与文字材料可得2023年10月全国彩票销售额473.41亿元，增长59.3%。',NULL,'/qimg/chart600.png',0,'szt',NULL,'mh_ok',NULL,NULL,0)",
        (z_opts,),
    )
    conn.execute(
        "INSERT INTO questions VALUES (8,'ziliao','增长','2023年10月全国共销售彩票473.41亿元，同比增长59.3%，其中福利彩票154.88亿元，体育彩票318.53亿元。问题二：2023年10月福利彩票销售额约为多少亿元？',?,'B','定位统计图与文字材料可得2023年10月福利彩票销售额154.88亿元。',NULL,NULL,0,'szt',NULL,'mh_ok',NULL,NULL,0)",
        (z_opts,),
    )
    conn.commit()
    conn.close()

    rep = run_cleanup(str(db_file), qimg_dir=str(qimg), apply=True)
    assert rep["disabled_tiny_formula_stem_hole"] == 0
    assert rep["disabled_near_duplicate"] == 0
    assert rep["fixed_glued_material_stripped"] == 1
    assert rep["fixed_ziliao_sibling_image"] == 1

    conn = sqlite3.connect(db_file)
    r2 = conn.execute("SELECT disabled, question, image FROM questions WHERE id=2").fetchone()
    assert r2[0] == 0 and r2[1] == "（科技）下列说法正确的是（ ）。" and r2[2] is None
    assert conn.execute("SELECT disabled FROM questions WHERE id=3").fetchone()[0] == 0
    assert conn.execute("SELECT disabled FROM questions WHERE id=4").fetchone()[0] == 0
    assert conn.execute("SELECT image FROM questions WHERE id=6").fetchone()[0] is None
    assert conn.execute("SELECT image FROM questions WHERE id=8").fetchone()[0] == "/qimg/chart600.png"
    conn.close()
