# Specification: `polymd.yaml` (Platform Configuration)

> New to authoring courses? See the end-to-end tutorial in [`../guides/creating-a-course.md`](../guides/creating-a-course.md); this file is the normative field reference.

`polymd.yaml` configures a running PolyMD Platform instance and declares all hosted Course Sources. Pass its path via `POLYMD_CONFIG` or `polymd serve --config polymd.yaml` (default: `./polymd.yaml`).

> [!IMPORTANT]
> Never place raw passwords, Git tokens, SSH keys, or webhook secrets inside `polymd.yaml`. Always reference environment variable names (`*_env`).

---

## Full Annotated Example

```yaml
platform:
  title: "PolyMD Course Portal"
  subtitle: "Open & University Engineering Courses"
  default_language: "en" # "en" | "fr"
  data_dir: "./data_persist" # Used for cloned Git checkouts & default SQLite DB
  sync_on_startup: true
  sync_timeout_seconds: 120
  theme: # (v0.2.0) Optional platform-level visual harmony for "/", "/login", and "/admin"
    accent: "#1e3a8a"
    accent_dark: "#60a5fa"
    mode: "auto" # "light" | "dark" | "auto"
    logo: null # Optional relative path (relative to polymd.yaml)
    favicon: null # Optional relative path (relative to polymd.yaml)
  python_runtime: # Optional opt-in browser Python Notebook runtime (default: disabled)
    mode: "disabled" # "disabled" | "local" | "cdn"
    local_dir: null # Required when mode is "local" (relative to polymd.yaml or absolute)
    cdn_url: null # Optional http(s) Pyodide base URL in "cdn" mode (defaults to pinned release)
    allow_pypi: false # Pure-Python wheels via micropip; only allowed when mode is "cdn"

courses:
  # Example 1: Public remote Git repository, open-access listed course
  - slug: "intro-python"
    source:
      type: "git"
      url: "https://git.example.org/org/intro-python.git"
      branch: "main"
      subdir: "." # Optional subdirectory containing course.yaml
    listed: true # Shown on root catalog "/"
    access:
      mode: "public" # Open read access; name asked only on quiz submit
      teacher_password_env: "INTRO_PY_TEACHER_KEY" # Optional course admin key
    webhook_secret_env: "INTRO_PY_WEBHOOK_SECRET" # Optional push webhook secret

  # Example 2: Private remote Git repository, password-gated unlisted course
  - slug: "agentic-ai-2026"
    source:
      type: "git"
      url: "https://git.renard.xyz/dranerv/cours-agentique.git"
      branch: "main"
      subdir: "."
      token_env: "AGENTIC_GIT_TOKEN" # HTTPS Personal Access Token (optional)
      # ssh_key_env: "AGENTIC_SSH_KEY_PATH" # Path to SSH private key (alternative to token_env)
    listed: false # Reachable only via direct link "/c/agentic-ai-2026"
    access:
      mode: "password"
      student_password_env: "AGENTIC_STUDENT_PASSWORD"
      demo_password_env: "AGENTIC_DEMO_PASSWORD" # Optional
      teacher_password_env: "AGENTIC_TEACHER_KEY" # Optional
    webhook_secret_env: "AGENTIC_WEBHOOK_SECRET"

  # Example 3: Local directory for authoring without pushing commits
  - slug: "draft-course"
    source:
      type: "local"
      path: "../my-local-course"
    listed: true
    access:
      mode: "public"
```

---

## Field Reference

### `platform`

| Field | Type | Default | Description |
|---|---|---|---|
| `title` | `string` | `"PolyMD"` | Display name shown on the root catalog and header. |
| `subtitle` | `string` | `""` | Short subtitle displayed on the root catalog page. |
| `default_language` | `"en" \| "fr"` | `"en"` | UI language for platform-level pages (`/`, `/admin`, `/login`). |
| `data_dir` | `string` | `"./data_persist"` | Base directory for Git checkouts (`<data_dir>/courses/<slug>`) and default SQLite file. |
| `sync_on_startup` | `bool` | `true` | Automatically clone/pull Git sources on server startup. |
| `sync_timeout_seconds` | `int` | `120` | Timeout per Git clone/pull command (`>= 5`). |
| `theme.accent` | `string` | `"#1e3a8a"` | `(v0.2.0)` Valid 6-digit hex accent color for platform pages (`/`, `/login`, `/admin`). |
| `theme.accent_dark` | `string \| null` | `null` | `(v0.2.0)` Optional 6-digit hex dark-mode accent; auto-lightened WCAG AA fallback when omitted. |
| `theme.mode` | `"light" \| "dark" \| "auto"` | `"auto"` | `(v0.2.0)` Default platform color scheme mode (user override persisted in `localStorage`). |
| `theme.logo` | `string \| null` | `null` | `(v0.2.0)` Optional relative path to a local platform logo asset (confined relative to `polymd.yaml`). |
| `theme.favicon` | `string \| null` | `null` | `(v0.2.0)` Optional relative path to a local platform favicon asset (confined relative to `polymd.yaml`). |
| `python_runtime.mode` | `"disabled" \| "local" \| "cdn"` | `"disabled"` | Opt-in browser execution mode for **Python Notebooks** (see [ADR-0012](../adr/0012-browser-python-notebooks.md)). Default `"disabled"` serves read-only notebooks with zero external CDN requests and zero bundled WASM binaries. |
| `python_runtime.local_dir` | `string \| null` | `null` | Required when `python_runtime.mode` is `"local"`. Filesystem directory containing a self-hosted Pyodide release (resolved relative to `polymd.yaml` when relative). |
| `python_runtime.cdn_url` | `string \| null` | `null` | Optional `http://` or `https://` base URL for Pyodide in `"cdn"` mode (normalized with a trailing `/`). Defaults to a version-pinned official Pyodide CDN URL (`v0.27.5`) when omitted in `"cdn"` mode. |
| `python_runtime.allow_pypi` | `bool` | `false` | Permit installing pure-Python wheels from PyPI via `micropip`. Rejected when `true` unless `python_runtime.mode` is `"cdn"`. |

### `courses[]`

| Field | Type | Required | Description |
|---|---|---|---|
| `slug` | `string` | Yes | Unique URL-safe identifier matching `^[a-z0-9]+(?:-[a-z0-9]+)*$`. |
| `source` | `object` | Yes | Discriminated union on `type` (`"git"` or `"local"`). |
| `listed` | `bool` | No (`true`) | Whether the course appears on `/`. |
| `access` | `object` | No (`{mode: "public"}`) | Per-course Access Mode and password env var references. |
| `webhook_secret_env` | `string \| null` | No (`null`) | Env var name holding the secret for `POST /api/webhooks/sync/{slug}`. |

#### `source` (`type: "git"`)

| Field | Type | Required | Description |
|---|---|---|---|
| `url` | `string` | Yes | HTTPS or SSH Git clone URL. |
| `branch` | `string` | No (`"main"`) | Branch or ref to track. |
| `subdir` | `string` | No (`"."`) | Relative subdirectory inside the repo containing `course.yaml`. Must not escape repo root. |
| `token_env` | `string \| null` | No (`null`) | Env var name containing an HTTPS Git access token (for private repos). |
| `ssh_key_env` | `string \| null` | No (`null`) | Env var name containing a filesystem path to an SSH private key. |

#### `source` (`type: "local"`)

| Field | Type | Required | Description |
|---|---|---|---|
| `path` | `string` | Yes | Filesystem path (relative to `polymd.yaml` or absolute) containing `course.yaml`. |

#### `access`

| Field | Type | Required | Description |
|---|---|---|---|
| `mode` | `"public" \| "password"` | Yes | `"public"` allows open reading; `"password"` requires authentication. |
| `student_password_env` | `string \| null` | When `mode: "password"` | Env var holding the student access password. |
| `demo_password_env` | `string \| null` | No (`null`) | Env var holding an optional read-only demo password bypassing Drip Content locks. |
| `teacher_password_env` | `string \| null` | No (`null`) | Env var holding an optional course-scoped teacher/admin password. |

---

## Platform Environment Variables

| Variable | Default | Purpose |
|---|---|---|
| `POLYMD_CONFIG` | `./polymd.yaml` | Path to `polymd.yaml`. |
| `POLYMD_ADMIN_KEY` | _(required in prod)_ | Super-Admin password for `/admin` and all courses. |
| `AUTH_SECRET_KEY` | _(required in prod)_ | Cryptographic secret for HMAC-SHA256 session cookie signing (32+ random chars). |
| `DATABASE_URL` | `sqlite:///<data_dir>/polymd.db` | SQLAlchemy database URL (`sqlite:///...` or `postgresql+psycopg://...`). |
| `COOKIE_SECURE` | `false` (`true` behind HTTPS) | Forces `Secure` flag on session cookies. |
| `ENV` | `development` | `development` or `production`. |
| `HOST` | `0.0.0.0` | Bind host for `polymd serve`. |
| `PORT` | `8000` | Bind port for `polymd serve` (`1`–`65535`). |

When launched via `polymd serve`, PolyMD automatically loads `.env` files (UTF-8) into the process environment if present: first `<config_dir>/.env` when `--config` is passed, then `<cwd>/.env` (deduplicated, without walking up parent directories and never reading from `--course` directories). Existing process environment variables always take precedence (`override=False`), and both platform settings and course `*_env` secrets are populated. Programmatic calls to `RuntimeSettings` / `load_settings()` remain process-environment-only.

---

## Validation Rules

- The YAML root must be a mapping; malformed YAML or empty files fail with a parse error.
- `courses[].slug` must match `^[a-z0-9]+(?:-[a-z0-9]+)*$` (exact full match) and be unique across `courses`.
- All `*_env` fields (`token_env`, `ssh_key_env`, `student_password_env`, `demo_password_env`, `teacher_password_env`, `webhook_secret_env`) reject empty or whitespace-only strings when specified.
- `git` sources cannot set both `token_env` and `ssh_key_env` simultaneously, and `subdir` must be a relative path containing no `..` traversal segments, null bytes, or absolute/drive/UNC prefixes (`.` is allowed).
- `local` sources allow relative paths (including `../...`), resolved against the parent directory of `polymd.yaml`; absolute paths are preserved as resolved absolute paths.
- `access.mode: "password"` requires a non-empty `student_password_env`. Optional `demo_password_env` and `teacher_password_env` are accepted in both `"public"` and `"password"` modes.
- Secret values referenced by `*_env` variables are resolved on demand from process environment variables without ever being logged; `build_default_database_url(data_dir)` produces a portable `sqlite:///<abs_posix_path>/polymd.db` URL.
- `(v0.2.0)` When set, `platform.theme.logo` and `platform.theme.favicon` must be safe relative file paths (`.` is rejected) confined relative to `polymd.yaml` (no `..` traversal, null bytes, absolute prefixes, or escaping symlinks). Declaring `custom_css` or any unsupported key inside `platform.theme` fails validation immediately with a reference to [ADR-0008](../adr/0008-declarative-course-theming-and-layout.md).
- `(v0.2.0)` **CLI validation (`polymd validate <polymd.yaml>`)**: Auto-detects `.yaml`/`.yml` files as Platform Configs (or accepts `--platform` to force), supporting `--strict` and `--format text|json` (structured stdout JSON with `valid`, `mode`, `target`, `errors`, `warnings`, and `diagnostics`). Verifies `platform.theme` WCAG AA contrast (`>= 4.5:1` warnings against `#ffffff` / `#1c1b18`) and local `logo`/`favicon` existence/confinement (`missing_theme_asset` / `path_traversal`), verifies `platform.python_runtime.local_dir` exists and is a directory when `platform.python_runtime.mode` is `"local"` (`missing_python_runtime_dir` error), warns (`unset_env_var`) on unset or empty referenced `*_env` variables (`token_env`, `ssh_key_env`, `student_password_env`, `demo_password_env`, `teacher_password_env`, `webhook_secret_env`) without ever printing secret values, and recursively validates every `source.type: local` course (prefixing diagnostic paths with `<slug>/`).
- Runtime filesystem access checks resolve candidate paths with `resolve_safe_path()` using canonical `Path.resolve()` and `is_relative_to()` containment, rejecting absolute paths, `..` traversal, null bytes, and symlinks pointing outside the trusted root.

---

## Self-Hosted Python Runtime Provisioning (`mode: "local"`)

PolyMD never bundles Pyodide WASM binaries in its repository, Python wheel, or base Docker image. To run interactive **Python Notebooks** offline or in air-gapped classrooms without any external CDN requests:

1. Download an official version-pinned Pyodide release archive matching your chosen version (e.g., `pyodide-0.27.5.tar.bz2` from the official Pyodide GitHub Releases page) on a connected workstation.
2. Extract the archive contents into your configured `platform.python_runtime.local_dir` so `pyodide.js`, `pyodide.asm.wasm`, and `pyodide-lock.json` sit directly at the root of `local_dir`:

   ```bash
   mkdir -p ./runtime/pyodide
   tar -xjf pyodide-0.27.5.tar.bz2 --strip-components=1 -C ./runtime/pyodide
   ```

3. *(Optional)* To supply extra pure-Python wheels that are not part of the Pyodide lockfile, create a `wheels/` subdirectory inside `local_dir`, place the `.whl` files there, and list them in `wheels/index.json` (either a JSON array of wheel filenames or a `{ "<package>": "<filename>.whl" }` map):

   ```text
   runtime/pyodide/
   ├── pyodide.js
   ├── pyodide.asm.wasm
   ├── pyodide-lock.json
   └── wheels/
       ├── index.json                 # e.g. ["my_pkg-1.0.0-py3-none-any.whl"]
       └── my_pkg-1.0.0-py3-none-any.whl
   ```

4. Configure `polymd.yaml`:

   ```yaml
   platform:
     python_runtime:
       mode: "local"
       local_dir: "./runtime/pyodide"
       allow_pypi: false
   ```

In `local` mode, PolyMD serves `local_dir` at `/runtime/pyodide/{asset_path}` without `COOP`/`COEP` headers, never falls back to PyPI, and rejects dotfiles, `.git`, and traversal paths. Run `polymd validate polymd.yaml` to verify that `local_dir` exists and is a directory.

---

## Synchronization & Webhook Conventions

- **Initial clone & updates (`type: "git"`)**: First sync performs a shallow single-branch clone (`--depth 1 --single-branch --branch <branch>`) into `<data_dir>/courses/<slug>`. Subsequent syncs run `git fetch --depth 1 origin <branch>`, `git reset --hard FETCH_HEAD`, and `git clean -fd`, handling force-pushes and stray untracked files cleanly.
- **Process safety & concurrency**: Every Git subprocess runs with `shell=False`, `GIT_TERMINAL_PROMPT=0`, and timeout `platform.sync_timeout_seconds`. Concurrent syncs for the same `slug` serialize under a per-course lock while distinct courses sync independently.
- **Credential hygiene**:
  - `token_env` values are supplied exclusively via ephemeral process environment variables (`GIT_CONFIG_COUNT=1`, `GIT_CONFIG_KEY_0=http.<scheme>://<host>/.extraheader`, `GIT_CONFIG_VALUE_0=AUTHORIZATION: basic <base64("x-access-token:" + token)>`). Tokens are never embedded in URLs, command arguments, `.git/config`, logs, exceptions, or persisted `last_error` messages; both raw tokens and their base64-encoded forms are replaced with `[REDACTED]`.
  - `ssh_key_env` must reference an existing key file and configures `GIT_SSH_COMMAND` with `-i <quoted_path> -o IdentitiesOnly=yes -o BatchMode=yes -o StrictHostKeyChecking=accept-new`.
- **Resilience**: A failed initial clone removes any partial broken checkout directory and records `status: "error"`. A failed subsequent pull keeps the last good checkout on disk and preserves the prior `commit_sha` while recording `status: "error"` and redacted `last_error`. Multi-course startup syncs isolate failures per course.
- **Local sources (`type: "local"`)**: Validate that the resolved directory and its `course.yaml` exist, recording `status: "local"` (or `status: "error"` if missing).
- **Subdirectory confinement**: `git` `subdir` paths are confined inside the cloned checkout via `resolve_safe_path()`.
- **Push webhook authentication (`webhook_secret_env`)**: Verification rejects unconfigured, unset, or empty secrets and compares credentials in constant time (`hmac.compare_digest`). Header lookup is case-insensitive and accepts any valid match:
  - `X-Hub-Signature-256`: `sha256=<hex_digest>` (prefix required; HMAC-SHA256 of raw request body).
  - `X-Forgejo-Signature`: `<hex_digest>` or `sha256=<hex_digest>` (HMAC-SHA256 of raw request body).
  - `Authorization`: `Bearer <secret>` (case-insensitive scheme).
