import uuid

import pytest

from queryproof.db import ADMIN, connect
from queryproof import prover as prover_module
from queryproof.prover import Prover


@pytest.fixture(scope="session")
def prover():
    return Prover(time_limit_s=5)


@pytest.fixture
def copies(monkeypatch):
    """Names of this test's copies that exist right now. Its own prefix keeps parallel test runs apart."""
    prefix = f"qp_copy_test{uuid.uuid4().hex[:8]}_"
    monkeypatch.setattr(prover_module, "COPY_PREFIX", prefix)

    def names():
        with connect(ADMIN, "postgres") as admin:
            return [r[0] for r in admin.execute("SELECT datname FROM pg_database WHERE starts_with(datname, %s)", [prefix])]
    return names
