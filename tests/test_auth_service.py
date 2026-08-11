import pytest

from open_notebook import auth_service
from open_notebook.auth_service import hash_password, verify_password


def test_password_hash_round_trip_and_salt_randomness():
    first = hash_password("correct horse battery staple")
    second = hash_password("correct horse battery staple")

    assert first != second
    assert verify_password("correct horse battery staple", first)
    assert not verify_password("wrong password", first)


def test_password_verification_rejects_malformed_hashes():
    assert not verify_password("password", "")
    assert not verify_password("password", "unknown:salt:digest")


@pytest.mark.asyncio
async def test_authenticate_token_avoids_surreal_reserved_session_variable(
    monkeypatch,
):
    calls = []

    async def fake_repo_query(query, variables=None):
        calls.append((query, variables or {}))
        if len(calls) == 1:
            return [
                {
                    "id": "auth_session:test",
                    "owner": {
                        "id": "app_user:test",
                        "username": "learner",
                        "display_name": "Learner",
                        "role": "learner",
                        "status": "active",
                    },
                }
            ]
        return []

    monkeypatch.setattr(auth_service, "repo_query", fake_repo_query)

    user = await auth_service.authenticate_token("opaque-token")

    assert user and user.username == "learner"
    assert "$session_record" in calls[1][0]
    assert "session_record" in calls[1][1]
    assert "session" not in calls[1][1]


@pytest.mark.asyncio
async def test_authenticate_token_survives_last_seen_write_conflict(monkeypatch):
    async def fake_repo_query(query, variables=None):
        if "SELECT * FROM auth_session" in query:
            return [
                {
                    "id": "auth_session:test",
                    "owner": {
                        "id": "app_user:test",
                        "username": "learner",
                        "display_name": "Learner",
                        "role": "learner",
                        "status": "active",
                    },
                }
            ]
        raise RuntimeError("transaction conflict")

    monkeypatch.setattr(auth_service, "repo_query", fake_repo_query)

    user = await auth_service.authenticate_token("opaque-token")

    assert user and user.username == "learner"
