import pytest

from tracker import begrenzung, create_app, db

SCHULE = {"kennung": "9999", "name": "Musterschule", "bundesland": "DE-HE",
          "kreis": "06999", "schulform": "gymnasium"}


@pytest.fixture
def app(tmp_path):
    begrenzung.leeren()
    return create_app({"DATA_DIR": str(tmp_path), "TESTING": True})


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def conn(tmp_path):
    c = db.connect(str(tmp_path / "t.db"))
    db.migrate(c)
    yield c
    c.close()


@pytest.fixture
def conn_app(app):
    c = db.connect(app.config["DB_PATH"])
    yield c
    c.close()


def _anmelden(client, schule=None, ip="192.0.2.5"):
    r = client.post("/api/v2/anmeldung", json={"schule": schule or SCHULE, "kontakt": "k@example.org"},
                    environ_base={"REMOTE_ADDR": ip})
    d = r.get_json()
    return d["token"], d["instanz"]


@pytest.fixture
def client_mit_instanz(client):
    token, iid = _anmelden(client)
    return client, token, iid
