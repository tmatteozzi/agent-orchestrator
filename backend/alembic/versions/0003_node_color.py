"""node color"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: Union[str, None] = "0002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("flow_nodes", sa.Column("color", sa.String(16), nullable=True))
    op.create_check_constraint(
        "ck_flow_nodes_color",
        "flow_nodes",
        "color IS NULL OR color IN ('red','orange','yellow','green','teal','blue','purple','pink')",
    )


def downgrade() -> None:
    op.drop_constraint("ck_flow_nodes_color", "flow_nodes", type_="check")
    op.drop_column("flow_nodes", "color")
