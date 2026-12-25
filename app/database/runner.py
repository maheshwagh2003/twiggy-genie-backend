import anyio

from app.database.connection import SessionLocal


async def db_call(fn):
    """Run fn(db) in a worker thread with its own session. Threads finish even if the client disconnects."""
    def work():
        with SessionLocal() as db:
            return fn(db)
    return await anyio.to_thread.run_sync(work)