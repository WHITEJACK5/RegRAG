# Deploy to a Hugging Face Space

Status: **not deployed, and not deployable on the free plan as specified**.
Hugging Face's current policy (checked 2026-12-07) requires a paid plan to
create a Docker Space: PRO for a personal account, Team or Enterprise for an
organization. The free CPU hardware itself would fit this app (2 vCPU, 16 GB
RAM, 50 GB disk), but creating the Docker Space is the blocker, not the
memory or disk. The repository is staged and ready; the runbook below is the
remaining work if a paid plan is used.

The spec's "Hugging Face Space with Docker, free CPU" assumes a free Docker
Space that the platform no longer offers. The project therefore records a
documented fallback: Docker and local serving are supported, the README says
"no public host", and no cold-start or memory number is invented.

## Prerequisites

- A Hugging Face account with write access **and a paid plan**: PRO for a
  personal account, or Team/Enterprise for an organization. As of 2026-12-07,
  Docker Spaces cannot be created on a free personal plan.
- The `hf` CLI (`pip install -U huggingface_hub`).
- A Gemini API key. It goes into the Space as a secret, never into git.
- A CPU Space. The default CPU Basic hardware is 2 vCPU, 16 GB RAM, and 50 GB
  of non-persistent disk; check the current limits again before sizing the
  index or adding a reranker.

## 1. Authenticate

```powershell
hf auth login
hf auth whoami
```

## 2. Create the Space

```powershell
hf repo create <user>/regrag --repo-type space --space-sdk docker
```

Use the same `<user>` in every command below.

## 3. Stage the runtime files

```powershell
.\.venv\Scripts\python.exe scripts\prepare_space.py
```

This writes `build/space/` with the app, package, static page, corpus
artifacts, a Space `README.md` containing the required YAML, and a Dockerfile
built with `PRELOAD_MODEL=1` so BGE-M3 is inside the image. It excludes
`.env`, tests, docs, evaluation artifacts, caches, and logs.

If the build is too heavy for the free tier, stage without the baked model:

```powershell
.\.venv\Scripts\python.exe scripts\prepare_space.py --no-preload
```

That keeps the image small and downloads BGE-M3 at startup; cold start will
be longer.

## 4. Upload

```powershell
hf upload <user>/regrag build/space --repo-type space
```

Watch the build log in the Space UI. A baked BGE-M3 image is roughly 5 GB and
can take a while to build.

## 5. Add the secret

Space **Settings → Variables and secrets → New secret**:

- Name: `GEMINI_API_KEY`
- Value: your key

Never add it to `README.md`, `Dockerfile`, or a committed file.

## 6. Verify the deployment

Replace `<space>` with the real URL:

```powershell
curl.exe -s https://<space>.hf.space/healthz
curl.exe -s -o NUL -w "%{http_code}`n" https://<space>.hf.space/
curl.exe -s -X POST https://<space>.hf.space/ask -H "Content-Type: application/json" -d '{\"question\":\"What exit option must a borrower be given during the cooling-off period of a digital loan?\"}'
```

Expected: `/healthz` returns breaker, cache, and budget state; `/` returns the
page; `/ask` returns a validated answer or a visible refusal. A live answer
spends one Gemini call, so check the quota first.

## 7. Measure memory and cold start

The spec requires both numbers in the README.

- **Memory:** read the Space's metrics panel (or the container log) after one
  answered request. Record peak RSS in MB.
- **Cold start:** after the Space sleeps, request `/healthz` and measure the
  time until the first 200. Record it in seconds. The baked-model image is
  faster here; the `--no-preload` image pays the download.

Write the numbers to `data/eval/serve_space_v1.json`:

```json
{
  "space_url": "https://<space>.hf.space",
  "measured_utc": "<date>",
  "hardware": "free CPU",
  "image_bytes": 0,
  "peak_rss_mb": 0,
  "cold_start_seconds": 0,
  "live_answer_seconds": 0,
  "notes": "one live Gemini call; breaker closed; budget remaining recorded"
}
```

Use real measurements only. Do not estimate.

## 8. Update the public README

1. Replace the `Live:` line with the Space URL.
2. Add the memory and cold-start numbers under `## Cost and ops`.
3. Link the Space from `## Demo` or the top line.
4. Commit: `docs: record the Hugging Face Space deployment`.
5. Push, then confirm CI: tests green, gate red on faithfulness.

## If the free tier cannot host it

This is the current outcome. Document the fallback instead of claiming a
deployment:

- keep the Docker/local path as the supported run mode;
- record the limit that blocked the Space (Docker Spaces require a paid plan
  as of 2026-12-07; the free CPU hardware itself fits);
- add the fallback sentence to `## Cost and ops`;
- note the deviation in `docs/DECISIONS.md`.

The spec allows a documented fallback. It does not allow an invented URL.
