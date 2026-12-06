# TrailCam Analytics — development notes and conversation history

This is the project-specific record of the ChatGPT collaboration on December 6, 2026. User messages are reproduced verbatim below. Assistant replies are consolidated into a chronological, shareable Markdown record of the substantive discussion, including design decisions, commands, implementation status and limitations. Interactive mockups, generated UI controls, attachment links and citation widgets are represented in text rather than reproduced as a literal chat export. No unrelated account details or private context are included.

## 10:52 AM EST — Initial requirements

**Greg (gnl221):**

> I want to create a python program to run in a docker container on a UnRaid server. It will have a Coral TPU attached over USB. It will have a folder of trail cam images as a volume that needs to be scanned on a regular basis for new files. I need to have things identified in the images. These will include deer (Buck vs. Doe), coyote, Fox, Human, Racoon and other. Then the data needs to be graphed with date, time, temp, moon phase and location of the camera. It should have a web dashboard and output an Excel spreadsheet. There should be access to the data for fine tuning like removing duplicates or omitting unwanted data. Lets work on setting up the docker container in github and adding it to the unraid apps. Also suggest which is best the Coral TPU pcie or USB-C version if there is a difference. The CPU on the machine is a Ryzen 7 AM4 series. Will that out perform the Coral TPU?

**Assistant — design discussion:**

Suggested working name: TrailCam Analytics (potential Lehto's Lab project). Local-first open-source wildlife analytics platform, not merely an image classification script. Decouple inference from storage and UI so models and accelerators are interchangeable.

### Hardware

- Support CPU, Google Coral USB, and PCIe/M.2 Coral where feasible.
- Single Edge TPU USB and PCIe variants both have nominal 4 TOPS; PCIe has lower communication overhead, but not twice the inference capability. Dual Edge TPU has 8 TOPS aggregate across independent TPUs and needs two compatible PCIe connections.
- USB 3.0 is portable and does not need a dedicated host PCIe kernel driver. USB-C describes the connector, not a guarantee of USB 3 speeds. PCIe requires compatible slots/adapters and host driver.
- Coral requires compatible fully quantized TensorFlow Lite models compiled for Edge TPU; it cannot run arbitrary PyTorch or ONNX models.
- CPU is more flexible and handles preprocessing and training. No reliable performance winner without benchmarking the same workload and accuracy. Coral may offer better performance per watt on supported models.
- Start with Ryzen and existing USB Coral, avoid purchasing PCIe initially. Still images are not a real-time workload. Benchmark images/s, CPU utilization, accuracy and power.

Reference: https://coral.ai/products/accelerator/ and https://coral.ai/docs/edgetpu/models-intro/

### Proposed architecture

Read-only image share → periodic scanner (hash, EXIF, queue) → detector → species classifier → optional deer sex classifier → metadata enrichment → persistent SQLite → dashboard, review UI and Excel export.

Suggested stack: FastAPI, Jinja2/Bootstrap, Chart.js, SQLite/SQLAlchemy, pathlib, APScheduler, Pillow/OpenCV, ONNX Runtime or PyTorch, TensorFlow Lite/libedgetpu, Astral or Skyfield, Open-Meteo, openpyxl, pytest, GitHub Actions and GHCR. These are architectural suggestions; the alpha uses a smaller set of dependencies and Python's sqlite3.

### Wildlife models

- [MegaDetector](https://github.com/microsoft/MegaDetector) detects animal, person and vehicle in trail-camera photos, including infrared images.
- [SpeciesNet](https://github.com/google/cameratrapai) combines wildlife detection and classification, with approximately 2,000 species supported. Full Coral compatibility not established.
- Target categories: buck, doe, fawn, deer unknown sex, coyote, fox, raccoon, turkey, human, other wildlife, squirrel, rabbit, dog, cat, vehicle, empty, unknown.
- Proposed stages: detect each animal, classify species, then classify deer as buck/doe/fawn/unknown. Absence of visible antlers does not prove a doe: antlers may be obscured or shed.
- Preserve reviewer corrections as labeled data for training a region-specific MobileNet or EfficientNet-Lite model. Train separately from Coral and compile a compatible quantized model.

### Data and metadata

Capture date/time (EXIF or camera stamp); camera ID, configured location and optional GPS/timezone; temperature from camera stamp/EXIF or optional historical weather; moon phase and illumination computed locally; species, sex, count, model confidence, day/night from sunrise and sunset, SHA-256, review status, exclusion, event ID. Separate images from detections to eventually support multiple animals in one photo.

Temperature overlays differ by manufacturer. Optional [Open-Meteo historical weather](https://open-meteo.com/en/docs/historical-weather-api) estimates should be marked as estimates, not camera measurements, and external requests should be opt-in because they transmit location information.

Suggested share structure:
```text
/mnt/user/trailcams/
  NorthWoods/2026-10/
  NorthWoods/2026-11/
  SouthField/2026-11/
  Creek/2026-12/
```

Register top-level folders as camera IDs. Keep originals mounted read-only; store appdata, thumbnails and corrections separately.

### Dashboard design

The chat showed an interactive dark green/gray mockup with simulated data, not actual wildlife measurements. Filters for species and camera; summary counts for photos, detections, cameras and reviews; species bars; activity graphs by hour, temperature and moon phase; recent detection thumbnails, confidence and metadata.

Planned pages: Dashboard, Gallery, Review, Analytics, Cameras, Exports and System (TPU, progress, benchmarks, logs). Date/time, location, species and environmental filtering; Excel output.

Duplicate handling: SHA-256 for exact copies, perceptual hash for visual similarity, configurable time windows for burst/encounter grouping. Five photos of the same deer in ten seconds need not count as five encounters. Allow merge, exclude/restore, change counts/species/sex, and retain original predictions separately from human corrections.

### v0.1.0 alpha

Initial ZIP contained FastAPI app, SQLite scanner, dashboard, manual classification/exclusion, EXIF, exact duplicates, Excel export, Dockerfile, experimental Coral probe image, Compose, GitHub Actions, Unraid XML and CA profile, tests and MIT license.

Three Python tests passed in the prior development environment; XML/YAML parsed. Actual Docker build, hardware access and wildlife model inference were not tested.

Initial deployment defaults: port 8080, bridge networking, no privileged mode, /images read-only from /mnt/user/trailcams, /data writable from /mnt/user/appdata/trailcam-analytics, 300-second scan interval.

USB mapping: `--device=/dev/bus/usb:/dev/bus/usb` (permissions and enumeration need testing). PCIe mapping: `--device=/dev/apex_0:/dev/apex_0` after host driver installation. Non-root container device permissions must be resolved.

GitHub source and GHCR publishing suggested. Unraid CA submission after actual AI features and installation testing; icon, support links, documentation and template needed. References: https://ca.unraid.net/submit and https://ca.unraid.net/submit/help and https://github.com/unraid/unraid-community-apps-starter

Original roadmap:
- 0.1: scanner, database, manual review, export and Docker.
- 0.2: CPU wildlife recognition (multiple animals/counts originally envisioned, but initial integration only primary species).
- 0.3: camera configuration, temperature, OCR, moon, sunrise/sunset.
- 0.4: analytics, encounter grouping, review history and Excel improvements.
- 0.5: deer classifier, Coral models, USB/PCIe support and benchmarks.
- 1.0: authentication, documentation, stability and CA release.

## 11:02 AM EST — Hardware and project settings

**Greg:**

> Continue developing the TrailCam project using these details:
> CPU: 2700 / 2700X
> Coral: USB
> Camera models: miscellaneous cams that all upload in jpg. 
> Number of images: Under 1,000
> GitHub username: gnl221
> Project name: trailcam-analytics

**Assistant — v0.2.0 development:**

Both Ryzen 2700-series CPUs have 8 cores and 16 threads. For fewer than 1,000 JPEGs, start with CPU recognition; no additional hardware purchase needed. Proposed settings: linux/amd64, four CPU threads, 32 images per batch, 60-second scan interval, SQLite, Fahrenheit, America/Detroit as proposed default, port 8080. Camera location remains unconfirmed. These are configurable defaults/proposals, not measured performance. Support uppercase JPG and mixed camera models.

GitHub account verified; target repo initially returned 404. Assistant suggested creating it, initially private during testing, but user subsequently created it public. Target image: ghcr.io/gnl221/trailcam-analytics:latest.

SpeciesNet CLI integration selected; it automatically downloads model weights on first use. Current pipeline classifies primary subject per photo; multi-species, individual counts and buck/doe remain future work.

v0.2.0 ZIP: automatic inference queue, configurable batch and CPU threads, model cache, 65% threshold, separate AI/manual labels, retry mechanism, AI results in spreadsheet, additive DB migration, repository-specific templates.

Six Python tests passed with simulated SpeciesNet output. Not a real inference benchmark or verified Docker/model installation. Coral is a diagnostic experiment only. No advanced graphs, environmental data, OCR, buck/doe model, authentication or CA publication yet.

Compose development configuration:
```yaml
services:
  trailcam:
    build: .
    image: trailcam-analytics:dev
    ports:
      - '127.0.0.1:8080:8080'
    environment:
      SCAN_INTERVAL: '60'
      INFERENCE_BACKEND: speciesnet
      CPU_THREADS: '4'
      INFERENCE_BATCH: '32'
      AI_THRESHOLD: '0.65'
      SPECIES_COUNTRY: ''
      SPECIES_REGION: ''
    volumes:
      - ./images:/images:ro
      - ./data:/data
    restart: unless-stopped
```
Optional geographic filtering if cameras are confirmed in Michigan: SPECIES_COUNTRY=USA, SPECIES_REGION=MI. Leave disabled until location confirmed.

Performance estimator in the chat used hypothetical seconds per image × photo count plus waits between batches, excluding model loading/download/preprocessing. Eventually keep models loaded instead of reloading per batch.

Proposed camera folders Camera01, Camera02, Camera03 under /mnt/user/trailcams; data and model-cache in /mnt/user/appdata/trailcam-analytics. Future Tesseract OCR with configurable manufacturer/camera profiles for mixed overlays.

Suggested installation after successful GHCR build and registry access:
```bash
docker run -d --name TrailCam-Analytics --restart unless-stopped \
  --cpus=4 -p 8080:8080 \
  -e SCAN_INTERVAL=60 -e INFERENCE_BACKEND=speciesnet \
  -e CPU_THREADS=4 -e INFERENCE_BATCH=32 -e AI_THRESHOLD=0.65 \
  -v /mnt/user/trailcams:/images:ro \
  -v /mnt/user/appdata/trailcam-analytics:/data:rw \
  ghcr.io/gnl221/trailcam-analytics:latest
docker logs -f TrailCam-Analytics
docker stats TrailCam-Analytics
```
Appdata must be writable by UID/GID 1000:1000 or an appropriate override. UI at http://YOUR_UNRAID_IP:8080. LAN-only until authentication. Original command not tested.

Next steps: establish repo → test GitHub Actions build → real CPU inference → OCR/environmental metadata → analytics → Coral models/benchmarks → CA release. Original images (daylight and IR, with original stamps) will help develop metadata recognition.

## 11:18 AM EST — Repository and history

**Greg:**

> I have added the github repo and you should now have access. I would like to add a notes section that includes our whole interaction here for sharing and history purposes. Please update the GitHub repo and add our chat info.

**Assistant:** Verified public repository gnl221/trailcam-analytics with write permission and default branch main. This file starts the shareable history. Import the v0.2.0 alpha and retain documented verification limitations. Future changes should add dated notes or link to issues and commits.

## Open engineering questions

- Confirm actual Ryzen model and camera locations/time zones; collect sample JPEGs and metadata overlays.
- Test Linux/amd64 image build and actual SpeciesNet downloads/inference on Unraid.
- Measure CPU throughput and memory, model accuracy, and compare only compatible Coral models.
- Resolve GPU/TPU device permissions and non-root storage permissions.
- Add stable-file ingestion, timestamp provenance, weather opt-in, camera mapping, event grouping, multi-object detection, review audit trail, authentication and export improvements.
- Publish CA only after testing and adding icon/support/release documentation.

This history is a consolidated record, not a byte-for-byte export of the original chat interface. Earlier test results are historical claims; GitHub CI and hardware testing are independent validation.

## 11:31–11:33 AM EST — Source import troubleshooting

Greg asked: “what is the API error and how do we fix it?” The bulk import failed with `TypeError: Cannot read properties of undefined (reading 'tree')` because the connector's simplified commit response omitted the expected nested Git tree metadata. Authentication and permissions were working. Three options were discussed: individual file creation, Git tree import, or native Git push.

Greg chose: “Lets go with Option 1. Please upload the code to the repo”. The individual-file import is being used on main, preserving this history. The GitHub Actions workflow is added last to avoid triggering CI against an incomplete project. The v0.2.0 source is still experimental; real model, Docker build and Coral validation remain separate checks.
