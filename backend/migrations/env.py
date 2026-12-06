import asyncio

from alembic import context
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from app.config import get_settings
from app.models import Base
from app.runtime import database_event_loop

target_metadata = Base.metadata


def include_object(obj, name, type_, reflected, compare_to):
    # These PostgreSQL-only derived objects are managed by revision 0006, not the ORM.
    if reflected and type_ in {"column", "index"} and obj.table.name == "rag_chunks":
        return name not in {"search_terms", "rag_chunks_bm25"}
    return True


def migrate(connection):
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        compare_type=True,
        include_object=include_object,
    )
    with context.begin_transaction():
        context.run_migrations()


async def online():
    engine = create_async_engine(get_settings().database_url, poolclass=NullPool)
    async with engine.connect() as connection:
        await connection.run_sync(migrate)
    await engine.dispose()


if context.is_offline_mode():
    context.configure(
        url=get_settings().database_url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()
else:
    asyncio.run(online(), loop_factory=database_event_loop)
