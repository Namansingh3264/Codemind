from alembic import context
from sqlalchemy import URL, create_engine
from app.db import database

engine = create_engine(URL.create("sqlite", database=str(database())))
with engine.connect() as connection:
    connection.exec_driver_sql("PRAGMA journal_mode=WAL")
    connection.exec_driver_sql("PRAGMA foreign_keys=ON")
    connection.commit()
    context.configure(connection=connection)
    with context.begin_transaction():
        context.run_migrations()
