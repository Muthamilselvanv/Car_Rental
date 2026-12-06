"""Preserve contact subjects and callback numbers."""

from alembic import op
import sqlalchemy as sa

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("inquiries", sa.Column("phone", sa.String(24), nullable=True))
    op.add_column("inquiries", sa.Column("subject", sa.String(32), nullable=True))


def downgrade():
    with op.batch_alter_table("inquiries") as table:
        table.drop_column("subject")
        table.drop_column("phone")
