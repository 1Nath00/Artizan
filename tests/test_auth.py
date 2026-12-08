"""Tests for the auth module."""

from datetime import datetime, timedelta, timezone

import pytest
from jose import jwt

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
    assert resp.status_code == 400
    assert "Username already registered" in resp.json()["detail"]


def test_register_duplicate_email(client, registered_user):
    resp = client.post(
        "/auth/register",
        json={
            "username": "otherusername",
            "email": registered_user["email"],
            "password": "Pass1234!",
        },
    )
    assert resp.status_code == 400
    assert "Email already registered" in resp.json()["detail"]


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
