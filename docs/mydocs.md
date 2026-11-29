Project Foundation is complete: the docs are written and the repo is a local git repository with nothing committed.

**Git and your personal account:** git has no name or email configured on this machine. That means nothing can be committed under a work or company identity without you noticing. I've done no commits and added no remote, so the repo is purely local. To make commits come from your personal account, send me the name and email you want and I'll set them for this repo only. Or run it yourself:

```bash
git config user.name  "Your Name"
git config user.email "you@personal-email.com"
```

When you're ready to push, create the repository under your personal GitHub account and add it as the remote. I won't push or add a remote unless you ask. I also checked what the first commit would include: 164 files, with no `.env` files, keys, `node_modules` or virtualenvs. Only the three `.env.example` templates would be tracked.

## Docs added

- `README.md`: what the project is, the repo layout, quick start, and what works vs what doesn't yet.
- `docs/ARCHITECTURE.md`: how the pieces fit, how jobs move through the system, security, 11 risks, and monthly cost estimates.
- `docs/DEVELOPMENT.md`: setup, every environment variable, run commands, checks, and conventions.
- `docs/PRD.md`, `docs/DATABASE.md`, `docs/API.md`.
- `docs/decisions/`: 7 short records explaining the main design choices.

## Folder structure

```
apps/web/            Next.js 16 app: 10 screens, auth, data layer, health route
apps/worker/         Python: worker API, job runner, Redis queue, scoring, retention analysis
packages/shared-types/   shared enums, types, scoring copy, test vectors
packages/api-contracts/  request/response schemas (web ⇄ worker, forms)
supabase/            3 migrations, config.toml, seed.sql, migration checks
docs/                PRD, architecture, database, API, development guide, decisions
docker-compose.yml   Redis + worker API + worker runner
```

## Run it locally

```bash
npm install && npm run dev                 # web app on :3000, sample data
docker compose up -d redis                 # needs Docker Desktop
cd apps/worker && python -m venv .venv && .venv\Scripts\pip install -e ".[dev]"
.venv\Scripts\uvicorn app.api.main:app_factory --factory --port 8000   # worker API
.venv\Scripts\python -m app.runner                                     # job runner
npx supabase start && npx supabase db reset                            # needs Docker
```

The worker needs `WORKER_API_SECRET` set first. Copying the env templates and connecting Supabase are covered in `docs/DEVELOPMENT.md`.

## Still needs configuration on your side

- **Docker Desktop** for Redis and local Supabase. That's why Redis was only tested against a stand-in server.
- **A Supabase project**, local or hosted. Sign-in and saving a project are written but haven't run against a live project.
- **API keys:** a YouTube Data API key and Google OAuth credentials, both needed for the next milestone.

## Next milestone: Replay Intelligence prototype

1. Fetch video metadata from the YouTube Data API.
2. Let you connect your channel with Google OAuth, storing the tokens encrypted.
3. Pull audience-retention data for your own videos and save the curve and detected spikes.
4. Connect the web app to the worker so it can start jobs. That link isn't built yet.
5. Show a retention chart with the spikes marked.

The full milestone plan is in `docs/PRD.md`.