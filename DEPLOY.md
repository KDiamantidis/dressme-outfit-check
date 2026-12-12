# Deploying dressme — Outfit Check to BoxLite Cloud

## Open questions to check in BoxLite first

Nothing was created or changed on BoxLite. These are the things I could not confirm from the docs:

1. **Proxy hops.** How many proxies add an `X-Forwarded-For` entry in front of the box? The app trusts
   `TRUSTED_PROXY_HOPS` (the Docker image sets 1, which is right for one reverse proxy). If it is wrong, all visitors may
   share one daily limit. Ask BoxLite support or check their serve-http docs.
2. **Long SSE streams and idle-stop.** Does an open Server-Sent Events stream count as traffic for
   "Stop when idle"? A live check takes 10–30 s, so with the default 15 minutes this should be safe.
3. **Image CMD.** Does a box created without a command run the Dockerfile `CMD` (uvicorn)? Test once.
4. **Volume owner.** The app runs as uid 10001. If a mounted `/data` volume is root-owned, writing the
   SQLite file fails ("unable to open database file" in the logs).
5. **Preview warning page.** Does the public tunnel URL show a BoxLite "preview" notice to judges? If so,
   check whether it can be turned off for a public box.
6. **Where to enter env vars** in the web console.

## Measured locally (Sat 12 Dec)

| | |
|---|---|
| Image size | 306 MB (python:3.12-slim + pure wheels; no compiler) |
| Build time | 18 s (cached base) |
| Cold start (docker run → `/api/health` OK) | **5.5 s** |
| Memory at idle | 62 MB, so the Small size (1 GiB) is plenty |
| Health check | `GET /api/health` (Dockerfile `HEALTHCHECK` every 30 s) |
| Start command | `uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1` (the app reads `X-Forwarded-For` itself; uvicorn proxy headers are off on purpose, they would trust a faked left-most entry) |

## Environment variables for the box

Required: `GEMINI_API_KEY`, `GEMINI_MODEL`, `GOOGLE_PLACES_API_KEY`.
Recommended: `GEMINI_MODEL_FAST`, `GEMINI_MODEL_FALLBACKS`, `GEMINI_MODEL_FAST_FALLBACKS`,
`GEMINI_THINKING_LEVEL=low`, `MAX_REQUESTS_PER_IP_PER_DAY=10`, `MAX_CHECKS_PER_DAY=300`,
`MAX_AUTOCOMPLETE_PER_IP_PER_DAY=150`, `MAX_AUTOCOMPLETE_PER_DAY=3000`, `TRUSTED_PROXY_HOPS=1`, `PORT=8000`. Never `PIXABAY_API_KEY` (only for a local script).

The recorded demo (`/?demo=1`) works even without any key, so judges can always see a full run.


Simple guide for a beginner on Windows. Steps I could not confirm in the official docs are marked **(check in the BoxLite dashboard)**.

## What BoxLite Cloud is (short)

BoxLite runs "boxes". A box is a small microVM that starts from a container image (like a Docker image). BoxLite Cloud is the hosted version at https://app.boxlite.ai (API: https://api.boxlite.ai). A box can get a public HTTPS URL (a "tunnel", ending in `proxy.boxlite.ai`). Boxes can stop when idle and wake up when someone opens the URL. Billing is per hour for CPU, memory and disk.

Important: BoxLite does not build your Dockerfile. You build the image yourself, push it to a registry (Docker Hub or GitHub Container Registry), and tell BoxLite to start a box from that image.

## 0. What you need

- Docker Desktop on Windows (check with `docker --version`).
- A free Docker Hub account (or GitHub account for ghcr.io).
- A BoxLite Cloud account with credits.
- Your `.env` file with `GEMINI_API_KEY`, `GEMINI_MODEL`, `GOOGLE_PLACES_API_KEY`, `MAX_REQUESTS_PER_IP_PER_DAY`. Never put it in the image (`.dockerignore` already excludes it).

## 1. Build and test the image on your PC

Open PowerShell in the project folder:

```powershell
docker build -t dressme-outfit-check .
docker run --rm -p 8000:8000 --env-file .env dressme-outfit-check
```

Open http://localhost:8000 in the browser, and http://localhost:8000/api/health (it should show `"status":"ok"`). Press Ctrl+C to stop.

The image is about 300 MB on disk (it will be smaller when compressed in the registry). It runs as a non-root user, uses 1 worker (sessions live in memory), and stores the SQLite file at `/data/dressme.sqlite3`.

## 2. Push the image to a registry

BoxLite starts boxes from a registry image reference. A short name means Docker Hub. Public images need no login in BoxLite.

Docker Hub example (replace `YOURNAME`):

```powershell
docker login
docker tag dressme-outfit-check YOURNAME/dressme-outfit-check:1
docker push YOURNAME/dressme-outfit-check:1
```

Use a version tag (`:1`, `:2`...) instead of `latest`. BoxLite records the digest of an image the first time it boots, so a re-pushed `latest` may not be picked up.

**Public or private?** The image contains your wardrobe data and style guide but no API keys. Public is the simplest. If you want it private, BoxLite supports private images from `docker.io`, `ghcr.io`, `quay.io` and Google registries: in the console open **Images > Private registries > Connect a registry** and enter host, username and a read-only access token (not your password).

## 3. Create the box

Easiest path for a beginner: the web console.

1. Sign in at https://app.boxlite.ai.
2. Open **Boxes** and click **New box** (the docs say: choose **New box** and type the image reference).
3. Image: the full reference, for example `docker.io/YOURNAME/dressme-outfit-check:1`.
4. Size: pick the smallest (Small = 1 vCPU, 1 GiB RAM, 10 GiB disk, about $0.067/hour while running).
5. Environment variables: add `GEMINI_API_KEY`, `GEMINI_MODEL`, `GEMINI_MODEL_FAST`, `GEMINI_MODEL_FALLBACKS`, `GEMINI_MODEL_FAST_FALLBACKS` (optional), `GOOGLE_PLACES_API_KEY`, `MAX_REQUESTS_PER_IP_PER_DAY`, `GEMINI_THINKING_LEVEL=low` and `PORT=8000`. (check in the BoxLite dashboard: where env vars are entered in the console). The API exposes a plain `env` option and a separate `secrets` option, but `secrets` is built for LLM calls without putting the key in the box, so for this app use normal env vars (the app needs to read the key itself).
6. Inbound / public access: turn it **enabled**. Since BoxLite 0.10.5 inbound is off by default and tunnels to private boxes are refused.
7. Make sure the box runs the image's default command (the Dockerfile `CMD` starts uvicorn). The service must listen on `0.0.0.0` (it does). (check in the BoxLite dashboard: that a startup command is saved from the image CMD; see wake-on-access below.)
8. Start the box, then register port 8000 for public access and copy the URL (looks like `https://8000-<id>.proxy.boxlite.ai`). (check in the BoxLite dashboard: whether the console has a button for this; the CLI command is `boxlite network tunnel <box> 8000`.)

### Optional: CLI (commands taken from the BoxLite docs)

Install the CLI (needs a Unix shell such as WSL or Git Bash; native Windows support: check in the BoxLite dashboard):

```bash
curl -fsSL https://sh.boxlite.ai | sh
export PATH="$HOME/.local/bin:$PATH"
export BOXLITE_REST_URL="https://api.boxlite.ai"
export BOXLITE_API_KEY="..."        # create it in the console under API Keys

boxlite create --name dressme \
  --auto-stop 15m --inbound enabled \
  -e GEMINI_API_KEY="$GEMINI_API_KEY" -e GEMINI_MODEL="$GEMINI_MODEL" -e GEMINI_MODEL_FAST="$GEMINI_MODEL_FAST" \
  -e GOOGLE_PLACES_API_KEY="$GOOGLE_PLACES_API_KEY" -e PORT=8000 \
  -v dressme-data:/data \
  docker.io/YOURNAME/dressme-outfit-check:1
boxlite start dressme
boxlite network tunnel dressme 8000
```

The flags `--name`, `--auto-stop`, `--inbound`, `-e`, `-v`, `start`, `network tunnel` all appear in the official CLI reference/quickstart. I did not confirm how the image's own CMD interacts with `create` when no command is given, so test it. (check in the BoxLite dashboard)

## 4. Keep idle-stop and wake-on-access ON

- In the console these are called **Stop when idle** (SDK `auto_stop`, seconds; default 900 = 15 minutes) and **Wake on access** (SDK `auto_resume`, default true). Leave both on. Do not use `--auto-stop 0` (that disables idle stop and the box would bill all the time).
- Idle means "no SDK, terminal or preview traffic". Work running inside the box does not count. The docs do not say whether a long open SSE stream counts as traffic, so a 60-120 second analysis could in theory be stopped mid-way if the box looks idle. Mitigation: use an idle time of 15 minutes or more (the default), never lower. If answers get cut off, raise it. (check in the BoxLite dashboard)
- When a stopped box is opened by its HTTPS URL, BoxLite can start it and reach its saved startup service. Memory is not restored: the app restarts fresh, so open follow-up chats end (the page says the chat expired; just run a new check). Rate limits and the venue cache are in the SQLite file on disk, so they survive. The first visit after sleeping is slow (the app must boot; I measured about 6 seconds locally, plus box start time).
- "Delete after stopping" (`auto_delete`) defaults to Never. Keep it that way for a stable box, or you lose the disk.

## 5. Storage for the SQLite file

- Without a volume, the file lives on the box disk. It survives stop and wake (the disk is retained) but is lost if the box is deleted or recreated.
- For safety, mount a managed volume at `/data` (the image sets `DB_PATH=/data/dressme.sqlite3`). Console: **Volumes > New Volume**, then mount it when creating the box. CLI: `boxlite volume create --name dressme-data`, then `-v dressme-data:/data` in `boxlite create`. Mounting only happens when the box is created. Volumes outlive boxes.
- The container runs as non-root (uid 10001). If the volume is root-owned, the app may fail to write the DB. If you see "unable to open database file" in logs, tell me and I will change the user. (check in the BoxLite dashboard)
- If storage is lost, it is not a disaster: the cache simply rebuilds. The demo wardrobes in `data/wardrobes/` are baked into the image.

## 6. Check that it works

```powershell
curl https://YOUR-URL.proxy.boxlite.ai/api/health
```

It should return `{"status":"ok",...}` and show `"gemini_key_set":true`. Then open the URL in the browser and try an outfit check. If a page says "preview warning", that is the BoxLite preview notice; scripts can send the header `X-BoxLite-Skip-Preview-Warning: true`.

### Warm the cache before the demo

The venue cache on the box starts empty (your local cache is not in the image). After deploying, run **one outfit check per demo venue** on the live URL. The first check per venue takes longer (the agent studies the venue photos); after that the venue profile is cached for 7 days and checks are faster.

## 7. Logs

CLI: `boxlite logs dressme -n 100` (add `-f` to follow). In the console, check for a Logs tab on the box page (check in the BoxLite dashboard). The app logs to stdout (`PYTHONUNBUFFERED=1`).

## 8. Updating the app

1. Rebuild and push with a new tag (`:2`).
2. Create a new box from the new image (the image is chosen at box creation). Mount the same volume (stop or delete the old box first so the volume is free).
3. Move the URL. A managed domain can be rebound with `boxlite domain bind` (see docs/cloud/managed-domains). (check in the BoxLite dashboard for the console equivalent)
4. Delete the old box.

## 9. Cost-saving tips

- Pricing (from docs): $0.0504 per vCPU-hour, $0.0144 per GiB-hour of memory, $0.00018 per GiB-hour of disk. Small size is about $0.067/hour running and about $1.30 for 30 days stopped (disk only).
- Compute billing stops when the box stops; disk billing continues until the box is deleted. A stopped Small box costs about $1.30/month.
- Keep idle-stop at 15 minutes (do not disable it). Use the Small size. The app is light.
- The app is public. Keep `MAX_REQUESTS_PER_IP_PER_DAY` low so strangers cannot burn your Gemini quota. The counter is stored in SQLite, so it survives idle-stop.
- Delete test boxes you no longer use.
- Do not paste the API key into chat or commit `.env`.

## Doc URLs used

- https://docs.boxlite.ai/llms.txt (index)
- https://docs.boxlite.ai/cloud/quickstart.md
- https://docs.boxlite.ai/cloud/use-your-image.md
- https://docs.boxlite.ai/cloud/box-lifecycle.md
- https://docs.boxlite.ai/cloud/serve-http.md
- https://docs.boxlite.ai/cloud/mount-a-volume.md
- https://docs.boxlite.ai/cloud/managed-domains.md
- https://docs.boxlite.ai/cloud/private-images.md
- https://docs.boxlite.ai/cloud/box-from-code.md
- https://docs.boxlite.ai/cloud/box-costs.md
- https://docs.boxlite.ai/cloud/cost-controls.md
- https://raw.githubusercontent.com/boxlite-ai/boxlite/HEAD/docs/reference/cli/README.md
