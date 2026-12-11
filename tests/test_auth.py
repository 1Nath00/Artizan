"""Pruebas del módulo de autenticación."""

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory
from jose import jwt
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError

from app.auth.service import create_access_token
from app.config import ALGORITHM, SECRET_KEY


def test_register_success(client):
    resp = client.post(
        "/auth/register",
        json={"username": "newuser", "email": "new@example.com", "password": "Pass1234!"},
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["username"] == "newuser"
    assert data["email"] == "new@example.com"
    assert "hashed_password" not in data


def test_register_duplicate_username(client, registered_user):
    resp = client.post(
        "/auth/register",
        json={
            "username": registered_user["username"],
            "email": "other@example.com",
            "password": "Pass1234!",
        },
    )
    assert resp.status_code == 201
    assert resp.json()["username"] == registered_user["username"]
    assert resp.json()["email"] == "other@example.com"

    for email, password in [
        (registered_user["email"], registered_user["password"]),
        ("other@example.com", "Pass1234!"),
    ]:
        login = client.post("/auth/login", json={"email": email, "password": password})
        assert login.status_code == 200
        me = client.get(
            "/auth/me",
            headers={"Authorization": f"Bearer {login.json()['access_token']}"},
        )
        assert me.status_code == 200
        assert me.json()["email"] == email


@pytest.mark.parametrize("same_username", [True, False])
def test_register_duplicate_email(client, registered_user, same_username):
    resp = client.post(
        "/auth/register",
        json={
            "username": registered_user["username"] if same_username else "otherusername",
            "email": registered_user["email"],
            "password": "Pass1234!",
        },
    )
    assert resp.status_code == 400
    assert "Email already registered" in resp.json()["detail"]


def test_username_index_migration_preserves_users_and_email_uniqueness():
    root = Path(__file__).resolve().parents[1]
    config = Config(str(root / "alembic.ini"))
    config.set_main_option("script_location", str(root / "alembic"))
    migration = ScriptDirectory.from_config(config).get_revision("a8e2d9c4b571").module
    engine = create_engine("sqlite://")

    with engine.begin() as connection:
        connection.execute(text(
            "CREATE TABLE users (id INTEGER PRIMARY KEY, "
            "username TEXT NOT NULL, email TEXT NOT NULL)"
        ))
        connection.execute(text("CREATE UNIQUE INDEX ix_users_username ON users (username)"))
        connection.execute(text("CREATE UNIQUE INDEX ix_users_email ON users (email)"))
        connection.execute(text("INSERT INTO users VALUES (1, 'same', 'first@example.com')"))

        with Operations.context(MigrationContext.configure(connection)):
            migration.upgrade()

        connection.execute(text("INSERT INTO users VALUES (2, 'same', 'second@example.com')"))
        assert connection.execute(text("SELECT COUNT(*) FROM users")).scalar_one() == 2
        username_index = next(
            index for index in inspect(connection).get_indexes("users")
            if index["name"] == "ix_users_username"
        )
        assert not username_index["unique"]
        with pytest.raises(IntegrityError), connection.begin_nested():
            connection.execute(text("INSERT INTO users VALUES (3, 'other', 'first@example.com')"))

        connection.execute(text("DELETE FROM users WHERE id = 2"))
        with Operations.context(MigrationContext.configure(connection)):
            migration.downgrade()
        username_index = next(
            index for index in inspect(connection).get_indexes("users")
            if index["name"] == "ix_users_username"
        )
        assert username_index["unique"]
        email = connection.execute(text("SELECT email FROM users WHERE id = 1")).scalar_one()
        assert email == "first@example.com"
    engine.dispose()


def test_login_success(client, registered_user):
    resp = client.post(
        "/auth/login",
        json={
            "email": registered_user["email"],
            "password": registered_user["password"],
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert "access_token" in data
    assert data["token_type"] == "bearer"
    payload = jwt.decode(data["access_token"], SECRET_KEY, algorithms=[ALGORITHM])
    assert payload["sub"] == registered_user["email"]
    assert "exp" not in payload


def test_create_access_token_removes_expiration_from_input():
    token = create_access_token({"sub": "user@example.com", "exp": 1})
    payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
    assert "exp" not in payload


def test_expired_existing_token_is_rejected(client, registered_user):
    token = jwt.encode(
        {
            "sub": registered_user["email"],
            "exp": datetime.now(timezone.utc) - timedelta(minutes=1),
        },
        SECRET_KEY,
        algorithm=ALGORITHM,
    )
    resp = client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 401


def test_login_wrong_password(client, registered_user):
    resp = client.post(
        "/auth/login",
        json={"email": registered_user["email"], "password": "wrongpassword"},
    )
    assert resp.status_code == 401


def test_login_unregistered_email_shows_registration_message(client):
    resp = client.post(
        "/auth/login",
        json={"email": "notregistered@example.com", "password": "Pass1234!"},
    )

    assert resp.status_code == 401
    assert resp.json()["detail"] == (
        "No hay una cuenta registrada con este correo. Regístrate para continuar."
    )


def test_get_current_user(client, auth_headers, registered_user):
    resp = client.get("/auth/me", headers=auth_headers)
    assert resp.status_code == 200
    assert resp.json()["username"] == registered_user["username"]


def test_get_current_user_unauthenticated(client):
    resp = client.get("/auth/me")
    assert resp.status_code == 401
