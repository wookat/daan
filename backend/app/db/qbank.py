"""py 拆分之 qbank 域：按职责抽出，跨模块调用经 db.<name>()（保 get_conn monkeypatch）。"""
import json
import random
import threading
import time

import app.db as db
from app.services import difficulty

__all__ = ["_draw", "_ensure_excluded_questions", "_non_main_tier_qids", "_pick_invalidate", "_pick_pools", "_pick_rebuild", "_pick_scan", "clear_excluded_questions", "exclude_question", "excluded_question_count", "excluded_question_ids", "export_questions", "get_explain_cache", "grouped_ziliao_questions", "list_excluded_questions", "question_counts", "questions_by_ids", "random_questions", "rate_explain", "rate_question_hs", "real_filters", "resolve_canonical_qid", "resolve_canonical_qids", "save_explain_cache", "set_question_hs_explanation", "submodule_counts", "unexclude_question", "variant_questions"]


def resolve_canonical_qid(conn, qid: int | None) -> int | None:
    """若 qid 指向 disabled=1 且存在活跃 canonical_id 的软折叠题，返回规范 canonical_id（防环最多 5 跳）；否则原样返回。"""
    if not qid or isinstance(qid, bool) or not isinstance(qid, int) or qid <= 0:
        return qid
    if "canonical_id" not in db.table_cols(conn, "questions"):
        return qid
    cur = qid
    seen: set[int] = set()
    for _ in range(5):
        if cur in seen:
            break
        seen.add(cur)
        row = conn.execute(
            "SELECT disabled, canonical_id FROM questions WHERE id=?", (cur,)
        ).fetchone()
        if not row:
            break
        if row["disabled"] == 1 and row["canonical_id"] and int(row["canonical_id"]) != cur:
            nxt = int(row["canonical_id"])
            trow = conn.execute("SELECT disabled FROM questions WHERE id=?", (nxt,)).fetchone()
            if trow and trow["disabled"] in (None, 0):
                return nxt
            cur = nxt
            continue
        break
    return qid


def resolve_canonical_qids(conn, qids: list[int]) -> dict[int, int]:
    """批量将软折叠题（disabled=1 且 canonical_id 有效且活跃）映射至规范 canonical_id；其余映射为自身。"""
    uniq = [int(i) for i in dict.fromkeys(qids) if not isinstance(i, bool) and isinstance(i, int) and i > 0]
    if not uniq:
        return {}
    out = {i: i for i in uniq}
    if "canonical_id" not in db.table_cols(conn, "questions"):
        return out
    cand: dict[int, int] = {}
    for start in range(0, len(uniq), 900):
        chunk = uniq[start:start + 900]
        for r in conn.execute(
            f"SELECT id, disabled, canonical_id FROM questions WHERE id IN ({','.join('?' * len(chunk))})",
            chunk,
        ):
            if r["disabled"] == 1 and r["canonical_id"] and int(r["canonical_id"]) != r["id"]:
                cand[r["id"]] = int(r["canonical_id"])
    if cand:
        cids = list(set(cand.values()))
        active_cids: set[int] = set()
        for start in range(0, len(cids), 900):
            chunk = cids[start:start + 900]
            active_cids.update(
                r["id"]
                for r in conn.execute(
                    f"SELECT id FROM questions WHERE id IN ({','.join('?' * len(chunk))}) AND (disabled IS NULL OR disabled=0)",
                    chunk,
                )
            )
        for orig, cid in cand.items():
            if cid in active_cids:
                out[orig] = cid
    return out


def _ensure_excluded_questions(conn) -> None:
    if db._is_ensured(conn, "user_excluded_questions"):
        return
    conn.execute(
        """CREATE TABLE IF NOT EXISTS user_excluded_questions (
            uid TEXT NOT NULL,
            question_id INTEGER NOT NULL,
            created_at REAL NOT NULL,
            PRIMARY KEY (uid, question_id)
        )"""
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_ueq_uid ON user_excluded_questions(uid, created_at)")
    db._mark_ensured(conn, "user_excluded_questions")


def excluded_question_ids(conn, uid: str | None) -> set[int]:
    if not uid:
        return set()
    _ensure_excluded_questions(conn)
    return {
        r["question_id"]
        for r in conn.execute(
            "SELECT question_id FROM user_excluded_questions WHERE uid=?",
            (uid,),
        )
    }


def exclude_question(uid: str, question_id: int) -> bool:
    conn = db.get_conn()
    _ensure_excluded_questions(conn)
    conn.execute(
        "INSERT OR REPLACE INTO user_excluded_questions (uid, question_id, created_at) VALUES (?,?,?)",
        (uid, question_id, time.time()),
    )
    conn.commit()
    conn.close()
    return True


def unexclude_question(uid: str, question_id: int) -> bool:
    conn = db.get_conn()
    _ensure_excluded_questions(conn)
    cur = conn.execute(
        "DELETE FROM user_excluded_questions WHERE uid=? AND question_id=?",
        (uid, question_id),
    )
    conn.commit()
    ok = cur.rowcount > 0
    conn.close()
    return ok


def clear_excluded_questions(uid: str) -> int:
    conn = db.get_conn()
    _ensure_excluded_questions(conn)
    cur = conn.execute("DELETE FROM user_excluded_questions WHERE uid=?", (uid,))
    conn.commit()
    n = cur.rowcount
    conn.close()
    return n


def excluded_question_count(uid: str) -> int:
    conn = db.get_conn()
    _ensure_excluded_questions(conn)
    n = conn.execute("SELECT COUNT(*) n FROM user_excluded_questions WHERE uid=?", (uid,)).fetchone()["n"]
    conn.close()
    return n


def list_excluded_questions(uid: str, limit: int = 100) -> list[dict]:
    conn = db.get_conn()
    _ensure_excluded_questions(conn)
    rows = conn.execute(
        """SELECT e.question_id, e.created_at, q.module, q.submodule, q.question
           FROM user_excluded_questions e
           LEFT JOIN questions q ON q.id = e.question_id
           WHERE e.uid=?
           ORDER BY e.created_at DESC
           LIMIT ?""",
        (uid, min(max(limit, 1), 200)),
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def _pick_rebuild(module, submodule, tag3, year, region, exclude_subs: tuple[str, ...] = ()):
    key = (module, submodule, tag3, year, region, exclude_subs)
    try:
        conn = db.get_conn()
        pools = _pick_scan(conn, module, submodule, tag3, year, region, exclude_subs)
        conn.close()
        with db._pick_lock:
            db._pick_cache[key] = (time.time(), pools)
    except Exception:
        pass
    finally:
        with db._pick_lock:
            db._pick_refreshing.discard(key)


def _pick_pools(conn, module, submodule, tag3, year, region, exclude_subs: tuple[str, ...] = ()) -> dict:
    """按筛选维度缓存候选 id 池（按 is_real×has_hs 分层），使每次抽题只读 limit 行，
    不再每请求全索引 ORDER BY RANDOM() 扫描（页缓存被挤出时单次扫描可达秒级）。"""
    key = (module, submodule, tag3, year, region, exclude_subs)
    with db._pick_lock:
        ent = db._pick_cache.get(key)
        if ent:
            if time.time() - ent[0] < db._PICK_TTL:
                return ent[1]
            if key not in db._pick_refreshing:
                # 过期先返回旧池（stale-while-revalidate），后台重建，避免用户请求承担秒级重扫
                db._pick_refreshing.add(key)
                threading.Thread(
                    target=_pick_rebuild, args=(module, submodule, tag3, year, region, exclude_subs), daemon=True
                ).start()
            return ent[1]
    # 冷 miss：单线程构建，并发请求等锁后直接吃缓存，避免同键多请求各自全表扫描（惊群）
    with db._pick_build_lock:
        with db._pick_lock:
            ent = db._pick_cache.get(key)
            if ent:
                return ent[1]
        pools = _pick_scan(conn, module, submodule, tag3, year, region, exclude_subs)
        with db._pick_lock:
            if len(db._pick_cache) >= 512:
                db._pick_cache.clear()
            db._pick_cache[key] = (time.time(), pools)
        return pools


def _tu_only_qids(conn) -> frozenset[int]:
    """返回「无花生十三解析且原解析含 [图] 占位符」的活跃题 id 集合（命中部分索引 idx_q_expl_tu，毫秒级）。"""
    return frozenset(
        r["id"]
        for r in conn.execute(
            "SELECT id FROM questions WHERE disabled=0 AND COALESCE(has_hs,0)=0 AND explanation LIKE '%[图]%'"
        )
    )


def _non_main_tier_qids(conn) -> dict[int, str]:
    """返回非主池活跃题的 pool_tier 映射（variant / warm_up，命中部分索引 idx_q_pool_tier，毫秒级，免回宽行表）。"""
    if "pool_tier" not in db.table_cols(conn, "questions"):
        return {}
    return {
        r["id"]: r["pool_tier"]
        for r in conn.execute(
            "SELECT id, pool_tier FROM questions "
            "WHERE disabled=0 AND pool_tier IS NOT NULL AND pool_tier!='main'"
        )
    }


def _original_nonreal_qids(conn) -> frozenset[int]:
    """返回在架非真题 AI 合成题（source='original'）id 集，命中覆盖索引 idx_q_active_src 免回宽行表。"""
    return frozenset(
        r["id"]
        for r in conn.execute(
            "SELECT id FROM questions WHERE disabled=0 AND is_real=0 AND source='original'"
        )
    )


def _pick_scan(conn, module, submodule, tag3, year, region, exclude_subs: tuple[str, ...] = ()) -> dict:
    where = ["disabled=0"]
    args: list = []
    for col, val in (
        ("module", module),
        ("submodule", submodule),
        ("tag3", tag3),
        ("exam_year", year),
        ("exam_region", region),
    ):
        if val:
            where.append(f"{col}=?")
            args.append(val)
    if exclude_subs and not submodule and not tag3:
        ph = ",".join("?" * len(exclude_subs))
        where.append(f"(submodule IS NULL OR submodule NOT IN ({ph}))")
        args.extend(exclude_subs)
    tu_ids = _tu_only_qids(conn)
    non_main = _non_main_tier_qids(conn)
    orig_nonreal = _original_nonreal_qids(conn)
    src = "questions INDEXED BY idx_q_tag3_pick" if tag3 else "questions INDEXED BY idx_q_pick"
    # 真题层：(1,2) 真题+花生 > (1,1) 真题干净原解析 > (1,0) 真题含[图]
    # 非真题层：(0,3) 外部模考/精选+花生 > (0,2) 外部模考/精选干净原解析 > (0,1) 去克隆后 original 主池+花生 > (0,0) original 其余 / warm_up / [图]
    # variant 池专供「举一反三」，不进默认主刷题流
    pools: dict = {
        (1, 2): [], (1, 1): [], (1, 0): [],
        (0, 3): [], (0, 2): [], (0, 1): [], (0, 0): [],
    }
    for r in conn.execute(
        f"SELECT id, is_real, COALESCE(has_hs,0) hs FROM {src} WHERE {' AND '.join(where)}", args
    ):
        qid = r["id"]
        pt = non_main.get(qid)
        if pt == "variant":
            continue
        if pt == "warm_up":
            pools[(0, 0)].append(qid)
            continue
        if r["is_real"]:
            tier = 2 if r["hs"] else (0 if qid in tu_ids else 1)
            pools[(1, tier)].append(qid)
        elif qid in orig_nonreal:
            tier = 1 if (r["hs"] and qid not in tu_ids) else 0
            pools[(0, tier)].append(qid)
        else:
            tier = 3 if r["hs"] else (0 if qid in tu_ids else 2)
            pools[(0, tier)].append(qid)
    return pools


def _pick_invalidate(module, submodule, tag3, year, region, exclude_subs: tuple[str, ...] = ()):
    with db._pick_lock:
        db._pick_cache.pop((module, submodule, tag3, year, region, exclude_subs), None)


def _draw(tiers: list[list[int]], n: int, exclude: set) -> list[int]:
    """依次从各层随机抽样（层间保序 = 原 has_hs DESC 优先级），排除 exclude。"""
    out: list[int] = []
    for tier in tiers:
        if len(out) >= n:
            break
        cand = [i for i in tier if i not in exclude]
        take = min(n - len(out), len(cand))
        picked = random.sample(cand, take)
        out += picked
        exclude.update(picked)
    return out


def random_questions(
    module: str | None = None,
    limit: int = 10,
    submodule: str | None = None,
    real_only: bool = False,
    year: int | None = None,
    region: str | None = None,
    uid: str | None = None,
    adaptive: bool = False,
    tag3: str | None = None,
    exclude_subs: tuple[str, ...] | list[str] | None = None,
) -> list[dict]:
    # limit<=0 是「不抽题」语义：混真题分层的 max(1, round(limit*0.6)) 地板在 limit=0 时会漏出 1 题
    if limit <= 0:
        return []
    excl_subs: tuple[str, ...] = (
        tuple(sorted({s.strip() for s in exclude_subs if s and s.strip()}))
        if exclude_subs and not submodule and not tag3
        else ()
    )
    conn = db.get_conn()
    where = []
    args: list = []
    done: list[int] = []
    vg_done_sibs: set[int] = set()
    excl_qids: set[int] = set()
    order = "CASE WHEN has_hs=1 THEN 2 WHEN COALESCE(explanation,'') LIKE '%[图]%' THEN 0 ELSE 1 END DESC, RANDOM()"
    if adaptive and uid and (module or submodule or tag3):
        db._ensure_answer_log(conn)
        if tag3:
            acl = "a.uid=? AND q.tag3=?"
            aargs: list = [uid, tag3]
            asrc = "answer_log a JOIN questions q ON q.id = a.question_id"
        else:
            acl = "uid=?"
            aargs = [uid]
            asrc = "answer_log"
            if submodule:
                acl += " AND submodule=?"
                aargs.append(submodule)
            elif module:
                acl += " AND module=?"
                aargs.append(module)
        st = conn.execute(
            f"SELECT COUNT(*) n, SUM(correct) c FROM (SELECT correct FROM {asrc} WHERE {acl} ORDER BY {'a.' if tag3 else ''}id DESC LIMIT 60)",
            aargs,
        ).fetchone()
        if st and (st["n"] or 0) >= 5:
            target = max(20, min(90, round(100 * (st["c"] or 0) / st["n"]) - 10))
            order = (
                "CASE WHEN has_hs=1 THEN 2 WHEN COALESCE(explanation,'') LIKE '%[图]%' THEN 0 ELSE 1 END DESC, "
                "CASE WHEN correct_ratio IS NULL THEN 1 ELSE 0 END, "
                f"ABS(correct_ratio - {target}) + ABS(RANDOM()) % 15"
            )
    if uid:
        db._ensure_answer_log(conn)
        excl_qids = excluded_question_ids(conn, uid)
        done = [
            r["question_id"]
            for r in conn.execute(
                "SELECT DISTINCT question_id FROM (SELECT question_id FROM answer_log WHERE uid=? AND question_id IS NOT NULL ORDER BY created_at DESC LIMIT 3000)",
                (uid,),
            )
        ]
        # 做过已软折叠副本时同步排除其 canonical 主题，防止跨次重刷同一题
        if done:
            canon_done = resolve_canonical_qids(conn, done)
            done = list(dict.fromkeys([*done, *canon_done.values()]))
            if "variant_group_id" in db.table_cols(conn, "questions"):
                done_vgids: set[str] = set()
                for cs in range(0, len(done), 900):
                    ch = done[cs : cs + 900]
                    done_vgids.update(
                        r["variant_group_id"]
                        for r in conn.execute(
                            f"SELECT DISTINCT variant_group_id FROM questions "
                            f"WHERE id IN ({','.join('?' * len(ch))}) AND variant_group_id IS NOT NULL",
                            ch,
                        )
                    )
                if done_vgids:
                    vg_list = list(done_vgids)
                    for cs in range(0, len(vg_list), 900):
                        ch = vg_list[cs : cs + 900]
                        vg_done_sibs.update(
                            r["id"]
                            for r in conn.execute(
                                f"SELECT id FROM questions "
                                f"WHERE variant_group_id IN ({','.join('?' * len(ch))}) AND disabled=0",
                                ch,
                            )
                        )
        skip_ids = list(set(done) | vg_done_sibs | excl_qids)
        if skip_ids:
            where.append(f"id NOT IN ({','.join('?' * len(skip_ids))})")
            args.extend(skip_ids)
    if module:
        where.append("module=?")
        args.append(module)
    if submodule:
        where.append("submodule=?")
        args.append(submodule)
    if tag3:
        where.append("tag3=?")
        args.append(tag3)
    if excl_subs:
        where.append(f"(submodule IS NULL OR submodule NOT IN ({','.join('?' * len(excl_subs))}))")
        args.extend(excl_subs)
    if real_only:
        where.append("is_real=1")
    if year:
        where.append("exam_year=?")
        args.append(year)
    if region:
        where.append("exam_region=?")
        args.append(region)
    where.append("disabled=0")
    if adaptive and "pool_tier" in db.table_cols(conn, "questions"):
        where.append("COALESCE(pool_tier,'main')!='variant'")
    clause = ("WHERE " + " AND ".join(where)) if where else ""
    # 默认随机抽题只取 id，强制走 covering 索引避免回表读大行（冷启动 10s+ → 亚秒）；
    # tag3 筛选时 idx_q_pick 不含 tag3，走 tag3 covering 索引避免回表读大行；
    # adaptive 排序引用 correct_ratio 不在索引内，保持默认计划
    if adaptive:
        src = "questions"
    elif tag3:
        src = "questions INDEXED BY idx_q_tag3_pick"
    else:
        src = "questions INDEXED BY idx_q_pick"
    ids: list[int] = []
    if not adaptive:
        pools = _pick_pools(conn, module, submodule, tag3, year, region, excl_subs)
        real_tiers = [pools[(1, 2)], pools[(1, 1)], pools[(1, 0)]]
        any_tiers = [
            pools[(1, 2)] + pools[(0, 3)],
            pools[(1, 1)] + pools[(0, 2)],
            pools[(0, 1)],
            pools[(1, 0)] + pools[(0, 0)],
        ]
        exclude: set = set(done) | vg_done_sibs | excl_qids
        if real_only:
            ids = _draw(real_tiers, limit, exclude)
        else:
            ids = _draw(real_tiers, max(1, round(limit * 0.6)), exclude)
            ids += _draw(any_tiers, limit - len(ids), exclude)
        # 若因同族跨会话排除导致不足，先放宽同族再放宽已做题（绝不放宽手动排除题）
        if len(ids) < limit and vg_done_sibs:
            ids += _draw(real_tiers if real_only else any_tiers, limit - len(ids), set(ids) | set(done) | excl_qids)
        if len(ids) < limit and done:
            ids += _draw(real_tiers if real_only else any_tiers, limit - len(ids), set(ids) | excl_qids)
    else:
        if not real_only:
            want_real = max(1, round(limit * 0.6))
            ids = [
                r["id"]
                for r in conn.execute(
                    f"SELECT id FROM {src} {clause} AND is_real=1 ORDER BY {order} LIMIT ?",
                    (*args, want_real),
                )
            ]
        if len(ids) < limit:
            placeholders = ",".join("?" * len(ids)) or "0"
            ids += [
                r["id"]
                for r in conn.execute(
                    f"SELECT id FROM {src} {clause} AND id NOT IN ({placeholders}) "
                    f"ORDER BY {order} LIMIT ?",
                    (*args, *ids, limit - len(ids)),
                )
            ]
        if uid and len(ids) < limit:
            where2 = [w for w in where if not w.startswith("id NOT IN")]
            base_args = []
            if module:
                base_args.append(module)
            if submodule:
                base_args.append(submodule)
            if tag3:
                base_args.append(tag3)
            if excl_subs:
                base_args.extend(excl_subs)
            if year:
                base_args.append(year)
            if region:
                base_args.append(region)
            clause2 = "WHERE " + " AND ".join(where2)
            skip_fallback = list(set(ids) | excl_qids)
            placeholders = ",".join("?" * len(skip_fallback)) or "0"
            ids += [
                r["id"]
                for r in conn.execute(
                    f"SELECT id FROM questions INDEXED BY {'idx_q_tag3_pick' if tag3 else 'idx_q_pick'} {clause2} AND id NOT IN ({placeholders}) "
                    "ORDER BY has_hs DESC, RANDOM() LIMIT ?",
                    (*base_args, *skip_fallback, limit - len(ids)),
                )
            ]
    random.shuffle(ids)
    rows = (
        conn.execute(
            f"SELECT * FROM questions WHERE id IN ({','.join('?' * len(ids))}) AND disabled=0",
            ids,
        ).fetchall()
        if ids
        else []
    )
    if len(rows) < len(ids):
        _pick_invalidate(module, submodule, tag3, year, region, excl_subs)
    conn.close()
    by_id = {}
    for r in rows:
        d = dict(r)
        d["options"] = json.loads(d.get("options") or "{}")
        d["option_imgs"] = json.loads(d.get("option_imgs") or "{}")
        db.attach_question_images(d)
        by_id[d["id"]] = d
    return [by_id[i] for i in ids if i in by_id]


def variant_questions(qid: int, limit: int = 5, uid: str | None = None) -> list[dict]:
    """按 variant_group_id 检索同模板「举一反三」变式题（支持软折叠题自动跳转 canonical_id）；
    传 uid 时排除本人已答对或已手动排除的题，并补齐难度分档。"""
    conn = db.get_conn()
    cols = db.table_cols(conn, "questions")
    if "variant_group_id" not in cols:
        conn.close()
        return []
    row = conn.execute(
        "SELECT id, canonical_id, variant_group_id FROM questions WHERE id=?", (qid,)
    ).fetchone()
    if not row:
        conn.close()
        return []
    target_id = row["canonical_id"] if ("canonical_id" in cols and row["canonical_id"]) else row["id"]
    vgid = row["variant_group_id"]
    if not vgid and target_id != row["id"]:
        trow = conn.execute("SELECT variant_group_id FROM questions WHERE id=?", (target_id,)).fetchone()
        vgid = trow["variant_group_id"] if trow else None
    if not vgid:
        conn.close()
        return []
    skip_ids: set[int] = {int(target_id), int(qid)}
    if uid:
        db._ensure_answer_log(conn)
        skip_ids.update(excluded_question_ids(conn, uid))
        skip_ids.update(
            r["question_id"]
            for r in conn.execute(
                "SELECT DISTINCT question_id FROM answer_log WHERE uid=? AND correct=1 AND question_id IS NOT NULL",
                (uid,),
            )
        )
    skip_list = sorted(skip_ids)
    ph = ",".join("?" * len(skip_list))
    rows = conn.execute(
        f"SELECT * FROM questions WHERE variant_group_id=? AND id NOT IN ({ph}) AND disabled=0 "
        "ORDER BY has_hs DESC, quality_score DESC, id LIMIT ?",
        (vgid, *skip_list, max(1, min(int(limit), 20))),
    ).fetchall()
    conn.close()
    out = []
    for r in rows:
        d = dict(r)
        d["options"] = json.loads(d.get("options") or "{}")
        d["option_imgs"] = json.loads(d.get("option_imgs") or "{}")
        db.attach_question_images(d)
        d["difficulty"] = difficulty.band(d.get("correct_ratio"), d.get("attempt_count"))
        d["difficulty_label"] = difficulty.label(d["difficulty"])
        out.append(d)
    return out


def questions_by_ids(ids: list[int]) -> list[dict]:
    if not ids:
        return []
    conn = db.get_conn()
    rows = conn.execute(
        f"SELECT * FROM questions WHERE id IN ({','.join('?' * len(ids))})", ids
    ).fetchall()
    conn.close()
    by_id = {}
    for r in rows:
        d = dict(r)
        d["options"] = json.loads(d.get("options") or "{}")
        d["option_imgs"] = json.loads(d.get("option_imgs") or "{}")
        db.attach_question_images(d)
        # B3：全站正确率 → 难度分档（1 最易…5 最难，样本不足 → None=待校准）
        d["difficulty"] = difficulty.band(d.get("correct_ratio"), d.get("attempt_count"))
        d["difficulty_label"] = difficulty.label(d["difficulty"])
        by_id[d["id"]] = d
    out = [by_id[i] for i in ids if i in by_id]
    out.sort(key=lambda q: (q.get("module") or "", q.get("submodule") or ""))
    return out


def grouped_ziliao_questions(limit: int = 10, uid: str | None = None) -> list[dict]:
    """资料分析材料题组：选若干材料，同材料题连续出，标注 组内序号/组题数。"""
    conn = db.get_conn()
    if "material_hash" not in db.table_cols(conn, "questions"):
        conn.close()
        return random_questions("ziliao", limit, uid=uid)
    out: list[dict] = []
    done: set[int] = set()
    excl_qids: set[int] = set()
    if uid:
        excl_qids = excluded_question_ids(conn, uid)
        done = {
            r["question_id"]
            for r in conn.execute(
                "SELECT DISTINCT question_id FROM (SELECT question_id FROM answer_log WHERE uid=? AND question_id IS NOT NULL ORDER BY created_at DESC LIMIT 3000)",
                (uid,),
            )
        }
    tu_ids = _tu_only_qids(conn)
    pt_cond = " AND COALESCE(pool_tier,'main')!='variant'" if "pool_tier" in db.table_cols(conn, "questions") else ""
    hashes = [r["material_hash"] for r in db._ziliao_material_hashes(conn, 32)]
    clean_groups: list[list] = []
    fallback_groups: list[list] = []
    for h in hashes:
        rows = conn.execute(
            f"SELECT * FROM questions WHERE module='ziliao' AND material_hash=? "
            f"AND disabled=0{pt_cond} ORDER BY id LIMIT 5",
            (h,),
        ).fetchall()
        if excl_qids:
            rows = [r for r in rows if r["id"] not in excl_qids]
        if len(rows) < 2:
            continue
        if done and any(r["id"] in done for r in rows):
            continue
        if any(r["id"] in tu_ids for r in rows):
            fallback_groups.append(rows)
        else:
            clean_groups.append(rows)
    for rows in clean_groups + fallback_groups:
        if len(out) >= limit:
            break
        for i, r in enumerate(rows):
            d = dict(r)
            d["options"] = json.loads(d.get("options") or "{}")
            d["option_imgs"] = json.loads(d.get("option_imgs") or "{}")
            db.attach_question_images(d)
            d["group_seq"] = f"{i + 1}/{len(rows)}"
            out.append(d)
    conn.close()
    if len(out) < limit:
        seen = {d["id"] for d in out}
        out += [q for q in random_questions("ziliao", limit - len(out), uid=uid) if q["id"] not in seen]
    return out


def question_counts() -> list[dict]:
    """各模块主池在架题量（不含 variant 变式池克隆题，走覆盖索引+部分索引扣减），进程内 60s 缓存。"""
    now = time.time()
    if db._QCOUNTS_CACHE[1] is not None and now - db._QCOUNTS_CACHE[0] < db._DIM_CACHE_TTL:
        return db._QCOUNTS_CACHE[1]
    conn = db.get_conn()
    rows = conn.execute(
        "SELECT module, COUNT(*) n FROM questions WHERE disabled=0 GROUP BY module ORDER BY n DESC"
    ).fetchall()
    var_map: dict[str, int] = {}
    if "pool_tier" in db.table_cols(conn, "questions"):
        for r in conn.execute(
            "SELECT module, COUNT(*) n FROM questions WHERE disabled=0 AND pool_tier='variant' GROUP BY module"
        ):
            var_map[r["module"]] = r["n"]
    conn.close()
    out = []
    for r in rows:
        net = max(0, int(r["n"]) - int(var_map.get(r["module"], 0)))
        if net > 0:
            out.append({"module": r["module"], "n": net})
    out.sort(key=lambda x: -x["n"])
    db._QCOUNTS_CACHE[0] = now
    db._QCOUNTS_CACHE[1] = out
    return out


def submodule_counts(module: str) -> list[dict]:
    """模块下题型组主池题量（不含 variant 变式池），进程内 60s 缓存（按 module 分桶）。"""
    now = time.time()
    ent = db._SUBMOD_COUNTS_CACHE.get(module)
    if ent is not None and now - ent[0] < db._DIM_CACHE_TTL:
        return ent[1]
    conn = db.get_conn()
    rows = conn.execute(
        "SELECT submodule, COUNT(*) n FROM questions WHERE module=? AND disabled=0 AND submodule IS NOT NULL AND submodule!='' "
        "GROUP BY submodule ORDER BY n DESC",
        (module,),
    ).fetchall()
    var_map: dict[str, int] = {}
    if "pool_tier" in db.table_cols(conn, "questions"):
        for r in conn.execute(
            "SELECT submodule, COUNT(*) n FROM questions "
            "WHERE module=? AND disabled=0 AND pool_tier='variant' AND submodule IS NOT NULL AND submodule!='' "
            "GROUP BY submodule",
            (module,),
        ):
            var_map[r["submodule"]] = r["n"]
    conn.close()
    out = []
    for r in rows:
        sub = r["submodule"]
        net = max(0, int(r["n"]) - int(var_map.get(sub, 0)))
        if net >= 8 or (sub == "图形推理" and net > 0):
            out.append({"submodule": sub, "n": net})
    out.sort(key=lambda x: -x["n"])
    out = out[:30]
    if len(db._SUBMOD_COUNTS_CACHE) >= 16:
        db._SUBMOD_COUNTS_CACHE.clear()
    db._SUBMOD_COUNTS_CACHE[module] = (now, out)
    return out


def real_filters() -> dict:
    """真题可用的年份/地区筛选项及题量（/api/real_filters），进程内 60s 缓存。"""
    now = time.time()
    if db._REAL_FILTERS_CACHE[1] is not None and now - db._REAL_FILTERS_CACHE[0] < db._DIM_CACHE_TTL:
        return db._REAL_FILTERS_CACHE[1]
    conn = db.get_conn()
    years = [
        dict(r)
        for r in conn.execute(
            "SELECT exam_year y, COUNT(*) n FROM questions WHERE is_real=1 AND exam_year IS NOT NULL "
            "GROUP BY exam_year ORDER BY exam_year DESC"
        )
    ]
    regions = [
        dict(r)
        for r in conn.execute(
            "SELECT exam_region r, COUNT(*) n FROM questions WHERE is_real=1 AND exam_region IS NOT NULL AND exam_region!='' "
            "GROUP BY exam_region HAVING n >= 20 ORDER BY n DESC"
        )
    ]
    conn.close()
    out = {"years": years, "regions": regions}
    db._REAL_FILTERS_CACHE[0] = now
    db._REAL_FILTERS_CACHE[1] = out
    return out


def get_explain_cache(key: str) -> dict | None:
    conn = db.get_conn()
    row = conn.execute("SELECT * FROM explain_cache WHERE key=?", (key,)).fetchone()
    if row:
        down = row["down"] or 0
        up = row["up"] or 0
        if down >= 3 and down > up:
            conn.close()
            return None
        conn.execute("UPDATE explain_cache SET hits=hits+1 WHERE key=?", (key,))
        conn.commit()
    conn.close()
    return dict(row) if row else None


def save_explain_cache(key: str, meta: dict, explanation: str):
    conn = db.get_conn()
    prev = conn.execute("SELECT hits, up, down FROM explain_cache WHERE key=?", (key,)).fetchone()
    if prev:
        p_up, p_down = prev["up"] or 0, prev["down"] or 0
        if p_down >= 3 and p_down > p_up:
            hits, up, down = 0, 0, 0
        else:
            hits, up, down = prev["hits"] or 0, p_up, p_down
    else:
        hits, up, down = 0, 0, 0
    conn.execute(
        "INSERT OR REPLACE INTO explain_cache (key, created_at, module, question_type, question_text, user_answer, explanation, qid, hits, up, down) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (
            key,
            time.time(),
            meta.get("module"),
            meta.get("question_type"),
            meta.get("question_text"),
            meta.get("user_answer"),
            explanation,
            meta.get("qid") if isinstance(meta.get("qid"), int) else None,
            hits,
            up,
            down,
        ),
    )
    conn.commit()
    conn.close()


def rate_explain(key: str, up: bool):
    conn = db.get_conn()
    col = "up" if up else "down"
    conn.execute(f"UPDATE explain_cache SET {col}={col}+1 WHERE key=?", (key,))
    conn.commit()
    conn.close()


def rate_question_hs(qid: int, up: bool):
    conn = db.get_conn()
    col = "hs_up" if up else "hs_down"
    conn.execute(f"UPDATE questions SET {col}={col}+1 WHERE id=?", (qid,))
    db.rescore_question(conn, qid)
    conn.commit()
    conn.close()


def set_question_hs_explanation(qid: int, text: str):
    conn = db.get_conn()
    conn.execute(
        "UPDATE questions SET hs_explanation=?, has_hs=?, updated_at=? WHERE id=?",
        (text, 1 if text else 0, time.time(), qid),
    )
    db.rescore_question(conn, qid)
    conn.commit()
    conn.close()


def export_questions(offset: int = 0, limit: int = 200, module: str | None = None, missing_only: bool = True) -> list[dict]:
    conn = db.get_conn()
    where = []
    args: list = []
    if module:
        where.append("module=?")
        args.append(module)
    if missing_only:
        where.append("(hs_explanation IS NULL OR hs_explanation='')")
    clause = ("WHERE " + " AND ".join(where)) if where else ""
    rows = conn.execute(
        f"SELECT id, module, submodule, question_type, question, options, option_imgs, answer, explanation FROM questions {clause} ORDER BY id LIMIT ? OFFSET ?",
        (*args, max(0, int(limit)), max(0, int(offset))),
    ).fetchall()
    conn.close()
    out = []
    for r in rows:
        d = dict(r)
        d["options"] = json.loads(d.get("options") or "{}")
        d["option_imgs"] = json.loads(d.get("option_imgs") or "{}")
        out.append(d)
    return out


