"""Allow positive PDF page counts beyond two."""

import sqlalchemy as sa
from alembic import op

revision = "0010_multipage_pdf"
down_revision = "0009_real_medical_extraction"
branch_labels = None
depends_on = None

_TABLE = "medical_documents"
_CHECK = "ck_medical_documents_pages"


def upgrade() -> None:
    op.drop_constraint(_CHECK, _TABLE, type_="check")
    op.alter_column(_TABLE, "page_count", type_=sa.Integer())
    op.create_check_constraint(_CHECK, _TABLE, "page_count >= 1")


def downgrade() -> None:
    # Validate before narrowing. Never truncate or delete multipage records.
    op.create_check_constraint(
        "ck_restore_two_pages", _TABLE, "page_count BETWEEN 1 AND 2"
    )
    op.drop_constraint(_CHECK, _TABLE, type_="check")
    op.alter_column(_TABLE, "page_count", type_=sa.SmallInteger())
    op.execute(
        "ALTER TABLE medical_documents RENAME CONSTRAINT ck_restore_two_pages TO ck_medical_documents_pages"
    )
