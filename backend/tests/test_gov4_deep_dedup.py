"""Gov4 深度去重、错拼隔离、original 模板分层、主池净计数与运行时跨会话防重回归测试。"""
import json
import sqlite3
import time

from app import db
from app.services import content_gate
from app.services import qbank_integrity
from app.services import quality
from scripts.gov4_deep_dedup_and_tier import run_gov4


def _mk_gov4_db(path):
    conn = sqlite3.connect(path)
    conn.execute(
        """CREATE TABLE questions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            module TEXT, submodule TEXT, question_type TEXT, question TEXT UNIQUE,
            options TEXT, answer TEXT, explanation TEXT, hs_explanation TEXT, has_hs INTEGER DEFAULT 0,
            source TEXT, is_real INTEGER DEFAULT 0, exam_year INTEGER, exam_region TEXT,
            disabled INTEGER DEFAULT 0, import_batch TEXT, image TEXT, extra_imgs TEXT,
            option_imgs TEXT, tag3 TEXT, quality_score INTEGER, material_hash TEXT,
            hs_up INTEGER DEFAULT 0, hs_down INTEGER DEFAULT 0, updated_at REAL,
            canonical_id INTEGER, source_aliases TEXT, variant_group_id TEXT,
            pool_tier TEXT DEFAULT 'main', law_status TEXT
        )"""
    )
    conn.execute(
        """CREATE TABLE exam_papers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT UNIQUE NOT NULL, kind TEXT NOT NULL DEFAULT 'zhenti',
            year INTEGER, region TEXT, question_ids TEXT NOT NULL,
            duration_min INTEGER NOT NULL DEFAULT 120, created_at REAL NOT NULL,
            merged_into_pid INTEGER, tier TEXT DEFAULT 'A'
        )"""
    )
    conn.commit()
    return conn


def test_normalized_dedupe_key_v2_short_stems_prefixes_and_option_shuffle():
    opts1 = {"A": "A. 兄弟：姐妹", "B": "B. 父母：子女", "C": "C. 夫妻：伴侣", "D": "D. 师徒：朋友"}
    opts2 = {"A": "师徒：朋友", "B": "兄弟：姐妹", "C": "夫妻：伴侣", "D": "父母：子女"}

    # 短题干类比推理（<15字）+ 年份前缀 + 选项调序 + 选项前缀 → 同一指纹
    k1 = qbank_integrity.normalized_dedupe_key("（2015国考·副省级）鸳鸯：凤凰：雄雌", opts1)
    k2 = qbank_integrity.normalized_dedupe_key("鸳鸯：凤凰：雄雌（ ）。", opts2)
    assert k1 and k1 == k2

    # 回答N~M题 / 材料根据以下材料 前缀剥离
    stem = "我们的生活被各式各样的信息塞满挤爆，常常来不及消化，就被迫接收下一个信息。"
    p1 = qbank_integrity.normalized_dedupe_key("回答56~60题。\n" + stem, opts1)
    p2 = qbank_integrity.normalized_dedupe_key("材料根据以下材料，回答下列5题。\n" + stem, opts2)
    assert p1 and p1 == p2

    # 答案文本归一（调序后 A 与 B 对应同一选项正文）
    assert qbank_integrity.normalize_answer_text("A", opts1) == qbank_integrity.normalize_answer_text("B", opts2)

    # 图形推理不同 image_hash 绝不误并；同 image_hash 不同文件名可归并
    g1 = qbank_integrity.normalized_dedupe_key(
        "从所给的四个选项中，选择最合适的一个填入问号处，使之呈现一定的规律性：",
        {"A": "A", "B": "B", "C": "C", "D": "D"},
        image="/qimg/a.png",
        submodule="图形推理",
        image_hash="deadbeef1111",
    )
    g2 = qbank_integrity.normalized_dedupe_key(
        "从所给的四个选项中，选择最合适的一个填入问号处，使之呈现一定的规律性：",
        {"A": "A", "B": "B", "C": "C", "D": "D"},
        image="/qimg/ext-b.png",
        submodule="图形推理",
        image_hash="deadbeef1111",
    )
    g3 = qbank_integrity.normalized_dedupe_key(
        "从所给的四个选项中，选择最合适的一个填入问号处，使之呈现一定的规律性：",
        {"A": "A", "B": "B", "C": "C", "D": "D"},
        image="/qimg/ext-c.png",
        submodule="图形推理",
        image_hash="cafebabe2222",
    )
    assert g1 == g2 and g1 != g3


def test_gov4_end_to_end_p0_p1_splice_guards_and_idempotency(tmp_path):
    db_file = tmp_path / "gov4.db"
    qimg_dir = tmp_path / "qimg"
    qimg_dir.mkdir()
    img_bytes_1 = b"\x89PNG\r\n\x1a\n" + b"X" * 3000
    img_bytes_2 = b"\x89PNG\r\n\x1a\n" + b"Y" * 3000
    (qimg_dir / "fig_a.png").write_bytes(img_bytes_1)
    (qimg_dir / "ext_fig_a_copy.png").write_bytes(img_bytes_1)
    (qimg_dir / "fig_b.png").write_bytes(img_bytes_2)

    conn = _mk_gov4_db(db_file)
    # 1 & 2: 短题干类比推理跨卷重复（<15字）→ P0 折叠
    opts_leibi = json.dumps({"A": "教学：目录", "B": "菜单：菜品", "C": "教材：章节", "D": "方案：策划"}, ensure_ascii=False)
    conn.execute(
        "INSERT INTO questions (id,module,submodule,question,options,answer,explanation,hs_explanation,has_hs,source,is_real,exam_year,exam_region,disabled,tag3,quality_score) "
        "VALUES (1,'panduan','类比推理','（2017国考·副省级）教案 对于 （ ） 相当于 （ ） 对于 分类',?,'A','原解析A','花生解析A，故选A。',1,'2017年国考真题（副省级）',1,2017,'国考',0,'PD-LB-01',85)",
        (opts_leibi,),
    )
    conn.execute(
        "INSERT INTO questions (id,module,submodule,question,options,answer,explanation,source,is_real,exam_year,exam_region,disabled,tag3,quality_score) "
        "VALUES (2,'panduan','类比推理','（2017国考·地市级）教案 对于 （ ） 相当于 （ ） 对于 分类',?,'A','原解析A','2017年国考真题（地市级）',1,2017,'国考',0,'PD-LB-01',70)",
        (opts_leibi,),
    )

    # 3 & 4: OCR 1字错别字 + 选项调序（答案字母不同但正文一致）→ P0 安全折叠（非冲突）
    o3 = json.dumps({"A": "促进产业发展", "B": "加快城市疏解", "C": "推动科技创新", "D": "完善公共服务"}, ensure_ascii=False)
    o4 = json.dumps({"A": "促进产业发展", "B": "完善公共服务", "C": "推动科技创新", "D": "加快城市疏解"}, ensure_ascii=False)
    conn.execute(
        "INSERT INTO questions (id,module,submodule,question,options,answer,explanation,source,is_real,disabled,quality_score) "
        "VALUES (3,'changshi','政治','受美国次货危机的影响，全球经济停止增长甚至倒退，跨境贸易呈现紧缩态势，下列说正确的是：',?,'B','选B加快城市疏解','2020年四川省考',1,0,70)",
        (o3,),
    )
    conn.execute(
        "INSERT INTO questions (id,module,submodule,question,options,answer,explanation,hs_explanation,has_hs,source,is_real,disabled,quality_score) "
        "VALUES (4,'changshi','政治','受美国次贷危机的影响，全球经济停止增长甚至倒退，跨境贸易呈现紧缩态势，下列说法正确的是：',?,'D','选D加快城市疏解','花生精讲：D项加快城市疏解正确，故选D。',1,'2020年四川省公务员考试',1,0,88)",
        (o4,),
    )

    # 5 & 6: 同图 MD5 不同文件名的图形推理 → P0 折叠；7 不同图片 → 绝不误并
    opts_tx = json.dumps({"A": "A", "B": "B", "C": "C", "D": "D"})
    conn.execute(
        "INSERT INTO questions (id,module,submodule,question,options,answer,explanation,image,source,is_real,disabled,quality_score) "
        "VALUES (5,'panduan','图形推理','（2021国考）从所给的四个选项中，选择最合适的一个填入问号处，使之呈现一定的规律性：',?,'C','对称轴旋转','/qimg/fig_a.png','2021国考',1,0,80)",
        (opts_tx,),
    )
    conn.execute(
        "INSERT INTO questions (id,module,submodule,question,options,answer,explanation,image,source,is_real,disabled,quality_score) "
        "VALUES (6,'panduan','图形推理','从所给四个选项中，选择最合适的一个填入问号处，使之呈现一定的规律性：',?,'C','对称轴旋转','/qimg/ext_fig_a_copy.png','2021国考xt',1,0,75)",
        (opts_tx,),
    )
    conn.execute(
        "INSERT INTO questions (id,module,submodule,question,options,answer,explanation,image,source,is_real,disabled,quality_score) "
        "VALUES (7,'panduan','图形推理','从所给的四个选项中，选择最合适的一个填入问号处，使之呈现一定的规律性：',?,'C','笔画数规律','/qimg/fig_b.png','2022国考',1,0,80)",
        (opts_tx,),
    )

    # 8 & 9: 资料分析同材料不同小题 → 绝不误并！
    mat = "2023年全国绿茶产量193.4万吨，同比增长8.0万吨；红茶49.1万吨，同比增长0.9万吨；黑茶45.2万吨，同比增长2.1万吨；乌龙茶31.5万吨，同比增长1.2万吨。"
    conn.execute(
        "INSERT INTO questions (id,module,submodule,question,options,answer,explanation,source,is_real,disabled) "
        "VALUES (8,'ziliao','增长率',?,?,'A','算绿茶增速','2025湖北选调',1,0)",
        (mat + "问题：2023年全国绿茶产量同比增长率约为多少？", json.dumps({"A": "4.3%", "B": "5.1%", "C": "6.2%", "D": "7.4%"})),
    )
    conn.execute(
        "INSERT INTO questions (id,module,submodule,question,options,answer,explanation,source,is_real,disabled) "
        "VALUES (9,'ziliao','比重',?,?,'B','算红茶占比','2025湖北选调',1,0)",
        (mat + "问题：2023年红茶产量占四大茶类总产量的比重最接近？", json.dumps({"A": "11%", "B": "15%", "C": "22%", "D": "30%"})),
    )

    # 10 & 11: 数量关系仅数字不同 → P0 绝不误并
    conn.execute(
        "INSERT INTO questions (id,module,submodule,question,options,answer,explanation,source,is_real,disabled) "
        "VALUES (10,'shuliang','工程问题','某项工程甲单独做需要12天完成，乙单独做需要18天完成，两人合作需要多少天？',?,'A','7.2天','2020省考',1,0)",
        (json.dumps({"A": "7.2天", "B": "8天", "C": "9天", "D": "10天"}, ensure_ascii=False),),
    )
    conn.execute(
        "INSERT INTO questions (id,module,submodule,question,options,answer,explanation,source,is_real,disabled) "
        "VALUES (11,'shuliang','工程问题','某项工程甲单独做需要15天完成，乙单独做需要18天完成，两人合作需要多少天？',?,'A','8.2天','2021省考',1,0)",
        (json.dumps({"A": "7.2天", "B": "8天", "C": "9天", "D": "10天"}, ensure_ascii=False),),
    )

    # 12 & 13 & 14: Stage 0 言语篇章错拼题
    # 13: 无 `\n问题：` 纯错拼数字选项 → 软下架 disabled=1
    # 14: 带 `\n问题：` 干净数量题 → 剥离无关言语前缀还原干净题干！
    yanyu_s = "在19世纪的欧洲，时尚与危险如影随形。精致的赛璐珞发梳一受热就可能突然起火，优雅的河狸礼帽要用剧毒汞盐来加工，而迷恋明亮鲜艳的翠绿色则可能引来致命风险，人们在不知不觉中承受着沉重代价。"
    conn.execute(
        "INSERT INTO questions (id,module,submodule,question,options,answer,explanation,source,is_real,disabled) "
        "VALUES (12,'yanyu','中心理解',?,?,'A','言语解析','2025国考',1,0)",
        (yanyu_s, json.dumps({"A": "近代审美背后隐藏安全隐患", "B": "工业化提升服饰品质", "C": "化学材料推动时尚发展", "D": "欧洲服饰风格演变"}, ensure_ascii=False)),
    )
    conn.execute(
        "INSERT INTO questions (id,module,submodule,question,options,answer,explanation,source,is_real,disabled,import_batch) "
        "VALUES (13,'shuliang','计算问题',?,?,'D','错拼数字解析','2025国考',1,0,'szt')",
        (yanyu_s + " ", json.dumps({"A": "18", "B": "24", "C": "30", "D": "36"})),
    )
    conn.execute(
        "INSERT INTO questions (id,module,submodule,question,options,answer,explanation,source,is_real,disabled,import_batch) "
        "VALUES (14,'shuliang','计算问题',?,?,'B','原解析','2025国考',1,0,'szt')",
        (yanyu_s + "\n问题：一辆汽车第一天行驶5小时，第二天行驶600公里，三天共行驶18小时，问三天总路程是多少公里？", json.dumps({"A": "800", "B": "900", "C": "1000", "D": "1100"})),
    )

    # 20..24: 5 道 source='original' 换壳数量模板题 → P1 留 2 道 warm_up，3 道移进 variant
    for idx, (scn, d1, dur) in enumerate([
        ("读书月", "4月1日", 30),
        ("野外季", "5月11日", 118),
        ("科考季", "4月8日", 57),
        ("防火宣传", "11月9日", 30),
        ("技能周", "6月3日", 45),
    ]):
        conn.execute(
            "INSERT INTO questions (id,module,submodule,question,options,answer,explanation,has_hs,source,is_real,disabled,quality_score) "
            "VALUES (?,'shuliang','周期与日期',?,?,'A','周期取余',1,'original',0,0,?)",
            (
                20 + idx,
                f"{scn}从{d1}星期三开始（当天算第1天），持续{dur}天。最后一天是星期几？",
                json.dumps({"A": "星期四", "B": "星期五", "C": "星期六", "D": "星期日"}, ensure_ascii=False),
                80 - idx,
            ),
        )

    # 30 & 31: 同选项但完全不同题干的常识题 → P1 绝不误并！
    o_gy = json.dumps({"A": "青藏高原", "B": "内蒙古高原", "C": "黄土高原", "D": "云贵高原"}, ensure_ascii=False)
    conn.execute(
        "INSERT INTO questions (id,module,submodule,question,options,answer,explanation,source,is_real,disabled) "
        "VALUES (30,'changshi','地理国情','长江和黄河都发源于我国哪一地形区：',?,'A','青藏高原','original',0,0)",
        (o_gy,),
    )
    conn.execute(
        "INSERT INTO questions (id,module,submodule,question,options,answer,explanation,source,is_real,disabled) "
        "VALUES (31,'changshi','地理国情','我国四大高原中被称为世界屋脊且雪山连绵的是：',?,'A','青藏高原','original',0,0)",
        (o_gy,),
    )

    # 试卷含 (1, 2, 13) → 重映射去重且剔除错拼题 13
    conn.execute(
        "INSERT INTO exam_papers (id,title,kind,year,region,question_ids,created_at) "
        "VALUES (500,'2017测试卷','zhenti',2017,'国考',?,1)",
        (json.dumps([1, 2, 13, 8]),),
    )
    conn.commit()
    conn.close()

    # Dry-run 不写库
    r_dry = run_gov4(str(db_file), qimg_dir=str(qimg_dir), apply=False)
    assert r_dry["p0_folded_total"] == 3  # (1,2), (3,4), (5,6)
    assert r_dry["stage0_spliced_quarantined"] == 1
    assert r_dry["stage0_spliced_stripped"] == 1
    assert r_dry["counts"].get("p1_newly_moved_to_variant") == 3

    # Apply 落库
    r1 = run_gov4(str(db_file), qimg_dir=str(qimg_dir), apply=True)
    assert r1["p0_folded_total"] == 3
    assert r1["dedupe_index_count"] > 0

    conn = sqlite3.connect(db_file)
    conn.row_factory = sqlite3.Row
    # 1 留、2 折向 1
    assert conn.execute("SELECT disabled FROM questions WHERE id=1").fetchone()["disabled"] == 0
    r2 = conn.execute("SELECT disabled, canonical_id FROM questions WHERE id=2").fetchone()
    assert r2["disabled"] == 1 and r2["canonical_id"] == 1
    # 4 留（有 hs 且质量高）、3 折向 4
    assert conn.execute("SELECT disabled FROM questions WHERE id=4").fetchone()["disabled"] == 0
    r3 = conn.execute("SELECT disabled, canonical_id FROM questions WHERE id=3").fetchone()
    assert r3["disabled"] == 1 and r3["canonical_id"] == 4
    # 5 & 6 折一留一；7 保持活跃
    assert conn.execute("SELECT COUNT(*) FROM questions WHERE id IN (5,6) AND disabled=0").fetchone()[0] == 1
    assert conn.execute("SELECT disabled FROM questions WHERE id=7").fetchone()["disabled"] == 0
    # 8 & 9、10 & 11、30 & 31 均不误并
    assert conn.execute("SELECT COUNT(*) FROM questions WHERE id IN (8,9,10,11,30,31) AND disabled=0").fetchone()[0] == 6
    assert conn.execute("SELECT COUNT(*) FROM questions WHERE id IN (30,31) AND pool_tier='main'").fetchone()[0] == 2
    # 13 纯错拼已下架，12 保持活跃，14 已剥离无关言语前缀还原干净题干
    assert conn.execute("SELECT disabled FROM questions WHERE id=13").fetchone()["disabled"] == 1
    assert conn.execute("SELECT disabled FROM questions WHERE id=12").fetchone()["disabled"] == 0
    q14 = conn.execute("SELECT disabled, question FROM questions WHERE id=14").fetchone()
    assert q14["disabled"] == 0 and q14["question"].startswith("一辆汽车第一天行驶5小时")
    # 20..24：2 warm_up + 3 variant，共享同一 variant_group_id
    tiers = [r["pool_tier"] for r in conn.execute("SELECT pool_tier FROM questions WHERE id BETWEEN 20 AND 24")]
    vgs = {r["variant_group_id"] for r in conn.execute("SELECT variant_group_id FROM questions WHERE id BETWEEN 20 AND 24")}
    assert tiers.count("warm_up") == 2 and tiers.count("variant") == 3 and len(vgs) == 1
    # 试卷 500 已去重且清除 13
    p500 = json.loads(conn.execute("SELECT question_ids FROM exam_papers WHERE id=500").fetchone()[0])
    assert p500 == [1, 8]
    conn.close()

    # 二次重跑完全幂等
    r_idem = run_gov4(str(db_file), qimg_dir=str(qimg_dir), apply=True)
    assert r_idem["p0_folded_total"] == 0
    assert r_idem["p1_orig_tier_updates"] == 0
    assert r_idem["stage0_spliced_quarantined"] == 0
    assert r_idem["stage0_spliced_stripped"] == 0


def test_runtime_counts_sampling_cross_session_antidup_and_import_gate():
    conn = db.get_conn()
    now = time.time()
    sub = "gov4_rt_sub"
    t3 = "SL-GOV4-RT"
    opts = json.dumps({"A": "甲方案", "B": "乙方案", "C": "丙方案", "D": "丁方案"}, ensure_ascii=False)
    # 构造：外部模考题（无 hs）vs original 合成题（有 hs）vs variant 变式题 + 一对同族 warm_up 题 + 一对软折叠题
    ext_id = conn.execute(
        "INSERT INTO questions (module,submodule,tag3,question,options,answer,explanation,source,is_real,has_hs,disabled,pool_tier,updated_at) "
        "VALUES ('shuliang',?,?,'Gov4外部模考测试题：某班共有40名学生参加竞赛，答对甲题的有25人。',?,'A','干净原解析','2026年国考模考大赛',0,0,0,'main',?)",
        (sub, t3, opts, now),
    ).lastrowid
    orig_id = conn.execute(
        "INSERT INTO questions (module,submodule,tag3,question,options,answer,explanation,hs_explanation,has_hs,source,is_real,disabled,pool_tier,updated_at) "
        "VALUES ('shuliang',?,?,'Gov4合成主池测试题：某工厂有40台设备运行，正常运转的有25台。',?,'A','原解析','花生解析',1,'original',0,0,'main',?)",
        (sub, t3, opts, now),
    ).lastrowid
    var_id = conn.execute(
        "INSERT INTO questions (module,submodule,tag3,question,options,answer,explanation,source,is_real,has_hs,disabled,pool_tier,variant_group_id,updated_at) "
        "VALUES ('shuliang',?,?,'Gov4变式池克隆题：某车间有50台设备运行，正常运转的有30台。',?,'A','原解析','original',0,1,0,'variant','vg_rt_1',?)",
        (sub, t3, opts, now),
    ).lastrowid
    wu1 = conn.execute(
        "INSERT INTO questions (module,submodule,tag3,question,options,answer,explanation,source,is_real,has_hs,disabled,pool_tier,variant_group_id,updated_at) "
        "VALUES ('shuliang',?,?,'Gov4同族代表1：某社区开展读书活动持续30天最后一天星期几？',?,'A','原解析','original',0,1,0,'warm_up','vg_rt_wu',?)",
        (sub, t3, opts, now),
    ).lastrowid
    wu2 = conn.execute(
        "INSERT INTO questions (module,submodule,tag3,question,options,answer,explanation,source,is_real,has_hs,disabled,pool_tier,variant_group_id,updated_at) "
        "VALUES ('shuliang',?,?,'Gov4同族代表2：某园区开展读书活动持续45天最后一天星期几？',?,'A','原解析','original',0,1,0,'warm_up','vg_rt_wu',?)",
        (sub, t3, opts, now),
    ).lastrowid
    canon_keep = conn.execute(
        "INSERT INTO questions (module,submodule,tag3,question,options,answer,explanation,source,is_real,has_hs,disabled,pool_tier,updated_at) "
        "VALUES ('shuliang',?,?,'Gov4真题主题：关于行程相遇问题的经典国考真题完整描述。',?,'A','原解析','2024国考真题',1,1,0,'main',?)",
        (sub, t3, opts, now),
    ).lastrowid
    canon_dup = conn.execute(
        "INSERT INTO questions (module,submodule,tag3,question,options,answer,explanation,source,is_real,has_hs,disabled,canonical_id,updated_at) "
        "VALUES ('shuliang',?,?,'（2024国考）Gov4真题副本：关于行程相遇问题的经典国考真题完整描述。',?,'A','原解析','2024国考真题副本',1,0,1,?,?)",
        (sub, t3, opts, canon_keep, now),
    ).lastrowid
    conn.commit()
    conn.close()

    try:
        db._pick_cache.clear()
        db._QCOUNTS_CACHE[1] = None
        db._SUBMOD_COUNTS_CACHE.clear()
        db._TAG3_COUNTS_CACHE[1] = None

        # 1) tag3_counts 不包含 variant 池（var_id 不计入：5 道主池/warm_up 题）
        assert db.tag3_counts().get(t3) == 5

        # 2) 外部模考题(ext_id) 优先级高于 AI original(orig_id)
        conn = db.get_conn()
        pools = db._pick_scan(conn, "shuliang", sub, None, None, None)
        conn.close()
        assert ext_id in pools[(0, 2)]
        assert orig_id in pools[(0, 1)]
        assert var_id not in {q for b in pools.values() for q in b}

        # 3) 跨会话防重：用户做过已折叠副本 canon_dup 与 wu1 → 抽题跳过 canon_keep 与 wu2！
        uid = "ugov4_antidup_test"
        db.save_answer_log(
            uid,
            [
                {"qid": canon_dup, "module": "shuliang", "submodule": sub, "correct": True, "secs": 10},
                {"qid": wu1, "module": "shuliang", "submodule": sub, "correct": True, "secs": 10},
            ],
        )
        drawn = db.random_questions("shuliang", 2, submodule=sub, uid=uid)
        drawn_ids = {q["id"] for q in drawn}
        assert canon_keep not in drawn_ids
        assert wu2 not in drawn_ids
        assert ext_id in drawn_ids and orig_id in drawn_ids

        # 4) quality.family_key 识别 variant_group_id（同组内不并出 wu1 + wu2）
        kept_f, dropped_f = quality.split_family([
            {"id": wu1, "module": "shuliang", "variant_group_id": "vg_rt_wu", "question": "a", "options": opts},
            {"id": wu2, "module": "shuliang", "variant_group_id": "vg_rt_wu", "question": "b", "options": opts},
        ])
        assert len(kept_f) == 1 and len(dropped_f) == 1

        # 5) content_gate 标出批内规范化重复 R30_batch_dup，import_questions 硬拦截批内与跨批规范化重复
        dup_item_1 = {
            "module": "panduan",
            "submodule": "类比推理",
            "question_type": "单选题",
            "question": "（2018国考·副省级）风筝：线绳：天空",
            "options": {"A": "帆船：船帆：大海", "B": "火箭：燃料：太空", "C": "汽车：方向盘：公路", "D": "火车：铁轨：车站"},
            "answer": "A",
            "explanation": "风筝借线绳在天空飞翔，帆船借船帆在大海航行，逻辑一致，故选A。",
            "source": "2018年国考真题",
            "is_real": True,
        }
        dup_item_2 = {
            **dup_item_1,
            "question": "风筝：线绳：天空（ ）。",
            "options": {"A": "火车：铁轨：车站", "B": "帆船：船帆：大海", "C": "火箭：燃料：太空", "D": "汽车：方向盘：公路"},
            "answer": "B",
            "explanation": "风筝借线绳在天空飞翔，帆船借船帆在大海航行，逻辑一致，故选B。",
        }
        kept_g, receipt = content_gate.gate_questions([dup_item_1, dup_item_2])
        assert len(kept_g) == 2
        assert any("R30_batch_dup" in f["rules"] for f in receipt["flagged"])

        res_imp_batch = db.import_questions([dup_item_1, dup_item_2])
        assert res_imp_batch["inserted"] == 1 and res_imp_batch["skipped"] == 1
        res_imp2 = db.import_questions([dup_item_2])
        assert res_imp2["inserted"] == 0 and res_imp2["skipped"] == 1
    finally:
        conn = db.get_conn()
        conn.execute("DELETE FROM answer_log WHERE uid='ugov4_antidup_test'")
        conn.execute("DELETE FROM question_dedupe_index WHERE qid IN (SELECT id FROM questions WHERE submodule=? OR question LIKE '%风筝：线绳：天空%')", (sub,))
        conn.execute("DELETE FROM questions WHERE submodule=? OR question LIKE '%风筝：线绳：天空%'", (sub,))
        conn.commit()
        conn.close()
        db._pick_cache.clear()
        db._QCOUNTS_CACHE[1] = None
        db._SUBMOD_COUNTS_CACHE.clear()
        db._TAG3_COUNTS_CACHE[1] = None
