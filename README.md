# MediaFlow

A file conversion platform built around a durable job queue, a pluggable storage layer, and a
worker process that never loads a file into memory.

Converting a video is slow, memory-hungry, and fails in interesting ways. Most toy versions of this
problem run FFmpeg inside the web request and fall over on a 2 GB upload. MediaFlow treats
conversion as durable work: the API validates and enqueues, a separate worker executes, and jobs
survive restarts, retries, cancellation, and crashes.

## Product flows

| Flow | Owner | Contents | Lifetime |
| --- | --- | --- | --- |
| **Quick Convert** | nobody | one file, one conversion, one download | expires automatically |
| **Temporary Workspace** | anonymous browser session | many files, folders, batch conversions | expires automatically |
| **Persistent Workspace** | authenticated user | saved files, outputs and history | kept until deleted |

All three share one set of models, one storage abstraction, one format registry and one converter
dispatch — there is a single conversion system, not three. A temporary workspace can be claimed into
an account in place: its type and owner change while files, jobs and stored objects keep their
identities.

## Features

- Drag-and-drop conversion across video, audio, image, document, spreadsheet, presentation and
  archive formats — 48 source formats and 437 verified conversions, including audio extraction
  from video
- One backend registry drives everything: the homepage catalog, the target picker and the worker
  all read the same source→target pairs, and nothing is offered that the installed engines cannot do
- Content-based format detection rather than file extensions — a `.mp4` containing WAV audio is
  treated as WAV, and a `.xlsx` that is really a Word file is treated as DOCX
- Folders, batch conversion, per-file progress, ZIP export of a whole workspace
- Email/password accounts (Argon2id), opaque session cookies, CSRF protection on unsafe requests
- Durable conversion jobs with retries, cancellation, heartbeats and stale-job recovery
- Local filesystem storage or S3-compatible object storage, selected by configuration
- Direct browser-to-object-storage uploads for large files, verified server-side

## Architecture

```
 Browser ──────────────► API (FastAPI)
    │                     │  validates, enforces quotas, enqueues
    │                     ▼
    │                  PostgreSQL  ◄──── durable job queue (FOR UPDATE SKIP LOCKED)
    │                     ▲
    │                     │  claims one job, heartbeats, reports progress
    │                  Worker (separate process)
    │                     │  FFprobe / FFmpeg on a local scratch file
    │                     ▼
    └──── direct upload ─► Storage (LocalStorage | S3-compatible)
```

Each worker also reclaims on a timer (`CLEANUP_INTERVAL_SECONDS`, advisory-locked so only one
worker runs it): expired quick and temporary workspaces and their stored objects, abandoned upload
reservations, and jobs whose worker died. `mediaflow cleanup` runs the same pass on demand.

The API never runs FFmpeg. It writes a `pending` job and returns `202`; the worker claims and
executes it. Restarting the API does not interrupt or lose queued work.

### Durable jobs

PostgreSQL is the queue, which avoids running a second piece of infrastructure. Workers select
eligible pending jobs in queue order with `FOR UPDATE SKIP LOCKED`, and a short advisory lock
coordinates the global concurrency limit across processes. The claim commits *before* FFmpeg starts,
so no transaction is held open during conversion and two workers cannot execute one job.

The lifecycle is `pending → processing → completed | failed | cancelled`, with `processing →
pending` allowed only for a transient retry. Only transient failures (storage, startup, interruption)
retry, with persisted attempt counts and exponential backoff; invalid media and deterministic FFmpeg
failures do not. Workers heartbeat while processing, and reclamation recovers jobs whose
heartbeat went stale — requeueing what has attempts left and failing what does not.

Progress comes from FFmpeg's `-progress` output and is throttled by time and meaningful change. When
duration is unreliable the percentage stays `null` and the UI shows an indeterminate state rather
than inventing a number.

### Storage

`app/storage` defines a small async `Storage` interface — `save`, `download_to`, `stream`, `head`,
`exists`, `delete`, `local_path`, `presign_upload`, `presign_download`. Two implementations exist:

- **LocalStorage** — filesystem under `STORAGE_ROOT`. The default, and all you need to run the project.
- **S3Storage** — any S3-compatible service via boto3, with blocking calls dispatched to worker
  threads so nothing blocks the event loop.

Storage keys are generated server-side (`sources/`, `outputs/`, `uploads/`) and never derived from
user filenames. Keys are validated as relative POSIX paths; absolute paths, `..`, backslashes, null
bytes and symlinks escaping the root are rejected.

The worker uses `local_path` when the backend has one and otherwise streams the object into a local
scratch file, runs FFmpeg against it, and streams the output back. Nothing is read fully into memory,
and scratch directories are removed on success, failure, cancellation and retry.

> The S3-compatible path is implemented and exercised against MinIO locally. This project has not
> been deployed to or operated on real cloud infrastructure.

### Direct upload

With S3 storage, files at or above `UPLOAD_DIRECT_THRESHOLD_BYTES` bypass the API body entirely:

```
POST /workspaces/{id}/uploads             → quota checked, key generated, signed PUT returned
PUT  <signed url>                         → browser streams bytes to object storage
POST /workspaces/{id}/uploads/{uid}/complete → server verifies, then creates the MediaFile
```

The client is never trusted. Begin records an `UploadReservation` and returns a short-lived signed
URL — no `MediaFile` exists yet, and pending reservations count against the workspace quota so
concurrent uploads cannot overshoot it. Complete is authoritative: it resolves the reservation
through the workspace (another session gets a `404`), HEADs the object, requires the actual size to
match the declared one, re-checks the quota, and detects the format with FFprobe. Anything invalid
deletes the uploaded object and the reservation, so no `MediaFile` survives a bad upload. Abandoned
reservations expire and are reclaimed by cleanup.

Smaller files use ordinary multipart upload, which streams to scratch and enforces the size limit
while reading rather than trusting `Content-Length`.

## Stack

**Backend** — Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2 (async), Alembic, PostgreSQL 17,
psycopg 3, boto3, Argon2id, pytest, ruff
**Frontend** — React 19, TypeScript, Vite, Tailwind CSS v4, React Router, TanStack Query, Vitest,
Testing Library, oxlint
**Conversion engines** — FFmpeg/FFprobe (video, audio), ImageMagick with libheif (images),
LibreOffice headless (documents, spreadsheets, presentations), Pandoc (Markdown), Python stdlib and
7-Zip (archives)
**Infrastructure** — Docker Compose, all engines in one backend image, MinIO for local object
storage

## Running it

```bash
cp .env.example .env
docker compose up --build
```

| Service | URL |
| --- | --- |
| Frontend | http://localhost:5173 |
| API | http://localhost:8000/api/v1/health |
| API docs | http://localhost:8000/docs |

The backend waits for PostgreSQL and runs `alembic upgrade head` before serving. The worker starts
as its own service (`mediaflow worker`) and shares no code path with the request cycle.

### Object storage mode

Local storage is the default. To run against MinIO instead:

```bash
docker compose -f docker-compose.yml -f docker-compose.s3.yml up --build
```

This starts MinIO (console at http://localhost:9001), creates the bucket on startup, and removes the
shared media volume so the API and worker exchange media only through object storage. For real AWS
S3, leave the endpoint settings empty, set `S3_USE_PATH_STYLE=false`, and allow `PUT`/`GET` from your
frontend origin in the bucket's CORS rules.

### Without Docker

The root `.env` drives Docker Compose; `backend/.env` and `frontend/.env` drive local runs.
PostgreSQL must be reachable at `DATABASE_URL`, and the conversion engines must be on `PATH`
(`brew install ffmpeg imagemagick pandoc sevenzip` plus LibreOffice). Tests for an engine that is
missing skip themselves. Run the database with `docker compose up -d db`, then:

```bash
cp backend/.env.example backend/.env && cp frontend/.env.example frontend/.env
```

```bash
cd backend
python3.12 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
alembic upgrade head
uvicorn app.main:app --reload
```

```bash
cd backend && source .venv/bin/activate && mediaflow worker
```

```bash
cd frontend && npm install && npm run dev
```

## Migrations

Five append-only migrations, run from `backend/`:

```bash
alembic upgrade head
```

`alembic check` reports drift between the models and the migrations. `0001` is the initial schema;
`0002` adds file metadata; `0003` adds accounts; `0004` adds the durable job columns, queue indexes
and constraints; `0005` adds upload reservations.

## Cleanup

One command removes expired quick and temporary workspaces, orphaned sessions, abandoned direct
uploads, and recovers jobs with stale heartbeats. Persistent workspaces are never expired.

```bash
docker compose exec backend mediaflow cleanup
```

Storage objects are deleted before their rows, so a failed deletion leaves the metadata in place and
the next run retries instead of stranding the file. There is no scheduler in the project — run it
from cron or your platform's equivalent.

## Tests

```bash
cd backend && pytest && ruff check . && ruff format --check .
```

```bash
cd frontend && npm run test && npm run lint && npm run typecheck && npm run build
```

Backend tests that need a conversion engine skip automatically when it is missing, so the full suite
is best run in the container, which has all of them:

```bash
docker compose exec backend python -m pytest -q
```

S3 behaviour is covered by an in-memory client double; setting `S3_TEST_ENDPOINT_URL` additionally
runs an integration test against a real MinIO instance.

## Layout

```
backend/
  app/
    api/         routes, dependencies, download responses
    core/        settings, errors
    db/          engine and session
    converters/  engine dispatch: ffmpeg, ImageMagick, LibreOffice, Pandoc, archives
    media/       format catalog and registry, identification, FFmpeg/FFprobe, filename sanitizing
    models/      workspaces, folders, files, jobs, users, upload reservations
    services/    sessions, workspaces, uploads, queue, quotas, archive, cleanup
    storage/     async storage interface, local and S3 backends, keys, scratch
    worker.py    conversion worker and converter lifecycle
  alembic/       migrations
  tests/
frontend/
  src/
    components/  layout, header, shared UI primitives
    features/    quick-convert, workspace, auth, dashboard
    lib/         API client, types, query client
    routes/
```

## Limits

Every limit is enforced by the backend; the frontend only mirrors them for early feedback.

| Setting | Env var | Default |
| --- | --- | --- |
| Maximum upload size | `MAX_UPLOAD_BYTES` | 512 MiB |
| Direct upload threshold | `UPLOAD_DIRECT_THRESHOLD_BYTES` | 64 MiB |
| Direct download threshold | `DOWNLOAD_DIRECT_THRESHOLD_BYTES` | 16 MiB |
| Conversion timeout | `CONVERSION_TIMEOUT_SECONDS` | 600 s |
| Worker concurrency | `WORKER_CONCURRENCY` | 2 |
| Job attempts | `JOB_MAX_ATTEMPTS` | 3 |
| Quick workspace lifetime | `QUICK_WORKSPACE_TTL_MINUTES` | 60 min |
| Temporary workspace lifetime | `TEMPORARY_WORKSPACE_TTL_HOURS` | 24 h |
| Files per workspace | `MAX_FILES_PER_WORKSPACE` | 100 |
| Bytes per workspace | `MAX_WORKSPACE_BYTES` | 2 GiB |

See `.env.example` for the full set.

## API

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/api/v1/formats` | formats, limits and upload capabilities |
| `POST` | `/api/v1/conversions` | multipart upload, returns `202` with the job |
| `GET` | `/api/v1/conversions/{id}` | job status, output metadata, download URL |
| `POST` | `/api/v1/conversions/{id}/cancel` | idempotent cancellation |
| `GET` | `/api/v1/conversions/{id}/download` | stream or redirect to a signed URL |
| `POST` | `/api/v1/sessions/anonymous` | create or reuse the anonymous session |
| `POST` | `/api/v1/auth/sign-up` · `sign-in` · `sign-out` | account sessions |
| `GET`, `POST` | `/api/v1/workspaces` | list or create persistent workspaces |
| `GET`, `POST` | `/api/v1/workspaces/temporary` | list or create temporary workspaces |
| — | `/api/v1/workspaces/{id}/...` | folders, files, uploads, conversions, ZIP download |
| `POST` | `/api/v1/workspaces/temporary/{id}/claim` | save a temporary workspace to an account |

Errors use `{"error": {"code": "...", "message": "..."}}`. FFmpeg output, storage keys, token hashes
and stack traces stay in the logs and never reach the client.
