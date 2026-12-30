# Deploying PolyMD with Docker & Coolify

PolyMD ships a lightweight, **Python-only** container image (with `git` and CA certificates — **no Node.js or Chromium**). Precompiled Marp slides are delivered directly as static `.html` and `.pdf` artifacts (see [ADR-0003](../adr/0003-precompiled-marp-slides-with-ci-workflows.md)).

---

## 1. Quick Start (Docker Compose)

```bash
cp .env.example .env
cp polymd.yaml.example polymd.yaml
# Edit .env with strong values for POLYMD_ADMIN_KEY and AUTH_SECRET_KEY (32+ chars).
# Edit polymd.yaml with your course repositories (use *_env variable names only).
docker compose up -d --build
```

The container listens on port **`8000`**, exposes **`GET /healthz`** (`200 OK`) for health checks, and persists both cloned course repositories and the default SQLite database (`/app/data_persist/polymd.db`) inside **`/app/data_persist`**.

`entrypoint.sh` starts as `root` only long enough to ensure `/app/data_persist` exists and is owned by the non-root `polymd` user (`uid/gid 10001`), then drops privileges with `setpriv` and `exec`s `polymd serve`.

---

## 2. Coolify Setup

1. **Create a new resource** in Coolify pointing to the PolyMD repository (or your fork) using either:
   - **Dockerfile** build pack (root `Dockerfile`, exposed port `8000`), or
   - **Docker Compose** build pack (`docker-compose.yml`).
2. **Configure persistent storage**:
   - Mount a persistent volume to **`/app/data_persist`** (stores SQLite database and shallow Git clones under `/app/data_persist/courses/<slug>`).
   - Mount your **`polymd.yaml`** read-only to **`/app/polymd.yaml`** (or override its location with `POLYMD_CONFIG`).
3. **Configure health check**:
   - Path: **`/healthz`**
   - Port: **`8000`**
   - Expected status: **`200`**
4. **Set environment variables** in Coolify (mark all secrets as *Secret*):
   - See section 3 below.
5. **Deploy** and verify `https://<your-domain>/healthz` returns `200 OK`.

---

## 3. Environment Variables

| Variable | Required | Default | Purpose |
| --- | --- | --- | --- |
| `ENV` | No | `production` (in container) | Enables strict production startup secret checks when set to `production`. |
| `POLYMD_CONFIG` | No | `/app/polymd.yaml` | Path to the platform configuration file. |
| `HOST` | No | `0.0.0.0` | Server bind address. |
| `PORT` | No | `8000` | Server bind port (`1`–`65535`). |
| `POLYMD_ADMIN_KEY` | **Yes** (`ENV=production`) | — | Platform Super-Admin password (`/login`, `/admin`). |
| `AUTH_SECRET_KEY` | **Yes** (`ENV=production`) | — | HMAC-SHA256 session signing key (**minimum 32 characters**). Generate with `python -c "import secrets; print(secrets.token_hex(32))"`. |
| `COOKIE_SECURE` | No | `false` | Force `Secure` cookie flag (automatically enabled when `ENV=production` or behind HTTPS proxy). |
| `DATABASE_URL` | No | `sqlite:////app/data_persist/polymd.db` | SQLAlchemy database URL (see section 6 for PostgreSQL). |
| `INSTALL_POSTGRES` | Build arg | `false` | Set to `true` when building the image to install `polymd[postgres]` (`psycopg[binary]`). |

Course-specific secrets (Git tokens, SSH key paths, course passwords, webhook secrets) are referenced **by variable name** in `polymd.yaml` (for example `token_env`, `student_password_env`, `demo_password_env`, `teacher_password_env`, `webhook_secret_env`) and configured in Coolify alongside the variables above.

---

## 4. Reverse Proxy & `X-Forwarded-Proto`

Coolify's Traefik/Caddy proxy terminates TLS and forwards HTTP requests to port `8000` with proxy headers:

- **`X-Forwarded-Proto`**: PolyMD marks session cookies `Secure` when `X-Forwarded-Proto: https` is present (and always when `ENV=production` or `COOKIE_SECURE=true`).
- **`X-Forwarded-For` / `X-Real-IP`**: PolyMD extracts the client IP (leftmost non-empty `X-Forwarded-For`, falling back to `X-Real-IP`, then peer address) for login lockout and sliding-window rate limiting (login, quiz submit, and webhooks).

Ensure your reverse proxy forwards `X-Forwarded-Proto`, `X-Forwarded-For`, and `Host` headers intact.

---

## 5. Forgejo & GitHub Push Webhooks

To trigger automatic course synchronization when a course repository is pushed:

1. Generate a high-entropy webhook secret and store it in your deployment environment under the variable name declared in `polymd.yaml`:
   ```yaml
   courses:
     - slug: "intro-python"
       webhook_secret_env: "INTRO_PY_WEBHOOK_SECRET"
   ```
2. Configure the webhook in **Forgejo** or **GitHub**:
   - **URL**: `https://<your-domain>/api/webhooks/sync/<slug>`
   - **Method**: `POST`
   - **Content-Type**: `application/json`
   - **Event**: *Push events*
   - **Secret**: Same value as `INTRO_PY_WEBHOOK_SECRET`
3. PolyMD verifies signatures in constant time and accepts:
   - `X-Hub-Signature-256: sha256=<hex_digest>` (GitHub / Forgejo)
   - `X-Forgejo-Signature: <hex_digest>` or `sha256=<hex_digest>` (Forgejo)
   - `Authorization: Bearer <secret>` (manual / CI triggers)

Requests with an unconfigured secret return `403`, invalid or missing signatures return `401`, and bursts exceeding the webhook rate limit (30 req / 60s) return `429` with `Retry-After`.

---

## 6. Switching from SQLite to PostgreSQL

PolyMD uses SQLAlchemy 2.x and Alembic migrations that run automatically on startup (see [ADR-0004](../adr/0004-sqlalchemy-alembic-sqlite-to-postgres.md)).

### With Docker Compose

1. In `.env`, set:
   ```dotenv
   INSTALL_POSTGRES=true
   POSTGRES_DB=polymd
   POSTGRES_USER=polymd
   POSTGRES_PASSWORD=replace-with-strong-postgres-password
   DATABASE_URL=postgresql+psycopg://polymd:<url-encoded-password>@postgres:5432/polymd
   ```
2. Rebuild and start with the `postgres` profile:
   ```bash
   docker compose --profile postgres up -d --build
   ```

### With Coolify

1. Provision a PostgreSQL 16 service in Coolify (or point to an external managed instance).
2. Add build argument **`INSTALL_POSTGRES=true`** on the PolyMD application so `psycopg[binary]` is installed into `.venv`.
3. Set **`DATABASE_URL`** to:
   ```text
   postgresql+psycopg://<user>:<password>@<host>:5432/<database>
   ```
4. Redeploy. PolyMD runs Alembic migrations automatically against PostgreSQL on boot.

> [!TIP]
> `/app/data_persist` is still required when using PostgreSQL because shallow Git clones of remote course repositories are stored under `/app/data_persist/courses/<slug>`.

---

## 7. Security & Operations Checklist

- [ ] `ENV=production`, `POLYMD_ADMIN_KEY`, and a 32+ character `AUTH_SECRET_KEY` are set.
- [ ] HTTPS is terminated by the reverse proxy and `X-Forwarded-Proto: https` is forwarded.
- [ ] Backups cover `/app/data_persist` (and your PostgreSQL database, if enabled).
- [ ] Private Git repositories use read-only deploy tokens (`token_env`) or read-only SSH deploy keys (`ssh_key_env`).
- [ ] Real secrets are never committed to `polymd.yaml`, `.env.example`, or course repositories.
