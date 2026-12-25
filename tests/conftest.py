"""Les tests tournent sur une base PostgreSQL dédiée (TEST_DATABASE_URL), vidée avant chaque test."""
from __future__ import annotations

import os
import re
from pathlib import Path

import pytest
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")
if not os.environ.get("TEST_DATABASE_URL"):
    pytest.exit("TEST_DATABASE_URL manquant (voir .env.example)", returncode=2)
os.environ["DATABASE_URL"] = os.environ["TEST_DATABASE_URL"]
os.environ.setdefault("SECRET_KEY", "cle-de-test")

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.db import Base, SessionLocal, engine  # noqa: E402
from app.init_db import init_db  # noqa: E402
from app.main import app  # noqa: E402

FIXTURES = ROOT / "tests" / "fixtures"


@pytest.fixture(scope="session", autouse=True)
def schema():
    Base.metadata.drop_all(engine)
    init_db()
    yield


@pytest.fixture(autouse=True)
def clean_tables():
    with engine.begin() as conn:
        conn.execute(text("TRUNCATE corrections, transactions, import_rejets, imports, budgets, users "
                          "RESTART IDENTITY CASCADE"))
    yield


@pytest.fixture
def db():
    with SessionLocal() as session:
        yield session


def fixture_bytes(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


class Browser:
    """Client HTTP qui sait lire le jeton CSRF des formulaires."""

    def __init__(self):
        self.client = TestClient(app)

    def csrf(self, path: str = "/connexion") -> str:
        html = self.client.get(path).text
        return re.search(r'name="csrf" value="([^"]+)"', html).group(1)

    def signup(self, email: str, password: str = "motdepasse-solide", nom: str = "Test"):
        token = self.csrf("/inscription")
        return self.client.post("/inscription", data={"nom": nom, "email": email, "mot_de_passe": password,
                                                      "csrf": token}, follow_redirects=False)

    def upload(self, *names: str):
        token = self.csrf("/import")
        files = [("fichiers", (n, fixture_bytes(n), "text/csv")) for n in names]
        return self.client.post("/import", data={"csrf": token}, files=files)


@pytest.fixture
def browser():
    return Browser()


@pytest.fixture
def other_browser():
    return Browser()
