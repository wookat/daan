"""存量 [图] 解析离线修复脚本（scripts/repair_tu_explanations.py）单元测试。"""
import importlib.util
import os
import sqlite3

_SCRIPT_PATH = os.path.join(os.path.dirname(__file__), "..", "scripts", "repair_tu_explanations.py")
_SPEC = importlib.util.spec_from_file_location("repair_tu_explanations", _SCRIPT_PATH)
assert _SPEC and _SPEC.loader
repair_mod = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(repair_mod)


def test_validate_repaired_explanation_enforces_strict_gates():
    row = {"id": 1, "answer": "B", "module": "shuliang"}

    good = (
        "设做对 x 题，不做或做错 y 题，根据题意可得：x + y = 50，3x - y = 82。"
        "两式相加得 4x = 132，解得 x = 33，y = 17，两者相差 33 - 17 = 16 题。故正确答案为B。"
    )
    assert repair_mod.validate_repaired_explanation(row, good) is not None

    # 残留 [图] 必须拒收
    assert repair_mod.validate_repaired_explanation(row, good.replace("4x = 132", "[图]")) is None

    # 原始 LaTeX 泄漏必须拒收
    assert repair_mod.validate_repaired_explanation(row, good + " \\frac{132}{4}") is None

    # 模型返回 UNREPAIRABLE 必须拒收
    assert repair_mod.validate_repaired_explanation(row, "UNREPAIRABLE") is None

    # 与标准答案冲突必须拒收
    wrong_ans = good.replace("故正确答案为B。", "故正确答案为C。")
    assert repair_mod.validate_repaired_explanation(row, wrong_ans) is None

    # 剥离爬取残留的【正确率…】和末尾「考点xxx」
    noisy = f"【正确率 61%｜考点：计算】\n{good}\n考点和差倍比问题"
    cleaned = repair_mod.validate_repaired_explanation(row, noisy)
    assert cleaned is not None
    assert "【正确率" not in cleaned
    assert not cleaned.endswith("考点和差倍比问题")

    # 拒绝无数字空泛公式复读
    loop_txt = (
        "定位表格可得：甲为现期量 / (1 + 增长率)，乙为现期量 / (1 + 增长率)，"
        "丙为现期量 / (1 + 增长率)。故正确答案为B。"
    )
    assert repair_mod.validate_repaired_explanation(row, loop_txt) is None


def test_build_repair_messages_attaches_local_qimg(tmp_path):
    qimg_dir = tmp_path / "qimg"
    qimg_dir.mkdir()
    (qimg_dir / "t1.png").write_bytes(b"\x89PNG\r\n\x1a\nfake")
    row = {
        "id": 9,
        "module": "ziliao",
        "submodule": "基期",
        "question": "问2016年差值",
        "options": '{"A":"10","B":"20"}',
        "answer": "B",
        "explanation": "公式[图]结果20",
        "image": "/qimg/t1.png",
        "extra_imgs": None,
    }
    msgs = repair_mod.build_repair_messages(row, qimg_dir=str(qimg_dir))
    assert isinstance(msgs[1]["content"], list)
    assert msgs[1]["content"][1]["type"] == "image_url"
    assert msgs[1]["content"][1]["image_url"]["url"].startswith("data:image/png;base64,")


def test_select_candidates_prioritizes_hot_mistakes(tmp_path):
    db_path = tmp_path / "mini.db"
    conn = sqlite3.connect(str(db_path))
    conn.execute(
        """CREATE TABLE questions (
            id INTEGER PRIMARY KEY, module TEXT, submodule TEXT, question TEXT,
            options TEXT, answer TEXT, explanation TEXT, hs_explanation TEXT,
            image TEXT, extra_imgs TEXT, is_real INTEGER DEFAULT 0,
            has_hs INTEGER DEFAULT 0, disabled INTEGER DEFAULT 0, attempt_count INTEGER DEFAULT 0,
            updated_at REAL
        )"""
    )
    conn.execute("CREATE TABLE mistakes (id INTEGER PRIMARY KEY, question_id INTEGER)")
    conn.executemany(
        "INSERT INTO questions (id,module,submodule,question,options,answer,explanation,hs_explanation,disabled,attempt_count) VALUES (?,?,?,?,?,?,?,?,?,?)",
        [
            (1, "ziliao", "比重", "q1", '{"A":"1"}', "A", "公式[图]结果A", None, 0, 1),
            (2, "ziliao", "比重", "q2", '{"A":"1"}', "A", "公式[图]结果A", None, 0, 10),
            (3, "shuliang", "计算", "q3", '{"A":"1"}', "A", "公式[图]结果A", None, 0, 2),
            (4, "shuliang", "计算", "q4", '{"A":"1"}', "A", "干净解析，无占位符，故正确答案为A。", None, 0, 50),
        ],
    )
    conn.executemany("INSERT INTO mistakes (id, question_id) VALUES (?, ?)", [(1, 3), (2, 3)])
    conn.commit()

    hot = repair_mod.select_candidates(conn, hot_only=True)
    # q4 的 explanation 已干净不入选；q1 非热门不入选；q3 错题多排在 q2 前
    assert [r["id"] for r in hot] == [3, 2]

    all_cands = repair_mod.select_candidates(conn, hot_only=False)
    assert [r["id"] for r in all_cands] == [3, 2, 1]
    conn.close()
