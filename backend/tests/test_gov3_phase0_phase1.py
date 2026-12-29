"""Gov3 Phase 0 & Phase 1 端到端回归测试（含干跑只读、二次重跑幂等、零硬删、选项重排四方自检）。"""
import json
import sqlite3

from app.services import quality
from scripts.gov3_phase0_cleanup import run_phase0
from scripts.gov3_phase1_dedup_papers_tier import run_phase1, try_rebalance_options


def _mk_test_db(path):
    conn = sqlite3.connect(path)
    conn.execute(
        """CREATE TABLE questions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            module TEXT, submodule TEXT, question_type TEXT, question TEXT UNIQUE,
            options TEXT, answer TEXT, explanation TEXT, hs_explanation TEXT, has_hs INTEGER DEFAULT 0,
            source TEXT, is_real INTEGER DEFAULT 0, exam_year INTEGER, exam_region TEXT,
            disabled INTEGER DEFAULT 0, import_batch TEXT, image TEXT, extra_imgs TEXT,
            option_imgs TEXT, tag3 TEXT, quality_score INTEGER, material_hash TEXT,
            hs_up INTEGER DEFAULT 0, hs_down INTEGER DEFAULT 0, updated_at REAL
        )"""
    )
    conn.execute(
        """CREATE TABLE exam_papers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT UNIQUE NOT NULL, kind TEXT NOT NULL DEFAULT 'zhenti',
            year INTEGER, region TEXT, question_ids TEXT NOT NULL,
            duration_min INTEGER NOT NULL DEFAULT 120, created_at REAL NOT NULL
        )"""
    )
    conn.execute(
        """CREATE TABLE question_reports (
            id INTEGER PRIMARY KEY AUTOINCREMENT, created_at REAL, question_id INTEGER,
            uid TEXT, reason TEXT, detail TEXT, status TEXT DEFAULT 'open',
            note TEXT, handled_at REAL
        )"""
    )
    conn.execute(
        """CREATE TABLE shenlun_questions (
            id INTEGER PRIMARY KEY, exam_year INTEGER, exam_region TEXT, paper TEXT,
            qtype TEXT, material TEXT, question TEXT UNIQUE, reference TEXT,
            notes TEXT, import_batch TEXT, disabled INTEGER
        )"""
    )
    conn.execute(
        """CREATE TABLE shenlun_materials (
            id INTEGER PRIMARY KEY, type TEXT, topic TEXT, content TEXT UNIQUE,
            source TEXT, import_batch TEXT, disabled INTEGER
        )"""
    )
    conn.commit()
    return conn


def test_phase0_dry_run_apply_and_idempotency(tmp_path):
    db_file = tmp_path / "p0.db"
    conn = _mk_test_db(db_file)
    # 1: d2_xt 确认坏题 → disabled=1
    conn.execute(
        "INSERT INTO questions (id,module,submodule,question,options,answer,explanation,disabled,import_batch) "
        "VALUES (1,'yanyu','中心理解','损坏xt待审题','{}','A','无',2,'xt-20261117')"
    )
    # 2: 缺多选标注 + 缺 explanation 但有 hs + 国考错省 + 双年份 + 选项尾空白
    conn.execute(
        "INSERT INTO questions (id,module,submodule,question,options,answer,explanation,hs_explanation,has_hs,source,is_real,exam_year,exam_region,disabled,import_batch) "
        "VALUES (2,'changshi','法律','关于我国宪法制度，以下说法正确的有：',?,'AB','','解析内容：A项和B项均符合宪法规定，故选AB。',1,'2024年2024年国家公务员考试行测真题',1,2024,'安徽',0,'xt-20261117')",
        (json.dumps({"A": "宪法是根本法 ", "B": "人民代表大会制度 ", "C": "干扰项C ", "D": "干扰项D  "}, ensure_ascii=False),),
    )
    # 3: 毒化 hs（含扩展 R8 草稿泄漏）但有干净原解析 → 清 hs 保留干净原解析
    conn.execute(
        "INSERT INTO questions (id,module,submodule,question,options,answer,explanation,hs_explanation,has_hs,source,is_real,disabled) "
        "VALUES (3,'shuliang','计算问题','甲乙两人共有100元，甲比乙多20元，问甲有多少元？',?,'A','设乙有x元，则x+x+20=100，x=40，甲有60元，故选A。','算错了，重新计算一下，选项没有这个数，故选A。',1,'2023年国考',1,0)",
        (json.dumps({"A": "60", "B": "50", "C": "40", "D": "30"}),),
    )
    # 4: 废止旧法（合同法）→ 标 deprecated；5: 现行劳动合同法 → 不误标
    conn.execute(
        "INSERT INTO questions (id,module,submodule,question,options,answer,explanation,disabled) "
        "VALUES (4,'changshi','法律','根据《合同法》规定，要约何时生效？',?,'A','依据合同法第16条，要约到达受要约人时生效，故选A。',0)",
        (json.dumps({"A": "到达时", "B": "发出时", "C": "承诺时", "D": "签字时"}, ensure_ascii=False),),
    )
    conn.execute(
        "INSERT INTO questions (id,module,submodule,question,options,answer,explanation,disabled) "
        "VALUES (5,'changshi','法律','根据《劳动合同法》规定，试用期最长不超过？',?,'B','依据劳动合同法规定最长六个月，故选B。',0)",
        (json.dumps({"A": "三个月", "B": "六个月", "C": "九个月", "D": "十二个月"}, ensure_ascii=False),),
    )
    # 6: 语句排序粘连
    conn.execute(
        "INSERT INTO questions (id,module,submodule,question,options,answer,explanation,disabled) "
        "VALUES (6,'yanyu','语句表达','将以下句子重新排列：①春天来了②花儿开了③燕子飞回来了④大家去踏青',?,'A','时间顺承排序，故选A。',0)",
        (json.dumps({"A": "①②③④", "B": "②①③④", "C": "③①②④", "D": "④①②③"}),),
    )
    # 申论测试行
    conn.execute(
        "INSERT INTO shenlun_questions VALUES (67,2024,'国考','副省级','归纳概括','材料','草拟一份倡议书','参考','by grok-4.5','b1',NULL)"
    )
    conn.execute(
        "INSERT INTO shenlun_materials VALUES (1,'金句','生态','绿水青山','来源','b1',NULL)"
    )
    conn.execute(
        "INSERT INTO question_reports (created_at,question_id,reason,detail,status) VALUES (1,3,'解析错误','有算错了草稿','open')"
    )
    conn.commit()
    conn.close()

    # Dry-run 不改库
    r_dry = run_phase0(str(db_file), apply=False)
    assert r_dry["disabled_count"] == 1
    assert r_dry["cleared_hs_count"] == 1
    conn = sqlite3.connect(db_file)
    assert conn.execute("SELECT disabled FROM questions WHERE id=1").fetchone()[0] == 2
    conn.close()

    # Apply 落库
    r1 = run_phase0(str(db_file), apply=True)
    assert r1["disabled_count"] == 1
    assert r1["cleared_hs_count"] == 1
    assert r1["reports_resolved"] == 1

    conn = sqlite3.connect(db_file)
    conn.row_factory = sqlite3.Row
    q1 = conn.execute("SELECT * FROM questions WHERE id=1").fetchone()
    q2 = conn.execute("SELECT * FROM questions WHERE id=2").fetchone()
    q3 = conn.execute("SELECT * FROM questions WHERE id=3").fetchone()
    q4 = conn.execute("SELECT * FROM questions WHERE id=4").fetchone()
    q5 = conn.execute("SELECT * FROM questions WHERE id=5").fetchone()
    q6 = conn.execute("SELECT * FROM questions WHERE id=6").fetchone()
    sl = conn.execute("SELECT * FROM shenlun_questions WHERE id=67").fetchone()
    assert q1["disabled"] == 1
    assert q2["question"].endswith("（多选）")
    assert q2["explanation"] == q2["hs_explanation"]
    assert q2["exam_region"] == "国考"
    assert q2["source"] == "2024年国家公务员考试行测真题"
    assert json.loads(q2["options"])["D"] == "干扰项D"
    assert q3["hs_explanation"] is None and q3["has_hs"] == 0
    assert q4["law_status"] == "deprecated"
    assert q5["law_status"] is None
    assert "\n②" in q6["question"]
    assert sl["disabled"] == 0 and sl["qtype"] == "贯彻执行" and "grok" not in (sl["notes"] or "").lower()
    assert conn.execute("SELECT COUNT(*) FROM gov3_backup_20261226").fetchone()[0] >= 6
    conn.close()

    # 二次重跑完全幂等（0 新变更）
    r2 = run_phase0(str(db_file), apply=True)
    assert r2["total_question_mutations"] == 0
    assert r2["total_shenlun_mutations"] == 0


def test_phase1_dedup_paper_remap_d2_rescue_and_strategy_a(tmp_path):
    db_file = tmp_path / "p1.db"
    conn = _mk_test_db(db_file)
    opts = json.dumps({"A": "100", "B": "200", "C": "300", "D": "400"})
    # 10 & 11: 精确重复，10 无 hs 但在真题卷里，11 有高质量 hs → 折叠 11 到 10 并继承 hs！
    conn.execute(
        "INSERT INTO questions (id,module,submodule,question_type,question,options,answer,explanation,hs_explanation,has_hs,source,is_real,exam_year,exam_region,disabled,tag3,quality_score) "
        "VALUES (10,'shuliang','计算问题','单选题','某工厂第一季度生产零件总量为200个，比计划多出100个，问计划产量是多少个？',?,'A','200-100=100，故选A。','',0,'2024年国考真题',1,2024,'国考',0,'SL-JS-01',70)",
        (opts,),
    )
    conn.execute(
        "INSERT INTO questions (id,module,submodule,question_type,question,options,answer,explanation,hs_explanation,has_hs,source,is_real,exam_year,exam_region,disabled,tag3,quality_score) "
        "VALUES (11,'shuliang','计算问题','单选题','（2024国考）某工厂第一季度生产零件总量为200个，比计划多出100个，问计划产量是多少个？',?,'A','200-100=100，故选A。','第一步：直接相减 200-100=100，A项符合，故选A。',1,'2024年联考复用',1,2024,'国考',0,'SL-JS-01',85)",
        (opts,),
    )
    # 12: 死题 d1（会被从试卷 question_ids 中清理）
    conn.execute(
        "INSERT INTO questions (id,module,submodule,question,options,answer,explanation,disabled) "
        "VALUES (12,'changshi','法律','残缺死题',?,'A','无',1)",
        (opts,),
    )
    # 13: 干净的 d2_szt 待审题 → 应被抢救升活 disabled=0
    conn.execute(
        "INSERT INTO questions (id,module,submodule,question,options,answer,explanation,disabled,import_batch) "
        "VALUES (13,'panduan','逻辑判断','如果天下雨，地就会湿。已知今天地没有湿，由此可以推出：',?,'B','第一步：翻译题干，下雨→地湿。否后必否前，故天没下雨，故选B。',2,'szt')",
        (json.dumps({"A": "天下雨了", "B": "天没有下雨", "C": "地湿了", "D": "无法判断"}, ensure_ascii=False),),
    )
    # 20..25: 6 道同模板 original 资料题（全选 B）→ 保留前 2 进 warm_up，其余 4 进 variant，并安全均衡！
    for k in range(6):
        qid = 20 + k
        val = 1000 + k * 200
        q_s = f"2024年某省第{k}产业产量同比增长28%（2023年为{val}万吨），其中四类分别占40%、30%、20%、10%。问题：2023年产量为多少万吨？"
        o_s = json.dumps({"A": f"{val - 100}万吨", "B": f"{val}万吨", "C": f"{val + 100}万吨", "D": f"{val + 200}万吨"}, ensure_ascii=False)
        e_s = f"由题干括号数据可知2023年为{val}万吨，对应B项，故选B。"
        conn.execute(
            "INSERT INTO questions (id,module,submodule,question_type,question,options,answer,explanation,source,is_real,disabled,quality_score) "
            "VALUES (?,'ziliao','基期与现期','单选题',?,?, 'B', ?, 'original', 0, 0, 75)",
            (qid, q_s, o_s, e_s),
        )
    # 试卷：含重复对 (10, 11) + 死题 12；另有严重残缺卷 312
    conn.execute(
        "INSERT INTO exam_papers (id,title,kind,year,region,question_ids,duration_min,created_at) "
        "VALUES (100,'2024年测试省选调行测卷','zhenti',2024,'测试',?,120,1)",
        (json.dumps([10, 11, 12] + list(range(20, 26))),),
    )
    conn.execute(
        "INSERT INTO exam_papers (id,title,kind,year,region,question_ids,duration_min,created_at) "
        "VALUES (312,'残缺卷','zhenti',2020,'测试',?,120,1)",
        (json.dumps([10]),),
    )
    conn.commit()
    conn.close()

    res = run_phase1(str(db_file), apply=True, rebuild_simhash=True, rebalance_original=True)
    assert res["dedup_folded_total"] == 1
    assert res["counts"].get("d2_promoted_active") == 1
    assert res["counts"].get("orig_moved_to_variant_pool") == 4
    assert res["counts"].get("orig_kept_warm_up_rep") == 2

    conn = sqlite3.connect(db_file)
    conn.row_factory = sqlite3.Row
    # 10 与 11：11 分高留作主题（或 10 留作主题且继承 11 的 hs），另一个软折叠且零 DELETE
    rows_10_11 = {r["id"]: dict(r) for r in conn.execute("SELECT * FROM questions WHERE id IN (10,11)")}
    assert len(rows_10_11) == 2  # 零硬删！
    active_one = next(r for r in rows_10_11.values() if r["disabled"] == 0)
    folded_one = next(r for r in rows_10_11.values() if r["disabled"] == 1)
    assert folded_one["canonical_id"] == active_one["id"]
    assert active_one["hs_explanation"]  # 主题一定保留/继承了 hs！

    # 13 已升活
    assert conn.execute("SELECT disabled, tag3 FROM questions WHERE id=13").fetchone()["disabled"] == 0

    # 试卷 100 卷内去重且清掉死题 12；312 已 retired
    p100 = conn.execute("SELECT * FROM exam_papers WHERE id=100").fetchone()
    p100_ids = json.loads(p100["question_ids"])
    assert 12 not in p100_ids
    assert len(p100_ids) == len(set(p100_ids))
    assert active_one["id"] in p100_ids and folded_one["id"] not in p100_ids
    p312 = conn.execute("SELECT kind, tier FROM exam_papers WHERE id=312").fetchone()
    assert p312["kind"] == "retired" and p312["tier"] == "C"

    # Strategy A：6 道模板题同 variant_group_id，2 道 warm_up + 4 道 variant
    tiers = [r["pool_tier"] for r in conn.execute("SELECT pool_tier FROM questions WHERE id BETWEEN 20 AND 25")]
    vgs = {r["variant_group_id"] for r in conn.execute("SELECT variant_group_id FROM questions WHERE id BETWEEN 20 AND 25")}
    assert len(vgs) == 1 and None not in vgs
    assert tiers.count("warm_up") == 2 and tiers.count("variant") == 4
    conn.close()

    # 二次重跑完全幂等
    res2 = run_phase1(str(db_file), apply=True, rebuild_simhash=False, rebalance_original=True)
    assert res2["dedup_folded_total"] == 0
    assert res2["paper_updates_count"] == 0
    assert res2["orig_tier_updates_count"] == 0


def test_try_rebalance_options_syncs_expl_and_hs_without_drift():
    row = {
        "question": "某商品定价100元，打八折后售价是多少元？",
        "options": json.dumps({"A": "60元", "B": "80元", "C": "90元", "D": "95元"}, ensure_ascii=False),
        "answer": "B",
        "explanation": "100×0.8=80元，B项“80元”正确，故选B。",
        "hs_explanation": "第一步：100×0.8=80元。B项正确，排除A、C、D。因此选择B选项。",
    }
    res = try_rebalance_options(row, "D")
    assert res is not None
    assert res["answer"] == "D"
    new_opts = json.loads(res["options"])
    assert new_opts["D"] == "80元" and new_opts["B"] == "95元"
    assert "D项“80元”" in res["explanation"]
    assert "故选D" in res["explanation"]
    assert "选择D选项" in res["hs_explanation"]
    merged = {**row, **res}
    assert quality.answer_letter_conflict(merged) is None
    assert quality.hs_self_conflict(merged) is None
    assert quality.option_quote_mislabel(merged, res["explanation"]) == []

    # 回归：覆盖“排除 B、A”“A 凝华”“C说法错误”完整同步映射（零残余旧字母）
    row2 = {
        "question": "下列物态变化对应错误的是：",
        "options": json.dumps({"A": "结霜—凝华", "B": "晾干—蒸发", "C": "白气—汽化", "D": "化冰—熔化"}, ensure_ascii=False),
        "answer": "C",
        "explanation": "白气是液化而非汽化。A 凝华、B 蒸发、D 熔化均正确，排除A、B、D，故选C。",
        "hs_explanation": "C说法错误，符合题意。A结霜是凝华，B晾干是蒸发，D化冰是熔化，确认答案为C。",
    }
    res2 = try_rebalance_options(row2, "A")
    assert res2 is not None
    assert res2["answer"] == "A"
    assert "C 凝华" in res2["explanation"] and "排除C、B、D" in res2["explanation"] and "故选A" in res2["explanation"]
    assert "A说法错误" in res2["hs_explanation"] and "C结霜是凝华" in res2["hs_explanation"]

    # 含非选项字母实体（A地/B地 或 维生素A 或 A+B）保守跳过不改
    row_entity = {
        "question": "甲乙两人分别从A、B两地同时出发相向而行，几小时后相遇？",
        "options": json.dumps({"A": "1小时", "B": "2小时", "C": "3小时", "D": "4小时"}, ensure_ascii=False),
        "answer": "B",
        "explanation": "从A地到B地距离除以速度和得2小时，故选B。",
        "hs_explanation": "",
    }
    assert try_rebalance_options(row_entity, "D") is None
