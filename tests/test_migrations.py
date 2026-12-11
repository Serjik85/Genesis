from alembic import command
from alembic.config import Config


def test_migration_round_trip_in_generated_database(client, db_url):
    # db_url belongs exclusively to this suite; never downgrade user data.
    command.downgrade(Config("alembic.ini"), "base")
    command.upgrade(Config("alembic.ini"), "head")
    assert client.get("/health/ready").json()["status"] == "ready"
    assert client.get("/v1/capabilities").json()["registration_open"] is False
