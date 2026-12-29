"""Gov3 质检规则、五元组防跨卷闸门、五条入库红线、SEO 301 重定向、变式池与错题主题回落回归测试。"""
from collections import Counter
import json
import time

import pytest

from app import db
from app.api import deps
from app.services import content_gate
from app.services import qbank_integrity
from app.services import quality
from scripts.fix_zhenti_metadata import can_reattach_question

_TOKEN = "gov3-test-token"


# ---------------- 1. 质检规则降误报 & 扩检 ----------------

@pytest.mark.parametrize(
    "text",
    [
        "100÷3=33…1，余数为 1。",
        "100÷3=33...1，故选 A。",
        "由幂运算可知 2^3=8，3^2=9。",
        "设未知数为 a，则 17a+3=20。",
        "取模运算 10 mod 3=1。",
        "按比例 3:4=6:8 换算。",
    ],
)
def test_arith_suspect_no_false_positives_on_math_notations(text):
    assert not quality.arith_suspect(text)


def test_arith_suspect_still_catches_real_error():
    assert quality.arith_suspect("由题可得 12×3=48，故选 B。") == ["12×3=48"]


@pytest.mark.parametrize(
    "text",
    [
        "套用方法库12 即可秒杀。",
        "刚才算错了，重新计算一遍。",
        "选项没有这个数，重新加总得 45。",
        "此处存在分歧点，按官方口径选 C。",
        "题库标准答案是 B，这解析纯属扯淡。",
    ],
)
def test_r8_extended_draft_leaks(text):
    assert quality.hs_answer_reference(text)


def test_hs_positive_letter_drift_and_neg_stem_guard():
    # 正向选是题：hs 肯定 B 项当选但标准答案 A → 判漂移
    row_bad = {
        "question": "关于我国古代科技成就，下列说法正确的是：",
        "answer": "A",
        "hs_explanation": "逐项核验可知，B项正确。其余三项均存在时间错误。",
    }
    assert quality.hs_positive_letter_drift(row_bad) == "B"
    assert quality.hs_self_conflict(row_bad) == "pos_drift"

    # 选非题：hs 写“A项正确”是在排除 A，不能误报漂移
    row_neg_ok = {
        "question": "关于我国古代科技成就，下列说法错误的是：",
        "answer": "C",
        "hs_explanation": "A项正确，排除；B项正确，排除；C项年代张冠李戴，故选C。",
    }
    assert quality.hs_positive_letter_drift(row_neg_ok) is None

    # 选非题但 hs 写“B项当选”且答案为 C → 仍能抓到
    row_neg_bad = {
        "question": "下列说法错误的是：",
        "answer": "C",
        "hs_explanation": "经核实，B项当选。",
    }
    assert quality.hs_positive_letter_drift(row_neg_bad) == "B"


def test_pseudo_zh_suspect_exempts_long_natural_passage():
    long_nat = (
        "改革开放四十余年来，中国制造业走过了一条极不平凡的道路。"
        "带着梦想的青年投身科研一线，有着深厚的产业积淀作为支撑，"
        "伴随技术革新与产业升级，各地区积极探索高质量发展新路径，"
        "不断完善创新生态与公共服务体系，着力提升全要素生产率，"
        "持续推进产业链供应链现代化建设与高水平对外开放格局，"
        "在智能制造、绿色低碳、生物医药、新能源等关键领域形成集群优势。"
        "沿着既定的方向稳步前行，中国经济展现出强大韧性与澎湃活力，"
        "为全球产业链稳定与世界经济复苏提供了源源不断的新动能与确定性。"
    )
    assert len(long_nat) > 220
    assert quality.pseudo_zh_hits(long_nat) == 3
    assert not quality.pseudo_zh_suspect(long_nat)

    short_bot = "带着风的树，说着话的人，看着山的云，走着路的猫。"
    assert quality.pseudo_zh_suspect(short_bot)


def test_score_question_respects_option_imgs_and_penalizes_formula_dropped():
    img_q = {
        "module": "panduan",
        "question": "从所给的四个选项中，选择最合适的一个填入问号处，使之呈现一定的规律性：",
        "options": json.dumps({"A": "", "B": "", "C": "", "D": ""}),
        "option_imgs": json.dumps({"A": "/qimg/a.png", "B": "/qimg/b.png", "C": "/qimg/c.png", "D": "/qimg/d.png"}),
        "answer": "B",
        "explanation": "第一步观察元素组成不同，优先考虑属性规律。题干图形均关于竖轴对称，因此选择 B 选项。",
        "hs_explanation": "",
        "image": "/qimg/stem.png",
        "is_real": 1,
        "exam_year": 2024,
        "exam_region": "国考",
        "source": "2024年国考行测真题",
    }
    assert quality.score_question(img_q) >= 75

    dropped_q = {
        **img_q,
        "module": "shuliang",
        "options": json.dumps({"A": "10", "B": "20", "C": "30", "D": "40"}),
        "option_imgs": "{}",
        "explanation": "第一步：列式得：，解得。",
    }
    assert quality.formula_dropped(dropped_q) is not None
    assert quality.score_question(dropped_q) < quality.score_question(img_q)


# ---------------- 2. 旧法 / 竞品水印 / xt 跨篇错拼 / 选项值指纹 ----------------

def test_deprecated_civil_laws_excludes_labor_contract_law():
    assert qbank_integrity.detect_deprecated_civil_laws(
        "根据《劳动合同法》，试用期最长不得超过多久？", "依据劳动合同法规定为六个月。"
    ) == []
    assert "合同法" in qbank_integrity.detect_deprecated_civil_laws(
        "根据《合同法》规定，下列哪项属于无效合同？", "依据合同法第52条。"
    )
    assert qbank_integrity.detect_deprecated_civil_laws(
        "关于原《物权法》与《民法典》的衔接，下列说法正确的是：",
        "原《物权法》已于2021年废止并整合进民法典。",
    ) == []


def test_competitor_watermark_precise():
    assert qbank_integrity.has_competitor_watermark("更多真题请扫码关注公众号免费领课")
    assert qbank_integrity.has_competitor_watermark("粉笔公考独家解析，欢迎下载")
    assert not qbank_integrity.has_competitor_watermark(
        "某餐厅要求消费者扫码关注后强制授权手机号和位置信息，该行为侵害了消费者的哪项权利？"
    )


def test_xt_passage_mismatch_detects_splice_without_fp():
    spliced_q = (
        "(材料 1)近年来，量子计算技术在低温超导芯片与光量子比特领域取得重大突破，"
        "多个国家实验室相继实现了百比特级量子纠错原型机的稳定运行，极大地推动了基础物理研究进程。\n"
        "下列说法符合文意的是："
    )
    opts = {"A": "宋代瓷器以青瓷和白瓷为主", "B": "景德镇窑址始建于北宋时期", "C": "青花瓷在元代日趋成熟", "D": "唐三彩属于低温釉陶器"}
    expl = "定位材料可知，古代陶瓷工艺演变中，青花瓷在元代走向成熟，唐三彩属低温釉陶，故选 C。"
    assert qbank_integrity.is_xt_passage_mismatch(
        "yanyu", "细节理解", spliced_q, opts, expl, material_hash="mh_test_1"
    )

    valid_q = (
        "(材料 1)近年来，量子计算技术在低温超导芯片与光量子比特领域取得重大突破，"
        "多个国家实验室相继实现了百比特级量子纠错原型机的稳定运行，极大地推动了基础物理研究进程。\n"
        "下列说法符合文意的是："
    )
    valid_opts = {"A": "低温超导芯片是量子计算重要方向", "B": "量子纠错已完全普及商用", "C": "光量子比特无法稳定运行", "D": "基础物理研究停滞不前"}
    valid_expl = "由文段可知，量子计算在低温超导芯片与光量子比特领域取得重大突破，A项与原文一致，故选 A。"
    assert not qbank_integrity.is_xt_passage_mismatch(
        "yanyu", "细节理解", valid_q, valid_opts, valid_expl, material_hash="mh_test_1"
    )


def test_option_value_hash_invariant_to_letter_shuffle():
    h1 = qbank_integrity.option_value_hash({"A": "120元", "B": "150元", "C": "180元", "D": "200元"})
    h2 = qbank_integrity.option_value_hash({"A": "200元", "B": "120元", "C": "150元", "D": "180元"})
    assert h1 and h1 == h2


# ---------------- 3. 五条入库红线门禁 ----------------

def test_gate_hs_blocks_image_without_vlm_and_conflicts(client, monkeypatch):
    monkeypatch.setattr(deps, "IMPORT_TOKEN", _TOKEN)
    conn = db.get_conn()
    cur1 = conn.execute(
        "INSERT INTO questions (module, submodule, question_type, question, options, answer, explanation, image, disabled) "
        "VALUES ('panduan','图形推理','单选','Gov3 图推测试题：填入问号处','{\"A\":\"A\",\"B\":\"B\",\"C\":\"C\",\"D\":\"D\"}','B','原解析','/qimg/t.png',0)"
    )
    qid_img = cur1.lastrowid
    cur2 = conn.execute(
        "INSERT INTO questions (module, submodule, question_type, question, options, answer, explanation, disabled) "
        "VALUES ('changshi','法律','单选','Gov3 四方一致测试题：下列说法正确的是？','{\"A\":\"甲\",\"B\":\"乙\",\"C\":\"丙\",\"D\":\"丁\"}','A','原解析选A',0)"
    )
    qid_txt = cur2.lastrowid
    conn.commit()
    conn.close()

    # 无 vlm_verified → 拒收；冲突 hs（strict_answer 或自相矛盾）→ 拒收
    kept, receipt = content_gate.gate_hs(
        [
            {"id": qid_img, "hs_explanation": "第一步看对称性，故选 B。"},
            {"id": qid_txt, "hs_explanation": "第一步核验法条，C项正确，因此选择 C 选项。"},
        ],
        strict_answer=True,
    )
    assert kept == []
    rej = {r["id"]: r["rule"] for r in receipt["rejected"]}
    assert rej[qid_img] == "R20_img_hs_needs_vlm"
    assert rej[qid_txt] == "R17_hs_conflict"

    # 带 vlm_verified=True 且一致 → 放行
    kept2, receipt2 = content_gate.gate_hs(
        [{"id": qid_img, "hs_explanation": "第一步看对称轴旋转45度，故选 B。", "vlm_verified": True}],
        strict_answer=True,
    )
    assert len(kept2) == 1 and receipt2["rejected"] == []


def test_gate_questions_blocks_skewed_original_batch():
    topics = [
        "商周青铜礼器铸造工艺", "春秋战国百家争鸣流派", "秦汉郡县制度演变历程", "魏晋玄学与文学自觉",
        "隋唐科举制度创立完善", "宋代理学思想核心主张", "元代行省制度历史影响", "明代内阁机制运作特点",
        "清代军机处设立背景", "洋务运动近代工业兴起", "戊戌变法维新思想传播", "辛亥革命民主共和建立",
        "新文化运动思想解放", "五四运动反帝反封建", "敦煌莫高窟壁画艺术", "丝绸之路商贸文化交流",
        "四大发明印刷术外传", "本草纲目医药学成就", "天工开物手工业总结", "梦溪笔谈科技史价值",
    ]

    def _mk(i: int, ans: str):
        tp = topics[i % len(topics)]
        return {
            "module": "changshi",
            "submodule": "历史人文",
            "question_type": "单选题",
            "question": f"关于{tp}（编号{i}），下列史实表述准确的一项是？",
            "options": {"A": f"{tp}史料甲", "B": f"{tp}史料乙", "C": f"{tp}史料丙", "D": f"{tp}史料丁"},
            "answer": ans,
            "explanation": f"本题考查{tp}相关知识点，依据权威史籍记载可知{ans}项准确反映了历史脉络，其余三项均存在年代偏差，故选 {ans}。",
            "source": "original",
        }

    # 20 题里 16 题选 B（80%）→ 触发 R21_answer_skew 整批拒收
    skewed = [_mk(i, "B" if i < 16 else "A") for i in range(20)]
    kept, receipt = content_gate.gate_questions(skewed)
    assert kept == []
    assert receipt["batch_rejected"] is True
    assert "R21_answer_skew" in (receipt["reason"] or "")

    # 20 题 A/B/C/D 各 5 题（各 25%）→ 放行
    balanced = [_mk(i + 100, "ABCD"[i % 4]) for i in range(20)]
    kept_ok, receipt_ok = content_gate.gate_questions(balanced)
    assert receipt_ok["batch_rejected"] is False
    assert len(kept_ok) == 20


# ---------------- 4. 五元组防跨卷挂题闸门 ----------------

def test_five_tuple_reattach_gate():
    paper_c = {"year": 2024, "region": "江苏", "title": "2024年江苏省考行测真题（C卷）"}
    cand_a = {"exam_year": 2024, "exam_region": "江苏省", "source": "2024年江苏公务员考试《行测》真题（A卷）", "module": "ziliao"}
    cand_c = {"exam_year": 2024, "exam_region": "江苏省", "source": "2024年江苏公务员考试《行测》真题（C卷）", "module": "ziliao"}
    cand_zj = {"exam_year": 2024, "exam_region": "浙江", "source": "2024年浙江公务员考试《行测》真题（C卷）", "module": "ziliao"}

    ok_a, why_a = can_reattach_question(paper_c, cand_a, Counter({"ziliao": 10}), 110)
    assert not ok_a and why_a == "variant_mismatch"

    ok_zj, why_zj = can_reattach_question(paper_c, cand_zj, Counter({"ziliao": 10}), 110)
    assert not ok_zj and why_zj == "region_mismatch"

    ok_cap, why_cap = can_reattach_question(paper_c, cand_c, Counter({"ziliao": 25}), 110)
    assert not ok_cap and why_cap == "module_cap:ziliao"

    ok_c, why_c = can_reattach_question(paper_c, cand_c, Counter({"ziliao": 15}), 110)
    assert ok_c and why_c == "ok"


# ---------------- 5. SEO 301 / 变式池 / 试卷分级 / 错题主题回落 ----------------

def test_seo_canonical_301_variant_pool_paper_tier_and_mistake_fallback(client):
    conn = db.get_conn()
    db._ensure_exam_tables(conn)
    now = time.time()
    # 主记录 + 软折叠重复题 + 同族变式题
    c_main = conn.execute(
        "INSERT INTO questions (module, submodule, question_type, question, options, answer, explanation, "
        "hs_explanation, has_hs, is_real, disabled, pool_tier, variant_group_id, law_status, updated_at) "
        "VALUES ('changshi','法律','单选','Gov3 主题法条测试：关于合同效力说法正确的是？',"
        "'{\"A\":\"甲\",\"B\":\"乙\",\"C\":\"丙\",\"D\":\"丁\"}','A','原解析','花生解析：故选 A。',1,1,0,'main','vg_gov3_1','deprecated',?)",
        (now,),
    ).lastrowid
    c_dup = conn.execute(
        "INSERT INTO questions (module, submodule, question_type, question, options, answer, explanation, "
        "disabled, canonical_id, updated_at) "
        "VALUES ('changshi','法律','单选','Gov3 重复副本题：关于合同效力说法正确的是？',"
        "'{\"A\":\"甲\",\"B\":\"乙\",\"C\":\"丙\",\"D\":\"丁\"}','A','原解析',1,?,?)",
        (c_main, now),
    ).lastrowid
    c_var = conn.execute(
        "INSERT INTO questions (module, submodule, question_type, question, options, answer, explanation, "
        "disabled, pool_tier, variant_group_id, updated_at) "
        "VALUES ('changshi','法律','单选','Gov3 变式题：关于附条件合同效力说法正确的是？',"
        "'{\"A\":\"甲1\",\"B\":\"乙1\",\"C\":\"丙1\",\"D\":\"丁1\"}','B','原解析变式',0,'variant','vg_gov3_1',?)",
        (now,),
    ).lastrowid

    # 试卷：主卷 A 级、已并入退役卷、残卷 C 级
    p_main = conn.execute(
        "INSERT INTO exam_papers (title, kind, year, region, question_ids, duration_min, created_at, tier) "
        "VALUES ('2025年Gov3主测试卷','zhenti',2025,'测试省',?,120,?,'A')",
        (json.dumps([c_dup, c_main]), now),
    ).lastrowid
    p_old = conn.execute(
        "INSERT INTO exam_papers (title, kind, year, region, question_ids, duration_min, created_at, merged_into_pid, tier) "
        "VALUES ('2025年Gov3重复旧卷','retired',2025,'测试省',?,120,?,?,'C')",
        (json.dumps([c_dup]), now, p_main),
    ).lastrowid
    p_tier_c = conn.execute(
        "INSERT INTO exam_papers (title, kind, year, region, question_ids, duration_min, created_at, tier) "
        "VALUES ('2025年Gov3残卷C','zhenti',2025,'测试省',?,120,?,'C')",
        (json.dumps([c_main]), now),
    ).lastrowid
    conn.commit()
    conn.close()
    db._papers_cache.clear()
    db._pick_cache.clear()

    # 1) /tiku/q/{dup_id} → 301 重定向到 /tiku/q/{c_main}；主题页含旧法提示
    r_dup = client.get(f"/tiku/q/{c_dup}", follow_redirects=False)
    assert r_dup.status_code == 301
    assert r_dup.headers["location"] == f"/tiku/q/{c_main}"

    r_main = client.get(f"/tiku/q/{c_main}")
    assert r_main.status_code == 200
    assert "民法典" in r_main.text

    # 2) /tiku/papers/{p_old} → 301 重定向到 /tiku/papers/{p_main}
    r_pold = client.get(f"/tiku/papers/{p_old}", follow_redirects=False)
    assert r_pold.status_code == 301
    assert r_pold.headers["location"] == f"/tiku/papers/{p_main}"

    # 3) list_exam_papers 默认隐藏 retired 和 tier='C'
    listed_ids = {p["id"] for p in db.list_exam_papers(kind="zhenti")}
    assert p_main in listed_ids
    assert p_old not in listed_ids
    assert p_tier_c not in listed_ids

    # 4) exam_active_qids 把软折叠 dup_id 自动回落到 c_main 并保序去重
    assert db.exam_active_qids([c_dup, c_main]) == [c_main]

    # 5) variant 池不进入默认 _pick_scan，但可通过 /api/questions/{qid}/variants 拉出
    conn = db.get_conn()
    pools = db._pick_scan(conn, "changshi", "法律", None, None, None)
    conn.close()
    all_picked = {qid for bucket in pools.values() for qid in bucket}
    assert c_main in all_picked
    assert c_var not in all_picked

    r_var = client.get(f"/api/questions/{c_main}/variants")
    assert r_var.status_code == 200
    assert [it["id"] for it in r_var.json()["items"]] == [c_var]
    # 从被折叠的 dup_id 也能查到同族变式
    r_var2 = client.get(f"/api/questions/{c_dup}/variants")
    assert r_var2.status_code == 200
    assert [it["id"] for it in r_var2.json()["items"]] == [c_var]

    # 6) 历史错题绑定在被折叠的 dup_id 上，list_mistakes 与 mistakes_redo 自动回落到活跃主题
    uid = "ugov3_fallback_test"
    db.save_mistake({
        "uid": uid,
        "question_id": c_dup,
        "module": "changshi",
        "question_type": "法律",
        "question_text": "Gov3 重复副本题：关于合同效力说法正确的是？",
        "user_answer": "B",
        "correct_answer": "A",
    })
    mlist = db.list_mistakes(uid=uid)
    assert len(mlist) == 1
    assert mlist[0]["source_disabled"] is False
    assert "Gov3 主题法条测试" in mlist[0]["question_text"]

    redo = db.mistakes_redo(limit=5, uid=uid)
    assert len(redo["items"]) == 1
    assert redo["items"][0]["id"] == c_main

    # 7) governance_scan 返回 6 项核心 KPI
    gov = db._governance_scan_uncached()
    assert "kpi" in gov
    assert gov["kpi"]["folded_canonical"] >= 1
    assert gov["kpi"]["variant_pool"] >= 1
    assert gov["kpi"]["deprecated_law"] >= 1
