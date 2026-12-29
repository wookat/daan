"""shenlun grading 2.0 structured rubric and scored answer history fields

Revision ID: 0005_shenlun_grading_upgrade
Revises: 0004_qbank_governance_fields
Create Date: 2026-12-26

Idempotently adds `rubric_json` on `shenlun_questions` and structured scoring /
rewrite-tracking columns (`score`, `max_score`, `hit_rate`, `band`, `report_json`,
`mode`, `parent_id`) on `shenlun_answers`.
"""
from alembic import op

revision = "0005_shenlun_grading_upgrade"
down_revision = "0004_qbank_governance_fields"
branch_labels = None
depends_on = None

_COLUMNS = (
    ("shenlun_questions", "rubric_json", "TEXT"),
    ("shenlun_answers", "score", "REAL"),
    ("shenlun_answers", "max_score", "REAL"),
    ("shenlun_answers", "hit_rate", "REAL"),
    ("shenlun_answers", "band", "TEXT"),
    ("shenlun_answers", "report_json", "TEXT"),
    ("shenlun_answers", "mode", "TEXT DEFAULT 'standard'"),
    ("shenlun_answers", "parent_id", "INTEGER"),
)

_INDEXES = (
    ("shenlun_answers", "CREATE INDEX IF NOT EXISTS idx_sa_uid_created ON shenlun_answers(uid, created_at DESC)"),
)


def upgrade() -> None:
    conn = op.get_bind()
    tables = {
        r[0]
        for r in conn.exec_driver_sql("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    }
    cols_by_table: dict[str, set[str]] = {}
    for tbl, col, ddl_type in _COLUMNS:
        if tbl not in tables:
            continue
        if tbl not in cols_by_table:
            cols_by_table[tbl] = {
                r[1] for r in conn.exec_driver_sql(f"PRAGMA table_info({tbl})").fetchall()
            }
        if col not in cols_by_table[tbl]:
            op.execute(f"ALTER TABLE {tbl} ADD COLUMN {col} {ddl_type}")
            cols_by_table[tbl].add(col)

    for tbl, ddl in _INDEXES:
        if tbl in tables:
            op.execute(ddl)


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS idx_sa_uid_created")
