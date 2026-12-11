# Deploying HofPreis

The production setup is one Docker image (`Dockerfile` at the repository root) that serves the API **and** the built frontend from one origin, plus one PostgreSQL 16 database. The database is filled once by `scripts/seed_database.sh`, which downloads the open datasets, imports them, fills sizes and builds the product groups (about 3 minutes with both datasets).

The AI assistant needs an `ANTHROPIC_API_KEY`. Without one the app still works: the assistant answers in a rule-based offline mode, and every other page is unaffected.

## Before a public deployment: the REWE data
The REWE Bavaria file comes from REWE's online shop. Its terms were not checked. Unless the team has checked them, deploy publicly **without** it: set `SEED_INCLUDE_REWE=false` before seeding. The app then holds about 9,500 listings from the ODbL dataset only, and the ODbL share-alike terms apply to the database (keep the attribution on the Data sources page).

## Option A: Render (managed, recommended for the demo)
1. Push the repository to GitHub. On render.com choose **New → Blueprint**, select the repository, and Render reads `render.yaml`. It creates the web service `hofpreis` (Docker) and the database `hofpreis-db`.
2. When asked for `ANTHROPIC_API_KEY`, paste the key, or leave it empty for offline mode. Set a spending limit on the key in the Anthropic Console.
3. After the first deploy, open the web service's **Shell** tab and run:
   ```bash
   SEED_INCLUDE_REWE=false bash /app/scripts/seed_database.sh
   ```
4. Open the service URL. `/api/health` should return `{"status":"ok"}`, and `/api/stats` the product counts.

Render's plans and prices change. The blueprint uses `starter` for the web service and `basic-256mb` for the database; adjust them in `render.yaml` or the dashboard. The free web plan sleeps when idle, so the first request after a pause takes about a minute.

## Option B: any server with Docker (university VM, VPS)
```bash
git clone <repo> && cd HofPreis
echo "ANTHROPIC_API_KEY=..." > .env          # optional
docker compose -f docker-compose.prod.yml up -d --build
docker compose -f docker-compose.prod.yml run --rm -e SEED_INCLUDE_REWE=false app bash /app/scripts/seed_database.sh
```
The app listens on port 8000. Put a reverse proxy (Caddy, nginx) with HTTPS in front of it for a public URL.

## Option C: other platforms (Railway, Fly.io, ...)
Any platform that runs a Dockerfile and offers PostgreSQL works:
- Build from the root `Dockerfile`. The container listens on `$PORT` (default 8000).
- Set `DATABASE_URL` to the platform's PostgreSQL URL. `postgres://` and `postgresql://` URLs are accepted.
- Optionally set `ANTHROPIC_API_KEY`.
- Run `bash /app/scripts/seed_database.sh` once in the container.

The database must allow `CREATE EXTENSION pg_trgm`; managed PostgreSQL offerings do.

## Settings (environment variables)
| Variable | Default | Meaning |
|---|---|---|
| `DATABASE_URL` | local compose database | PostgreSQL connection |
| `ANTHROPIC_API_KEY` | empty | enables the AI assistant; empty = rule-based offline answers |
| `ASSISTANT_MODEL` | `claude-opus-5-5` | Claude model used by the assistant |
| `ASSISTANT_EFFORT` | `medium` | `low` / `medium` / `high`: reasoning depth and token cost per answer |
| `CORS_ORIGINS` | `http://localhost:5173` | only needed when the frontend is served from another origin |
| `REFERENCE_DATE` | newest price in the data | reference date for the deal-flag windows |
| `SEED_INCLUDE_REWE` | `true` | seed script: also import the REWE Bavaria file |

## Checked
- The image was built and run locally. A fresh PostgreSQL 16 container was seeded from inside the image: 29,484 products, 29,844 prices and 1,888 groups. `/api/health`, `/api/stats`, the compare endpoint and the frontend routes (`/`, `/basket`, `/assistant`) all returned 200.
- Not checked: an actual Render deployment, which needs the team's account, and the dataset download inside the seed script on a host with open internet. The test machine's network blocked GitHub archive downloads, so the datasets were mounted instead.
