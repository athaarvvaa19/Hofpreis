"""Database fixtures. API/DB tests need PostgreSQL (pg_trgm); they are skipped when it is unreachable.

Uses a SEPARATE database `hofpreis_test` on the compose server (port 5433), created if missing and
never touching the app database. Override with TEST_DATABASE_URL.
"""
import os
from datetime import date

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

TEST_URL = os.environ.get("TEST_DATABASE_URL", "postgresql+psycopg2://hofpreis:hofpreis@localhost:5433/hofpreis_test")


@pytest.fixture(scope="session")
def engine():
    url = make_url(TEST_URL)
    try:
        admin = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
        with admin.connect() as c:
            if not c.scalar(text("SELECT 1 FROM pg_database WHERE datname=:n"), {"n": url.database}):
                c.execute(text(f'CREATE DATABASE "{url.database}"'))
        eng = create_engine(url)
        with eng.begin() as c:
            c.execute(text("CREATE EXTENSION IF NOT EXISTS pg_trgm"))
    except Exception as e:  # noqa: BLE001
        pytest.skip(f"PostgreSQL not reachable for DB tests: {e.__class__.__name__}")
    from app.database import models
    models.Base.metadata.drop_all(eng)
    models.Base.metadata.create_all(eng)
    yield eng
    eng.dispose()


@pytest.fixture()
def db(engine):
    from app.database import models as m
    Session = sessionmaker(bind=engine, expire_on_commit=False)
    with engine.begin() as c:
        for t in reversed(m.Base.metadata.sorted_tables):
            c.execute(text(f'TRUNCATE "{t.name}" RESTART IDENTITY CASCADE'))
    s = Session()
    yield s
    s.close()


@pytest.fixture()
def seeded(db):
    from app.database.models import Chain, DataSource, PriceObservation, Product
    rewe, lidl = Chain(name="REWE", chain_type="supermarket"), Chain(name="Lidl", chain_type="discounter")
    src = DataSource(name="test-source", source_type="dataset")
    db.add_all([rewe, lidl, src]); db.flush()
    p1 = Product(chain_id=rewe.id, name="Butter 250g", name_normalized="butter 250g", package_quantity=250, package_unit="g", size_source="label")
    p2 = Product(chain_id=lidl.id, name="Milsani Butter", name_normalized="milsani butter")
    db.add_all([p1, p2]); db.flush()
    db.add_all([
        PriceObservation(product_id=p1.id, chain_id=rewe.id, price=2.19, unit_price=8.76, unit_price_unit="kg", observation_date=date(2026, 1, 1), source_id=src.id, region="Bavaria"),
        PriceObservation(product_id=p1.id, chain_id=rewe.id, price=2.39, unit_price=9.56, unit_price_unit="kg", observation_date=date(2026, 3, 1), source_id=src.id, region="Bavaria"),
        PriceObservation(product_id=p2.id, chain_id=lidl.id, price=1.89, observation_date=date(2026, 2, 1), source_id=src.id),
    ])
    db.commit()
    return dict(p1=p1.id, p2=p2.id)


@pytest.fixture()
def client(engine, db):
    from fastapi.testclient import TestClient
    from app.database.connection import get_db
    from app.main import app
    app.dependency_overrides[get_db] = lambda: iter([db])
    yield TestClient(app)   # no `with`: skips the app startup that targets the real database
    app.dependency_overrides.clear()
