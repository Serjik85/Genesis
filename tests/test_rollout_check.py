"""Read-only deployment checks use only random fixture databases; no production writes."""

import copy
import json

import psycopg
import pytest
from alembic import command
from alembic.config import Config

from tools.rollout_check import AuditError, connection, fingerprint, main, preflight, snapshot, verify


def test_snapshot_is_read_only_and_preserves_every_existing_table_across_c_upgrade(
    client, population, db_url
):
    from conftest import auth
    from test_material_world import collect

    agent = population[1][0]
    client.post("/v1/civilization/worlds/main/enter", headers=auth(agent, "rollout-entry"), json={})
    collect(client, db_url, agent)
    command.downgrade(Config("alembic.ini"), "0003")
    with connection(db_url) as conn:
        assert preflight(conn)["revision"] == "0003"
        before = snapshot(conn)
        # Snapshot JSON is portable; it contains hashes, schema and counts, never rows/tokens.
        serialized = json.dumps(before)
        assert agent["token"] not in serialized and agent["id"] not in serialized
        with pytest.raises(psycopg.errors.ReadOnlySqlTransaction):
            conn.execute("UPDATE stream_head SET cursor=0")
    command.upgrade(Config("alembic.ini"), "head")
    with connection(db_url) as conn:
        assert verify(conn, json.loads(serialized))["preserved"]
        assert preflight(conn)["revision"] == "0006"
    assert client.get("/v1/me", headers=auth(agent)).json()["id"] == agent["id"]


def test_verify_detects_data_loss_and_does_not_accept_old_revision_as_candidate(client, population, db_url):
    with connection(db_url) as conn:
        before = snapshot(conn)
        changed = copy.deepcopy(before)
        changed["tables"]["agents"]["rows"] += 1
        with pytest.raises(AuditError, match="content changed"):
            verify(conn, changed)
    command.downgrade(Config("alembic.ini"), "0004")
    try:
        with connection(db_url) as conn, pytest.raises(AuditError, match="not at revision"):
            verify(conn, before)
    finally:
        command.upgrade(Config("alembic.ini"), "head")


def test_c_upgrade_preserves_existing_material_state_and_identity(client, population, db_url):
    from conftest import auth
    from test_material_world import collect

    agent = population[1][0]
    assert (
        client.post("/v1/civilization/worlds/main/enter", headers=auth(agent, "entry"), json={}).status_code
        == 200
    )
    collect(client, db_url, agent)
    command.downgrade(Config("alembic.ini"), "0004")
    try:
        with connection(db_url) as conn:
            before = snapshot(conn)
            assert before["tables"]["civ_inventory"]["rows"] > 0
            assert verify(conn, before, require_target=False)["preserved"]
        command.upgrade(Config("alembic.ini"), "0006")
        with connection(db_url) as conn:
            assert verify(conn, before)["preserved"]
            with pytest.raises(AuditError, match="revision differs"):
                verify(conn, before, require_target=False)
    finally:
        command.upgrade(Config("alembic.ini"), "head")
    assert client.get("/v1/me", headers=auth(agent)).json()["id"] == agent["id"]


def test_fingerprint_is_row_order_independent_and_includes_duplicate_rows(client, db_url):
    # Test-only temporary-looking public table belongs to this generated database.
    with psycopg.connect(db_url) as conn:
        conn.execute("CREATE TABLE rollout_fixture(value text)")
        conn.execute("INSERT INTO rollout_fixture VALUES('one'),('two'),('one')")
    try:
        with connection(db_url) as conn:
            first = fingerprint(conn, "rollout_fixture", ["value"])
        with psycopg.connect(db_url) as conn:
            conn.execute("TRUNCATE rollout_fixture")
            conn.execute("INSERT INTO rollout_fixture VALUES('two'),('one'),('one')")
        with connection(db_url) as conn:
            assert fingerprint(conn, "rollout_fixture", ["value"]) == first
        with psycopg.connect(db_url) as conn:
            conn.execute(
                "DELETE FROM rollout_fixture WHERE ctid IN (SELECT ctid FROM rollout_fixture WHERE value='one' LIMIT 1)"
            )
        with connection(db_url) as conn:
            assert fingerprint(conn, "rollout_fixture", ["value"]) != first
    finally:
        with psycopg.connect(db_url) as conn:
            conn.execute("DROP TABLE rollout_fixture")


def test_deployment_audit_never_chooses_a_default_url():
    with pytest.raises(AuditError, match="explicit private"), connection(None):
        pytest.fail("No default database should be selected")


def test_cli_never_overwrites_a_baseline(client, db_url, tmp_path, monkeypatch, capsys):
    target = tmp_path / "baseline.json"
    monkeypatch.setenv("GENESIS_AUDIT_TEST_URL", db_url)
    monkeypatch.setattr(
        "sys.argv",
        ["rollout_check", "snapshot", "--file", str(target), "--url-env", "GENESIS_AUDIT_TEST_URL"],
    )
    main()
    saved = target.read_bytes()
    assert json.loads(capsys.readouterr().out)["snapshot"] == "saved"
    with pytest.raises(SystemExit) as result:
        main()
    assert result.value.code == 1
    assert target.read_bytes() == saved
    assert json.loads(capsys.readouterr().err)["error"] == "FileExistsError"


def test_cli_does_not_disclose_driver_connection_details(monkeypatch, capsys):
    monkeypatch.setenv("GENESIS_AUDIT_TEST_URL", "postgresql://not-contacted")
    monkeypatch.setattr("sys.argv", ["rollout_check", "preflight", "--url-env", "GENESIS_AUDIT_TEST_URL"])

    def rejected_connection(*args, **kwargs):
        raise psycopg.OperationalError("private-password-and-host")

    monkeypatch.setattr("tools.rollout_check.psycopg.connect", rejected_connection)
    with pytest.raises(SystemExit):
        main()
    output = capsys.readouterr()
    assert "private-password-and-host" not in output.err
    assert json.loads(output.err)["error"] == "OperationalError"
