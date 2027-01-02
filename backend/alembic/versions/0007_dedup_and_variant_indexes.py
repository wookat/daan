"""dedupe index table and variant count partial index

Revision ID: 0007_dedup_and_variant_indexes
Revises: 0006_shizheng_interview_upgrade
Create Date: 2027-01-02

Idempotently adds:
- `question_dedupe_index(qid, dk, updated_at)` + `idx_qdi_dk` for O(log N) normalized dedup on import
- `idx_q_variant_counts` partial index on `questions(module, submodule, tag3)` where `disabled=0 AND pool_tier='variant'`
  so counts (`question_counts`, `submodule_counts`, `tag3_counts`, `_question_stats`) exclude `variant` clones
  without breaking covering-index plans on the wide `questions` table.
"""
from alembic import op

revision = "0007_dedup_and_variant_indexes"
down_revision = "0006_shizheng_interview_upgrade"
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()
    tables = {
        r[0]
        for r in conn.exec_driver_sql("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    }
    op.execute(
        """CREATE TABLE IF NOT EXISTS question_dedupe_index (
            qid INTEGER PRIMARY KEY,
            dk TEXT NOT NULL,
            updated_at REAL
        )"""
    )
    op.execute("CREATE INDEX IF NOT EXISTS idx_qdi_dk ON question_dedupe_index(dk)")
    if "questions" in tables:
        cols = {
            r[1] for r in conn.exec_driver_sql("PRAGMA table_info(questions)").fetchall()
        }
        if "pool_tier" in cols:
            op.execute(
                "CREATE INDEX IF NOT EXISTS idx_q_variant_counts "
                "ON questions(module, submodule, tag3) "
                "WHERE disabled=0 AND pool_tier='variant'"
            )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS idx_q_variant_counts")
    op.execute("DROP INDEX IF EXISTS idx_qdi_dk")
