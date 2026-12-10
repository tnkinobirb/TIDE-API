# TIDE-API

An HTTP API for TIDE-Tooling that loads TIDE bundles and exposes their recorded execution evidence through FastAPI.

Note:
- TIDE-API is intended for local use. Expose it to external networks at your own risk.

## Getting started

### 0. Installation and configuration

#### Install TIDE-API

```bash
git clone https://github.com/tnkinobirb/TIDE-API.git
cd TIDE-API
python -m venv .venv
```

**Unix (Bash):**

```bash
source .venv/bin/activate
```

**Windows (PowerShell):**

```powershell
. .venv/Scripts/activate
```

```bash
python -m pip install .
```

#### Configuring TIDE-API

TIDE-API uses environment variables for configuration. Set them directly in your terminal, or copy `tideapi.env.template` to `tideapi.env` and edit it.

For example, to disable local bundle discovery:

**Unix (Bash):**

```bash
export TIDEAPI_INCLUDE_BUNDLE_DIR_WHEN_LOADING=false
```

**Windows (PowerShell):**

```powershell
$Env:TIDEAPI_INCLUDE_BUNDLE_DIR_WHEN_LOADING='false'
```

Environment variables take precedence over `tideapi.env` when running locally. Restart the application after changing its configuration.

### 1. Persistence

Where should your TIDE bundles be stored?

| Setting | Default | Purpose |
|---|---|---|
| `TIDEAPI_STORE_BACKEND` | `sqlite3` | Persistence backend (`sqlite3` or `postgresql`) |
| `TIDEAPI_SQLITE_DB_PATH` | `TIDE-API/data/bundles.db` | SQLite database path |
| `TIDEAPI_PSQL_HOST` | `127.0.0.1` | PostgreSQL hostname |
| `TIDEAPI_PSQL_PORT` | `5432` | PostgreSQL port |
| `TIDEAPI_PSQL_DB_NAME` | `bundles` | PostgreSQL database name |
| `TIDEAPI_PSQL_USER` | `tideapi` | PostgreSQL application role |
| `TIDEAPI_PSQL_DB_PASSWORD` | Unset | PostgreSQL application role password |
| `TIDEAPI_PSQL_SSLMODE` | libpq default | PostgreSQL TLS mode |
| `TIDEAPI_PSQL_SSLROOTCERT` | libpq default | Trusted CA file path (inside the API container when using Compose) |

TIDE-API stores bundles as JSON strings in SQLite by default. Set `TIDEAPI_STORE_BACKEND=postgresql` to use `TIDEPSQLStore`.

Use the bundled Docker Compose setup or connect to an existing PostgreSQL database with a provisioned `tide.bundles` table. Configure the application password in `.env` or your environment.

Note:
- Switching backends does not migrate existing bundles.
- Existing databases are validated before use.
- Duplicate bundle registrations are rejected unless replacement is explicitly enabled.

### 2. Bundle loading

Where are your local bundles, and should they be loaded automatically?

| Setting | Default | Purpose |
|---|---|---|
| `TIDEAPI_BUNDLE_DIR` | `TIDE-API/bundles` | Directory containing local bundle files |
| `TIDEAPI_INCLUDE_BUNDLE_DIR_WHEN_LOADING` | `true` | Include and persist local bundles when loading traces |

Loaded traces remain in memory for the lifetime of the process. When local discovery is disabled, only persisted bundles are loaded.

### 3. Run TIDE-API

#### Run locally

```bash
fastapi run app.py
```

#### Run with Docker

Docker Compose v2.24 or newer is required.

Copy `.env.template` to `.env` and `postgres.env.template` to `postgres.env`. Set the application database password and PostgreSQL admin password in the respective files. Keep these files private.

The default backend is SQLite. To use PostgreSQL, set `TIDEAPI_STORE_BACKEND=postgresql` in your shell or Compose's `.env` file.

```bash
docker compose up --build
```

Compose reads `tideapi.env` if present. The PostgreSQL hostname defaults to `postgres`; set `TIDEAPI_PSQL_HOST` in your shell or Compose's `.env` file to override it. Set the backend, local bundle loading and mount overrides there too.

For an existing PostgreSQL server, use `docker compose up --build --no-deps tideapi` to skip the local PostgreSQL service. Pass `--env-file .env --env-file tideapi.env` before `up` if you keep the host and backend settings in `tideapi.env`.

| Setting | Default | Purpose |
|---|---|---|
| `TIDEAPI_HOST_BUNDLE_DIR` | `./bundles` | Host directory mounted at `/app/bundles` (read-only) |
| `TIDEAPI_HOST_DATA_DIR` | `./data` | Host directory mounted at `/app/data` |

To start only PostgreSQL for local development:

```bash
docker compose up -d postgres
```

#### API documentation

Open the interactive API documentation at:

```text
http://127.0.0.1:8000/docs
```

### 4. Load and investigate a trace

Place a TIDE bundle in the configured bundle directory:

```text
TIDE-API/
└── bundles/
    └── example.json
```

On startup, TIDE-API:

1. Creates or validates the SQLite store, or connects to and validates the provisioned PostgreSQL store.
2. Discovers local bundles if local loading is enabled.
3. Persists valid local bundles as JSON strings.
4. Loads persisted bundles as TIDE traces.

Load a specific trace:

```bash
curl -X POST http://127.0.0.1:8000/register/trace/example.json
```

Retrieve its serialisable trace:

```bash
curl http://127.0.0.1:8000/traces/example.json
```

## API

Query parameters without a shown default are required.

| Method | Path                             | Query                  | Behaviour                                                |
| ------ | -------------------------------- | ---------------------- | -------------------------------------------------------- |
| `GET`  | `/local/bundles`                 | —                      | List bundles available in the configured local directory |
| `GET`  | `/bundles`                       | —                      | List persisted bundles                                   |
| `GET`  | `/traces`                        | —                      | List loaded traces                                       |
| `GET`  | `/traces/{bundle_name}`          | —                      | Return a serialisable trace                              |
| `GET`  | `/traces/{bundle_name}/ref`      | `ref`                  | Investigate a reference                                  |
| `GET`  | `/traces/{bundle_name}/exec`     | `exec_seq_id`          | Investigate an execution                                 |
| `GET`  | `/traces/{bundle_name}/actor`    | `actor`                | Investigate an actor                                     |
| `POST` | `/register/bundle/{bundle_name}` | `replace=false`        | Validate and persist a local bundle                      |
| `POST` | `/register/trace/{bundle_name}`  | —                      | Load a bundle as a trace                                 |
| `POST` | `/initialise_traces`             | `ignore_invalid=false` | Load all available bundles                               |
| `GET`  | `/meta/init`                     | —                      | Return startup initialisation results                    |

See `/docs` for full request parameters, query types and response schemas.

### HTTP status codes

| Status code | Meaning | Description |
|---|---|---|
| `200` | OK | Request completed successfully. |
| `400` | Bad Request | Invalid bundle, identifier or supplied data. |
| `404` | Not Found | Requested bundle, trace, reference, execution or actor could not be found. |
| `405` | Method Not Allowed | HTTP method is not supported by the requested endpoint. |
| `409` | Conflict | Bundle already exists and replacement was not enabled. |
| `422` | Unprocessable Entity | Request parameters failed FastAPI validation. |
| `500` | Internal Server Error | An internal application or persistence error occurred. |

Errors handled by TIDE-API's custom exception handlers return the following JSON structure:

```json
{
    "result": {
        "str": "Description of the error",
        "error": "ExceptionType"
    }
}
```

Errors generated directly by FastAPI may use a different response structure.

## Tests

```bash
python -m pip install ".[test]"
python -m pytest -q
```

### PostgreSQL integration tests

Use `docker compose up -d postgres` or an existing PostgreSQL instance provisioned with `tideapi_core/persistence/postgres/init.sql` (database `bundles`, role `tideapi`, port `5432`). Configure the connection using the persistence settings above.

**Unix (Bash):**

```bash
export TIDEAPI_TEST_PSQL='1'
```

**Windows (PowerShell):**

```powershell
$Env:TIDEAPI_TEST_PSQL='1'
```

```bash
python -m pytest testing/test_psql_store.py -v
```

Run against a development database without concurrent external writers.

### Docker integration tests

These tests manage their own Compose deployment and run against SQLite and PostgreSQL. Configure `.env` and `postgres.env` as described above. Stop any existing deployment using ports 8000 or 5432.

**Unix (Bash):**

```bash
export TIDEAPI_TEST_DOCKER='1'
```

**Windows (PowerShell):**

```powershell
$Env:TIDEAPI_TEST_DOCKER='1'
```

```bash
python -m pytest testing/test_docker.py -vv -s
```

Both integration suites are skipped by default. Run them separately to avoid port conflicts.

## Quick configuration reference

Common settings at a glance. These are the defaults unless otherwise noted.

### Unix (Bash)

```bash
# PERSISTENCE
export TIDEAPI_STORE_BACKEND="sqlite3"
export TIDEAPI_PSQL_HOST="127.0.0.1"
# TIDEAPI_PSQL_DB_PASSWORD has no default
# TIDEAPI_SQLITE_DB_PATH defaults to TIDE-API/data/bundles.db

# BUNDLE LOADING
# TIDEAPI_BUNDLE_DIR defaults to TIDE-API/bundles
export TIDEAPI_INCLUDE_BUNDLE_DIR_WHEN_LOADING="true"

# DOCKER COMPOSE
export TIDEAPI_HOST_BUNDLE_DIR="./bundles"
export TIDEAPI_HOST_DATA_DIR="./data"

# INTEGRATION TESTS
export TIDEAPI_TEST_PSQL="0"
export TIDEAPI_TEST_DOCKER="0"
```

### Windows (PowerShell)

```powershell
# PERSISTENCE
$Env:TIDEAPI_STORE_BACKEND = "sqlite3"
$Env:TIDEAPI_PSQL_HOST = "127.0.0.1"
# TIDEAPI_PSQL_DB_PASSWORD has no default
# TIDEAPI_SQLITE_DB_PATH defaults to TIDE-API/data/bundles.db

# BUNDLE LOADING
# TIDEAPI_BUNDLE_DIR defaults to TIDE-API/bundles
$Env:TIDEAPI_INCLUDE_BUNDLE_DIR_WHEN_LOADING = "true"

# DOCKER COMPOSE
$Env:TIDEAPI_HOST_BUNDLE_DIR = "./bundles"
$Env:TIDEAPI_HOST_DATA_DIR = "./data"

# INTEGRATION TESTS
$Env:TIDEAPI_TEST_PSQL = "0"
$Env:TIDEAPI_TEST_DOCKER = "0"
```
