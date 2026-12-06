# TrailCam Analytics — v0.2.0 experimental alpha

Local trail camera photo inventory and experimental CPU wildlife classification for Unraid.
Target repository: `gnl221/trailcam-analytics`. Single FastAPI process, SQLite, read-only photo archive. No authentication or CSRF protection yet: use only on a trusted LAN. No image uploads to a cloud inference service; model weights are downloaded on first use. No weights are bundled.

See [NOTES.md](NOTES.md) for the development conversation and history.

## What works in the application code

- Recursive JPEG (including uppercase JPG), PNG and WebP inventory; periodic scanning and exact SHA-256 duplicate detection.
- EXIF capture timestamp, top-level directory as camera identifier, manual label, notes, reversible exclusion.
- SpeciesNet 5.0.5 adapter: stage a batch of new unique images, validate their hashes, call its documented CLI, persist raw predictions/detections and confidence. The dashboard displays the AI result separately from manual review. Manual labels take precedence in graphs and Excel. Low-confidence results display Unknown; deer display Deer unknown, not Buck/Doe.
- Additive SQLite migration; existing reviews remain intact. Failed individual images can be retried from the UI. Infrastructure failures retry on a subsequent scan; persistent failures may block the queue until resolved. One batch per scan cycle; model is reloaded for every batch.
- Draft GHCR workflow, Unraid template, optional Coral smoke-test image. Coral is not used for wildlife inference yet.

The adapter has been tested with simulated results only. Actual SpeciesNet installation, model download, inference, accuracy, container builds and Coral device access have not been verified here.

## Local Docker build

```sh
mkdir -p images data
sudo chown 1000:1000 data
docker compose up --build -d
docker compose logs -f trailcam
```

Open http://localhost:8080. Put images into `images/<camera>/<date>/`. To allow access from another trusted LAN machine, change the Compose binding to `8080:8080`. Original photographs are mounted read-only. A file with no EXIF capture time remains unknown rather than substituting the filesystem timestamp.

## Settings

| Variable | Default | Meaning |
|---|---|---|
| INFERENCE_BACKEND | speciesnet | Set `none` for inventory/manual review only |
| SCAN_INTERVAL | 60 | Seconds between completed scan/inference cycle and next scan |
| CPU_THREADS | 4 | Requested numerical library thread count, not a hard CPU limit |
| INFERENCE_BATCH | 32 | Max new unique images per cycle |
| AI_THRESHOLD | 0.65 | Minimum confidence for mapped automatic label |
| INFERENCE_TIMEOUT | 1800 | Maximum seconds per model subprocess |
| SPECIES_COUNTRY | empty | Optional ISO3 country (USA for US cameras) |
| SPECIES_REGION | empty | Optional US state code (MI for Michigan cameras) |

If cameras are all in Michigan, set country USA and region MI. Geofencing is disabled by default because camera locations have not been confirmed. Model cache paths are under `/data/model-cache`, with HOME also set to `/data` in the wildlife image. Reserve several GB of disk space for dependencies, cached model weights and temporary photo copies. Changing AI threshold or model configuration affects future results only; bulk reclassification is not yet implemented.

## Unraid test

The GHCR image is not available until a successful build publishes it. Use `ghcr.io/gnl221/trailcam-analytics:latest` (or a version tag) after publication. For a private package, configure registry credentials or build locally. Network bridge; host port 8080 -> container port 8080; mount `/mnt/user/trailcams` to `/images:ro` and local appdata `/mnt/user/appdata/trailcam-analytics` to `/data:rw`. Prefer a single pool/disk for SQLite appdata. Default user UID/GID 1000:1000; override with `--user UID:GID` if needed, and ensure it can write appdata and read the archive. Do not recursively change archive permissions. Back up SQLite with its backup mechanism or stop the container before copying.

## Optional USB Coral smoke test

Use the lightweight base stage (no PyTorch) for the separate diagnostic image:

```sh
docker build --target base -t trailcam-analytics:dev .
docker build -f Dockerfile.coral -t trailcam-analytics:coral-dev .
docker run --rm --device /dev/bus/usb:/dev/bus/usb \
  -v "$PWD/models:/models:ro" trailcam-analytics:coral-dev \
  python -m app.coral_probe /models/model_edgetpu.tflite
```

Requires your own compatible compiled model; invokes zero inputs only. USB device permissions and re-enumeration may require host configuration. PCIe would require host driver and `/dev/apex_0`. This does not accelerate SpeciesNet.

## GitHub / Community Applications

The workflow runs Python unit tests and builds/publishes the linux/amd64 image to GHCR. Docker build includes a SpeciesNet CLI import/help smoke test, not actual inference. The XML template and profile contain the target namespace. Private development is fine; make repository/package publicly accessible before Community Applications submission, add icon and support instructions, and validate container/runtime. See https://ca.unraid.net/submit/help. Review MIT project license and third-party model terms before public release. SpeciesNet code is Apache-2.0; its models are downloaded separately.

## Next milestones / limitations

- Actual CPU inference test with representative photos; benchmark on Ryzen 2700/2700X. Batch time, CPU use and accuracy should be measured; no performance promise.
- Multi-detection species labels and animal counts; buck/doe/fawn classifier; preserve uncertain deer classification. Current analytics count images, not individuals or independent wildlife encounters.
- Camera location/timezone configuration, overlay OCR for timestamp and temperature, local moon calculation, opt-in weather enrichment, time/temperature/moon/location graphs. These are not implemented yet. No EXIF means no capture time yet.
- Burst grouping, thumbnail caching, review audit trail, reclassification controls, authentication and release hardening.
- Existing paths that are overwritten are reported as changed, but not reindexed; missing files remain in the inventory. Cross-camera exact duplicates are suppressed; excluding a canonical image can hide all its copies in default export. Duplicate resolution needs further work. Atomic file arrival (temporary filename then rename) is recommended.

## Tests

```sh
python -m pip install -r requirements.txt pytest httpx
python -m pytest -q
```

Tests cover indexing, duplicate detection, manual review, XLSX export, classification normalization, batching, error handling and keeping manual overrides. Model output is simulated. No actual model or Docker execution in these tests.
