from alembic import context

from trueup.db import session_factory
from trueup.models import Base

with session_factory().kw["bind"].connect() as connection:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()
