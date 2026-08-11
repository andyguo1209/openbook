# Security Configuration

Open Notebook supports local user accounts, revocable server-side sessions, per-user notebooks, and administrator-managed enrollment. There is no public registration endpoint.

## Enable accounts

For an existing single-password deployment, keep the former password for one startup:

```bash
OPEN_NOTEBOOK_PASSWORD=your-existing-strong-password
```

Migration 24 creates the account schema. The first login uses username `admin` and the configured password; existing notebooks, sources, notes, chats, and learning records are assigned to that bootstrap administrator. The login response contains an opaque session token. The original password is never used as an API bearer credential.

After the administrator exists, either keep `OPEN_NOTEBOOK_PASSWORD` configured or enable account mode explicitly:

```bash
OPEN_NOTEBOOK_AUTH_MODE=accounts
```

Use `OPEN_NOTEBOOK_AUTH_MODE=disabled` only for isolated local development. Never disable authentication on a network-accessible deployment.

## Manage users

Administrators manage learner accounts in **Settings → User accounts**. New users receive a temporary password and are marked for a password change. Disabling an account revokes all of its active sessions.

## API login

Exchange account credentials for a revocable session:

```bash
TOKEN=$(curl --fail --silent --show-error \
  -H 'Content-Type: application/json' \
  -d '{"username":"admin","password":"your-password"}' \
  http://localhost:5055/api/auth/login | jq -r .token)

curl -H "Authorization: Bearer $TOKEN" \
  http://localhost:5055/api/notebooks
```

Relevant endpoints:

- `POST /api/auth/login` — create a session.
- `GET /api/auth/me` — inspect the current user.
- `POST /api/auth/logout` — revoke the current session.
- `POST /api/auth/change-password` — change the current password.
- `GET/POST /api/auth/users` — list or create users (administrator only).
- `PATCH /api/auth/users/{id}/status` — enable or disable a user (administrator only).
- `POST /api/auth/users/{id}/reset-password` — reset a password and revoke sessions (administrator only).

## API key encryption

Provider credentials stored in the database require a separate encryption key:

```bash
OPEN_NOTEBOOK_ENCRYPTION_KEY=your-long-random-encryption-passphrase
```

Both `OPEN_NOTEBOOK_PASSWORD` and `OPEN_NOTEBOOK_ENCRYPTION_KEY` support Docker secrets through their `_FILE` variants. Back up the encryption key separately from the database; changing or losing it makes existing encrypted provider credentials unreadable.

## Production hardening

- Use HTTPS at the reverse proxy and restrict `CORS_ORIGINS` to the real frontend origin.
- Keep SurrealDB and port 5055 private; expose only the frontend/reverse proxy.
- Use unique passwords of at least eight characters and rotate temporary passwords promptly.
- Back up the SurrealDB data directory, uploaded files, and encryption key.
- Keep `/health`, `/docs`, and `/openapi.json` exposure appropriate for your network.
- Review logs for repeated 401/403 responses and disable accounts that should no longer have access.

## Unauthenticated endpoints

The following endpoints remain available without a user session:

- `/health`
- `/docs`
- `/openapi.json`
- `/redoc`
- `/api/auth/status`
- `/api/auth/login`
- `/api/config`

## Related

- [Environment Reference](environment-reference.md)
- [Reverse Proxy Configuration](reverse-proxy.md)
- [PDR-003: Multi-user learning workspaces](../7-DEVELOPMENT/decisions/PDR-003-multi-user-learning-workspaces.md)
