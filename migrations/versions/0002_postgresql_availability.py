"""Add database-enforced availability on PostgreSQL."""
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade():
    if op.get_context().dialect.name == "postgresql":
        op.execute("CREATE EXTENSION IF NOT EXISTS btree_gist")
        op.execute("""
            ALTER TABLE bookings ADD CONSTRAINT booking_vehicle_no_overlap
            EXCLUDE USING gist (car_id WITH =, daterange(pickup_date, return_date, '[)') WITH &&)
            WHERE (status IN ('pending', 'confirmed', 'completed'))
        """)


def downgrade():
    if op.get_context().dialect.name == "postgresql":
        op.execute("ALTER TABLE bookings DROP CONSTRAINT booking_vehicle_no_overlap")
