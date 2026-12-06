# Docker release guide

## 1. Start the published image

From the repository root, change to `studio/`. No Python or Node installation/build is required. Docker must be running in Linux-container mode. Release platform is Linux/amd64.

```powershell
Set-Location studio
docker compose -f compose.release.yaml pull
docker compose -f compose.release.yaml up -d --wait
docker compose -f compose.release.yaml ps
```

Open http://127.0.0.1:8000. The default release uses the dated December 6 release-fixes tag, not the mutable `latest` tag. Set `WARDIQ_STUDIO_IMAGE` to deliberately select another verified release. Change `WARDIQ_DOCKER_PORT` for a port conflict.

For an existing Compose installation, run from the same directory and use the same `-p` project name (if previously set) so existing volumes are reused. Do not copy real databases into images. Never use `down -v` unless you intend to delete all saved data. The original `compose.yaml` remains available for source builds.

Optional persistent configuration: create `studio/.env` (gitignored) and set `WARDIQ_STUDIO_SESSION_SECRET` to a securely generated random value. Keep the same secret across restarts. Keep cookie-secure false for localhost HTTP; enable it only with HTTPS. Do not overwrite an existing `.env` or publish its contents.

## 2. Models

First online use downloads pinned CLIP (approximately 600 MB); the `wardiq_hf_cache` volume caches it. Cold CPU startup can take 15–25 seconds after downloading. Test a real sample upload after HTTP health passes.

For offline CLIP, use the complete snapshot, including tokenizer/config/preprocessor files and weights; keep the host cache available if it contains symlinks:

```powershell
$env:WARDIQ_CLIP_HOST_DIR = (Resolve-Path 'C:/path/to/complete/clip-snapshot').Path
docker compose -f compose.release.yaml -f compose.clip-offline.yaml up -d --wait
```

The required revision is `openai/clip-vit-base-patch32@3d74acf9a28c67741b2f4f2ea7635f0aaf6f0268`. The override mounts it read-only and disables downloads.

To enable the provisional M3 Logistic Regression model, verify its exact checksum before loading the trusted artifact:

```powershell
$env:WARDIQ_M3_LR_HOST_FILE = (Resolve-Path 'C:/path/to/logistic_regression.joblib').Path
$expected = '1828c0b67cee92ec3c378a11772d6a3b3899648898d495292e5b257fed59c5a4'
if ((Get-FileHash -LiteralPath $env:WARDIQ_M3_LR_HOST_FILE -Algorithm SHA256).Hash.ToLowerInvariant() -ne $expected) { throw 'Unexpected M3 checkpoint checksum' }
docker compose -f compose.release.yaml -f compose.models.yaml up -d --wait
```

For both models, include all three `-f` options on startup: release, models, and clip-offline. Keep the same options on subsequent `up` commands; omitting an override removes that mount when recreating the container. Never load an untrusted joblib file.

No approved M2 category/attribute checkpoint is bundled: category confirmation stays manual, and missing attribute evidence remains unknown. Without the M3 artifact, the rule-based fallback is expected. The Pipeline tab must identify the actual mode; trained M3 and WUS remain provisional. Full dataset reproduction requires separate datasets, not just this app image.

## 3. Initial administrator and recovery

```powershell
docker compose -f compose.release.yaml exec studio python -m app.cli create-admin --email amireyad93@gmail.com --name "Eyad Amir"
# If that account already registered through the website, use instead:
docker compose -f compose.release.yaml exec studio python -m app.cli create-admin --email amireyad93@gmail.com --name "Eyad Amir" --promote
# Password recovery (interactive):
docker compose -f compose.release.yaml exec studio python -m app.cli reset-password --email amireyad93@gmail.com
```

Only execute the appropriate creation or promotion command. Then log in through the normal web page; admin privileges are stored in the database, never inferred from the email address. Passwords are prompted, not passed in arguments. No real account is created automatically by this release.

## 4. Consistent backup and restore

Run from `studio/`. Stop the web service while copying both database and uploads so they form a consistent snapshot. These one-off CLI containers share the same named data volumes. Always check each command succeeds before proceeding. Choose a new empty backup directory each time.

```powershell
$backupRoot = Join-Path (Get-Location) ('backups/' + (Get-Date -Format 'yyyyMMdd-HHmmss'))
New-Item -ItemType Directory -Path $backupRoot -ErrorAction Stop | Out-Null
docker compose -f compose.release.yaml stop studio
docker compose -f compose.release.yaml run --rm --no-deps --volume "${backupRoot}:/backups" --entrypoint python studio -m app.cli backup --output /backups
docker compose -f compose.release.yaml start studio
```

The backup contains `wardiq_studio.db`, `uploads/` and `backup_manifest.json`. Store a protected copy outside the laptop. The model cache can be downloaded again and is not part of the account/photo backup.

Restore replaces current account and photo data. First retain a separate backup of the current state. Select the intended backup directory, then run:

```powershell
$backupRoot = (Resolve-Path 'backups/SELECT-YOUR-BACKUP').Path
docker compose -f compose.release.yaml stop studio
docker compose -f compose.release.yaml run --rm --no-deps --volume "${backupRoot}:/backups:ro" --entrypoint python studio -m app.cli restore --source /backups --confirm
docker compose -f compose.release.yaml start studio
```

`start` preserves the stopped container's original model mounts. Confirm login, saved outfits and private photos after restore.

## 5. Demonstration acceptance checklist

1. `/api/health` responds; browser shows the built frontend and Pipeline capability labels.
2. Launch Nadia, Tariq and Layla demos; check wardrobes, sample gallery and reset isolation.
3. Upload a clear garment and reject a non-clothing image; confirm the garment category manually.
4. Generate outfits, like/dislike, compare, save, and switch between model ranking and labelled display variety.
5. Exercise Today's Outfit, wear history, Style This Piece, trip planner, quiz and bulk upload. Weather remains manually selected.
6. Register separate test users; verify wardrobes/photos are private and a normal user cannot access admin controls.
7. Log in as the configured admin and inspect users; avoid changing real accounts during demonstration.
8. Restart the container and confirm saved state persists. Test backup/restore only against isolated test data before relying on it.

Health alone does not validate CLIP, missing checkpoints or recommendation quality. Use the Pipeline tab and actual upload/recommendation journeys. Public Azure hosting, email recovery and live weather are separate follow-up work.

## 6. Publish the tested application image

This release also fixes restore into a mounted uploads volume. Build and verify this release before publishing. Authenticate interactively, tag the verified local release and push both tags:

```powershell
docker login --username eyad0023
docker tag wardiq-studio:2026-12-06-release-fixes eyad0023/wardiq-studio:2026-12-06-release-fixes
docker push eyad0023/wardiq-studio:2026-12-06-release-fixes
docker tag eyad0023/wardiq-studio:2026-12-06-release-fixes eyad0023/wardiq-studio:latest
docker push eyad0023/wardiq-studio:latest
```

In Docker Hub, set the short description to `WARDIQ fashion recommendation dashboard - frontend, API and persistent private wardrobes.` and paste `DOCKER_HUB_README.md` into the repository Overview. `docker push` uploads image layers/tags; it does not update the Docker Hub description or GitHub source. Merge the release-files branch through a pull request before sharing the source links in that Overview.
