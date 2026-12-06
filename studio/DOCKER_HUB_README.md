# WARDIQ Studio

Local fashion recommendation application and project dashboard: React frontend, FastAPI API, SQLite migrations, private wardrobes/photos, user/admin login, garment screening, outfit ranking, feedback, saved outfits, wardrobe gaps, wear history and trip planning.

## Verified release

- Image: `eyad0023/wardiq-studio:2026-12-06-release-fixes`
- Source: https://github.com/nhahub/NHA-5-190
- Platform: Linux/amd64 (Docker Desktop Linux containers on Windows).
- `latest` is a moving convenience tag; use the dated tag and digest for repeatable demos.

## Run without building

Download `studio/compose.release.yaml` from the source repository, then run in its directory:

```powershell
docker compose -f compose.release.yaml pull
docker compose -f compose.release.yaml up -d --wait
docker compose -f compose.release.yaml ps
```

Open http://127.0.0.1:8000. The same container serves the website and API.
Named volumes preserve the SQLite database, private uploads and downloaded model cache. Keep the same directory/project name on subsequent runs. `down` retains volumes; `down -v` removes them and deletes stored data.

## Model setup and limitations

The image includes application code, 33 seed photos and 6 upload samples; it excludes passwords, private databases, raw datasets and trained checkpoints.

- Photo screening/embeddings require pinned `openai/clip-vit-base-patch32@3d74acf9a28c67741b2f4f2ea7635f0aaf6f0268`. The first use downloads approximately 600 MB into the persistent model cache; allow internet access and time for CPU warm-up. A healthy HTTP server does not prove the model is ready: launch a demo and test a sample upload.
- Offline use requires a complete local CLIP snapshot mounted with `compose.clip-offline.yaml`.
- Provisional trained M3 scoring requires the separately supplied trusted checkpoint mounted with `compose.models.yaml`. Expected SHA-256: `1828c0b67cee92ec3c378a11772d6a3b3899648898d495292e5b257fed59c5a4`. Without it, scoring uses the labelled rule-based fallback.
- Categories require manual confirmation until an approved category checkpoint is supplied. Missing attribute evidence remains unknown. WUS weights and the available trained M3 model are provisional.
- Weather is manual selection, not a live weather API. This is a local demonstration release, not a full training/dataset distribution or a verified public cloud deployment.

## Administrator and password recovery

```powershell
docker compose -f compose.release.yaml exec studio python -m app.cli create-admin --email you@example.com --name "Project Admin"
```

Enter the password interactively, then sign in through the normal website. For an existing registered account, append `--promote`. Public registration never grants admin access. To recover a password, use the same command prefix with `reset-password --email you@example.com`; self-service email reset is not implemented.

## Operations

Health: http://127.0.0.1:8000/api/health. Pipeline capabilities: the website's Pipeline tab. Logs: `docker compose -f compose.release.yaml logs --tail 100 studio`.

For session secrets, offline models, consistent backups/restores, existing-volume upgrades and the complete demo checklist, see [Docker release guide](https://github.com/nhahub/NHA-5-190/blob/main/studio/DOCKER_RELEASE.md).
