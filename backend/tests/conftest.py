import os

os.environ.setdefault("DATABASE_URL", "postgresql://lab@127.0.0.1:15432/lab")
os.environ.setdefault("REDIS_URL", "redis://127.0.0.1:16379/0")
os.environ.setdefault("JWT_SECRET", "dispatch-test-secret-0123456789abcdef")

from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient
from redis.exceptions import RedisError

from src.app import app
from src.cache import client as redis_client
from src.config import settings
from src.database import migrate, pool
from src.security import issue_token


@pytest.fixture(scope="session")
def _schema():
    try:
        with psycopg.connect(settings.database_url, autocommit=True, connect_timeout=2) as conn:
            conn.execute("DROP SCHEMA public CASCADE")
            conn.execute("CREATE SCHEMA public")
        redis_client.ping()
    except (psycopg.OperationalError, RedisError):
        pytest.skip("Dispatch integration tests need PostgreSQL and Redis.")
    pool.open(wait=True)
    migrate()
    yield
    pool.close()


@pytest.fixture(scope="session")
def client(_schema):
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def make_user(_schema):
    def make(role="analyst"):
        user_id = uuid4()
        with pool.connection() as conn:
            conn.execute(
                "INSERT INTO users(id, username, role, password_hash) VALUES (%s,%s,%s,%s)",
                (user_id, f"u-{user_id.hex[:12]}", role, "x"),
            )
        return user_id
    return make


@pytest.fixture
def auth(make_user):
    def make(role="analyst"):
        return {"Authorization": f"Bearer {issue_token(str(make_user(role)))}"}
    return make
