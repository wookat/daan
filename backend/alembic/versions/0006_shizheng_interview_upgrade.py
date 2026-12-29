"""shizheng topic/daily checkin and interview summary fields

Revision ID: 0006_shizheng_interview_upgrade
Revises: 0005_shenlun_grading_upgrade
Create Date: 2026-12-26

Idempotently adds:
- `topic_id`, `topic` columns on `shizheng_questions`
- `shizheng_daily_entries` table for daily shizheng cloud checkin
- `summary` column on `interview_sessions`
"""
from alembic import op

revision = "0006_shizheng_interview_upgrade"
down_revision = "0005_shenlun_grading_upgrade"
branch_labels = None
depends_on = None

_COLUMNS = (
    ("shizheng_questions", "topic_id", "TEXT"),
    ("shizheng_questions", "topic", "TEXT"),
    ("interview_sessions", "summary", "TEXT"),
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

    op.execute(
        """CREATE TABLE IF NOT EXISTS shizheng_daily_entries (
            day TEXT NOT NULL,
            uid TEXT NOT NULL,
            right INTEGER DEFAULT 0,
            total INTEGER DEFAULT 0,
            picks_json TEXT,
            secs_json TEXT,
            created_at REAL,
            PRIMARY KEY (day, uid)
        )"""
    )
    op.execute("CREATE INDEX IF NOT EXISTS idx_sde_uid_day ON shizheng_daily_entries(uid, day)")
    if "shizheng_questions" in tables:
        op.execute("CREATE INDEX IF NOT EXISTS idx_sz_topic ON shizheng_questions(topic_id)")


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS idx_sz_topic")
    op.execute("DROP INDEX IF EXISTS idx_sde_uid_day")
