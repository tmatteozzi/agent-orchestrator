"""area labels in Spanish: rename nodes that still carry the old English default title

Only titles equal to the old default label of their own area change; a title the
user chose is left alone.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0006"
down_revision: Union[str, None] = "0005"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# area id: (old English label, new Spanish label)
RENAMES = {
    "bm": ("Business Model", "Modelo de Negocio"),
    "cx": ("Customer Success", "Éxito del Cliente"),
    "ac": ("Client Acquisition", "Adquisición de Clientes"),
}

_rename = sa.text("UPDATE flow_nodes SET title = :new WHERE area = :area AND title = :old")


def upgrade() -> None:
    for area, (old, new) in RENAMES.items():
        op.execute(_rename.bindparams(area=area, old=old, new=new))


def downgrade() -> None:
    for area, (old, new) in RENAMES.items():
        op.execute(_rename.bindparams(area=area, old=new, new=old))
