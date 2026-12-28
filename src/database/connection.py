from pathlib import Path
from dotenv import load_dotenv
from sqlalchemy import create_engine, text, URL
import os

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")

url = URL.create(
    drivername="postgresql+psycopg",
    username=os.environ["POSTGRES_USER"],
    password=os.environ["POSTGRES_PASSWORD"],
    host=os.environ["POSTGRES_HOST"],
    port=int(os.environ["POSTGRES_PORT"]),
    database=os.environ["POSTGRES_DB"]
)

engine = create_engine(
    url,
    pool_pre_ping=True
)

if __name__ == "__main__":
    with engine.connect() as connection:
        result = connection.execute(text("""
            SELECT
                current_database() AS database,
                current_user AS username,
                version() AS version
        """))

        for row in result.mappings():
            print(dict(row))

    print("Database connection successful.")
    engine.dispose()
