<div align="center">

# 🩺 MAACS
### Maternal Assistive AI Care System
**An AI-assisted fetal ultrasound analysis and clinician decision-support platform**

[![Python](https://img.shields.io/badge/Python-3.13-blue?logo=python)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/API-FastAPI-009688?logo=fastapi)](https://fastapi.tiangolo.com/)
[![React](https://img.shields.io/badge/Frontend-React%2019-61DAFB?logo=react)](https://react.dev/)
[![PyTorch](https://img.shields.io/badge/AI-PyTorch-EE4C2C?logo=pytorch)](https://pytorch.org/)
[![Docker](https://img.shields.io/badge/Deploy-Docker-2496ED?logo=docker)](https://www.docker.com/)
[![License](https://img.shields.io/badge/Status-Academic%20Prototype-orange)](#-clinical-safety--limitations)

*From an ultrasound image to an explainable, reviewable clinical report — with the clinician always in control.*

</div>

---

## 🧭 Explore this project

- [The idea in 60 seconds](#-the-idea-in-60-seconds)
- [What MAACS does](#-what-maacs-does)
- [Interactive pipeline walkthrough](#-follow-one-scan-through-maacs)
- [System architecture](#-system-architecture)
- [AI/ML models explained](#-the-ai--ml-behind-maacs)
- [Measurements and risk interpretation](#-from-pixels-to-clinically-readable-measurements)
- [Explainability and uncertainty](#-trust-transparency-and-human-review)
- [Technology stack](#-technology-stack)
- [Repository map](#-repository-map)
- [Run the project](#-run-maacs-locally)
- [Docker deployment](#-run-with-docker)
- [Train or evaluate models](#-training-and-model-management)
- [API and useful commands](#-api-and-useful-commands)
- [Test data](#-sample-data)
- [Results](#-reported-results)
- [Clinical safety and limitations](#-clinical-safety--limitations)
- [Troubleshooting](#-troubleshooting)
- [Team and acknowledgements](#-team-and-acknowledgements)

> **Reading tip:** Start with “The idea in 60 seconds”, then open the numbered pipeline stages. You do not need to understand every ML term to understand the product.

---

## 💡 The idea in 60 seconds

Fetal ultrasound measurements are meaningful only when they are taken from the correct anatomical view. Finding that view, measuring it consistently, converting pixels into millimetres, and interpreting the result can take time and specialist expertise.

**MAACS helps organise that workflow.** A user uploads a fetal ultrasound image (PNG, JPEG or DICOM). The system checks image quality, predicts the anatomical plane, selects the relevant measurement path, estimates fetal biometry, evaluates screening indicators, and prepares visual evidence for a clinician to review.

```mermaid
flowchart LR
    A["🖼️ Ultrasound image"] --> B["Quality check"]
    B --> C["Plane classification"]
    C --> D{"Which plane?"}
    D -->|"Head"| E["Brain subplane"]
    D -->|"Abdomen"| F["Abdominal measurement"]
    D -->|"Other"| G["No biometry route"]
    E --> H["HC / BPD / OFD / LVW as applicable"]
    F --> I["AC measurement"]
    H --> J["Risk + uncertainty + heatmap"]
    I --> J
    G --> J
    J --> K["Clinician review"]
    K --> L["Approved report"]
```

### The problem → the response

| The challenge | How MAACS responds |
|---|---|
| Correct ultrasound plane is not always obvious | AI-based plane and brain-subplane classification |
| Measurements can vary by operator | Consistent image-processing and measurement workflow |
| Pixels do not automatically equal millimetres | DICOM pixel spacing or explicit manual calibration |
| A model can be confidently wrong | Monte Carlo Dropout uncertainty and review flags |
| A prediction can be hard to interpret | Grad-CAM++ heatmaps and segmentation overlays |
| Clinical accountability must remain clear | Role-based access, audit trail and clinician sign-off |

---

## 🎯 What MAACS does

MAACS is a **workflow**, not just a single neural network.

1. **Accepts ultrasound scans** in common image formats and DICOM.
2. **Checks image quality** and records quality-related warnings.
3. **Classifies the plane** into abdomen, head or other.
4. **Classifies the brain subplane** when the scan is a head view.
5. **Routes the scan** to only the measurements relevant to that view.
6. **Estimates fetal biometry** and records how each value was obtained.
7. **Converts units** using scan calibration when available.
8. **Evaluates screening indicators** against configured reference rules.
9. **Adds evidence**: confidence, uncertainty, Grad-CAM++ and overlays.
10. **Stores the analysis** and supports clinician review and report export.

### What the measurements mean

| Short name | Full name | Why it matters | MAACS route |
|---|---|---|---|
| HC | Head circumference | Supports fetal head-growth assessment | Head view |
| BPD | Biparietal diameter | Width of the fetal head | Head view |
| OFD | Occipitofrontal diameter | Front-to-back head diameter | Head view |
| AC | Abdominal circumference | Supports fetal-growth assessment | Abdomen view |
| LVW | Lateral ventricular width | Supports ventricular enlargement screening | Trans-ventricular view |

The configured routing is intentionally selective:

- **Abdomen → AC**
- **Trans-thalamic head → HC**
- **Trans-cerebellar head → HC**
- **Trans-ventricular head → HC + LVW**
- **Other → no biometry route**

The system may calculate additional head dimensions from the fitted ellipse when a head measurement is available.

---

## 🔬 Follow one scan through MAACS

<details open>
<summary><strong>Stage 1 — Upload and image ingestion</strong></summary>

The user uploads a PNG, JPEG or DICOM scan. The ingestion layer reads the image and, where available, extracts metadata such as pixel spacing. DICOM spacing is especially useful because it provides a physical scale for measurement.

**Why this matters:** without a known scale, the system can identify a boundary in pixels, but it must not pretend that those pixels are millimetres.
</details>

<details>
<summary><strong>Stage 2 — Image quality assessment</strong></summary>

The preprocessing quality module checks whether the image is suitable for analysis. A scan below the configured quality threshold receives a warning. This does not silently turn a poor image into a reliable one; the warning travels with the analysis.

Preprocessing and normalisation prepare the image for the classifiers.
</details>

<details>
<summary><strong>Stage 3 — Standard-plane classification</strong></summary>

A **MobileNetV3-Small** classifier predicts one of three labels:

- `abdomen`
- `head`
- `other`

The prediction includes class probabilities and confidence. The pipeline also runs Monte Carlo Dropout sampling to estimate predictive uncertainty. A low-confidence or high-uncertainty result can be flagged for review.
</details>

<details>
<summary><strong>Stage 4 — Brain-subplane classification</strong></summary>

When the scan is a head plane (or the head probability is high enough to justify an auxiliary check), an **EfficientNet-B0** classifier identifies:

- `transthalamic`
- `transventricular`
- `transcerebellar`

This second decision matters because not every head view supports the same measurements. The routing rules in `configs/clinical.yaml` decide which measurement modules run.
</details>

<details>
<summary><strong>Stage 5 — Segmentation and geometry</strong></summary>

The selected measurement path attempts to delineate the relevant anatomy. The project includes model interfaces for head, abdomen and ventricular segmentation, along with classical computer-vision fallbacks.

For head and abdomen boundaries, the pipeline can fit an ellipse. Ellipse geometry provides circumference and, for the head, the two principal diameters. For the lateral ventricle, a caliper-like width is estimated from the detected region.

Every segmentation result carries method and quality information so a model-based result is distinguishable from a heuristic fallback.
</details>

<details>
<summary><strong>Stage 6 — Calibration and units</strong></summary>

If pixel spacing is available from DICOM or entered by an authorised user, pixel measurements can be converted to millimetres. If spacing is missing, MAACS records an `uncalibrated` warning and retains pixel values rather than inventing a physical measurement.

**Important rule:** no trustworthy calibration → no claim that a pixel distance is a millimetre distance.
</details>

<details>
<summary><strong>Stage 7 — Risk interpretation</strong></summary>

The risk engine compares available measurements with gestational-age-aware reference information and configured screening thresholds. The current rules include screening indicators for:

- IUGR (using AC centiles)
- Microcephaly (using HC z-scores)
- Hydrocephalus / ventricular enlargement screening (using LVW thresholds)

These are screening-support outputs, not diagnoses. Missing measurements, gestational age or calibration can limit interpretation.
</details>

<details>
<summary><strong>Stage 8 — Explainability, review and reporting</strong></summary>

The pipeline can create Grad-CAM++ heatmaps for classifier attention, segmentation overlays, and a combined annotated scan. It records warnings, timing, model/pipeline versions and artefacts.

The backend stores the result, supports a review workflow and provides PDF/DOCX report-generation modules. The final clinical interpretation remains with the clinician.
</details>

---

## 🏗️ System architecture

MAACS is divided into four main layers:

- **React + TypeScript frontend:** dashboard, patient/study management, scan viewer, worklist, model status, users and audit views.
- **FastAPI backend:** authentication, APIs, validation, persistence, job dispatch, review and report export.
- **AI engine:** ingestion, preprocessing, classification, segmentation, measurement, uncertainty, explainability and risk interpretation.
- **Infrastructure:** SQLite for a lightweight local setup or PostgreSQL for the containerised deployment; optional Celery + Redis for background analysis; Docker Compose for services.

```mermaid
flowchart TB
    U["Clinician / Sonographer / Admin"] --> FE["React 19 + TypeScript UI"]
    FE --> API["FastAPI application"]
    API --> AUTH["JWT authentication + RBAC"]
    API --> DB[("SQLite / PostgreSQL")]
    API --> Q{"Task backend"}
    Q -->|"Local mode"| THREAD["Thread runner"]
    Q -->|"Distributed mode"| REDIS["Redis broker"]
    REDIS --> CELERY["Celery worker"]
    THREAD --> PIPE["AnalysisPipeline"]
    CELERY --> PIPE
    PIPE --> ING["Image ingestion + quality"]
    ING --> CLS["Plane + subplane classifiers"]
    CLS --> SEG["Segmentation / classical fallback"]
    SEG --> BIO["Biometry + calibration"]
    BIO --> RISK["Risk engine"]
    RISK --> EXP["Uncertainty + Grad-CAM++ + overlays"]
    EXP --> DB
    DB --> API
    API --> OUT["PDF / DOCX report + review"]
    OUT --> FE
```

### One analysis job, simplified

```mermaid
sequenceDiagram
    actor User
    participant UI as React UI
    participant API as FastAPI
    participant DB as Database
    participant Worker as Worker / Thread
    participant AI as MAACS AI Pipeline

    User->>UI: Upload scan + study details
    UI->>API: Create scan and analysis job
    API->>DB: Save scan/job metadata
    API-->>UI: Job identifier and queued state
    API->>Worker: Dispatch job
    Worker->>AI: Analyse image
    AI->>AI: Quality → classify → route → measure
    AI->>AI: Risk → uncertainty → explainability
    AI-->>Worker: Result + artefacts + warnings
    Worker->>DB: Persist analysis result
    UI->>API: Poll job/result status
    API-->>UI: Result and review state
    User->>UI: Review and sign off
    UI->>API: Save review / export report
```

---

## 🧠 The AI / ML behind MAACS

### 1. Standard-plane classifier — MobileNetV3-Small

**Task:** classify an ultrasound image as abdomen, head or other.

Why this architecture? MobileNetV3 is designed for efficient inference. This project targets CPU-friendly use in clinics where a dedicated GPU may not be available.

The configured model input is 224 × 224, with grayscale images converted to three channels and normalised. The class list and checkpoint path are defined in `configs/models.yaml`.

### 2. Brain-subplane classifier — EfficientNet-B0

**Task:** classify a fetal brain image as trans-cerebellar, trans-thalamic or trans-ventricular.

This is a hierarchical classification design: first decide whether the scan is a head view, then identify which standard brain plane it represents. The subplane determines which measurements are appropriate.

### 3. Segmentation modules

The codebase provides pluggable segmentation interfaces:

| Module | Configured architecture | Intended output | Fallback configured |
|---|---|---|---|
| Head / HC | U-Net++ + ResNet34 encoder | Head boundary / ellipse target | `ellipse_ridge` |
| Abdomen / AC | U-Net++ + ResNet34 encoder | Abdominal boundary | `ellipse_edge` |
| Ventricle / LVW | U-Net + ResNet18 encoder | Ventricular region / width | `ventricle_heuristic` |

The registry loads available checkpoints and the pipeline can use classical methods when a trained segmentation checkpoint is not installed. **The presence of a model configuration does not mean its trained weights are present.** Check the `model_weights/` directory and the model-status page before interpreting a run as deep-learning segmentation.

### 4. Uncertainty — Monte Carlo Dropout

A normal classifier produces one prediction pass. MC Dropout performs multiple stochastic forward passes with dropout active, then measures how much the predictions vary.

- Low variation suggests the model is relatively consistent across passes.
- High variation suggests the prediction is unstable and may need review.

The project configuration sets 30 samples for each classifier. Thresholds are configurable in `configs/clinical.yaml`.

### 5. Explainability — Grad-CAM++

Grad-CAM++ produces a heatmap indicating image regions that contributed to a classifier prediction. It is a visual aid for reviewing model behaviour, not proof that the model reasoned correctly.

### 6. Abnormality fusion model

The codebase contains a fusion-model interface and training script for combining image-derived features, measurements and gestational age. It is optional and only used when a compatible checkpoint is available. The deployed ZIP currently contains the two classifier checkpoints; the fusion checkpoint is not included.

---

## 📏 From pixels to clinically readable measurements

An image boundary is not yet a clinical measurement. MAACS has to connect image geometry to physical units.

### Ellipse-based measurements

For a fitted ellipse with semi-major axis \(a\) and semi-minor axis \(b\), the system estimates circumference using an ellipse-circumference approximation. The two fitted axes also provide head-diameter estimates.

When pixel spacing is known:

\[
\text{distance}_{mm} = \text{distance}_{px} \times \text{spacing}_{mm/px}
\]

If horizontal and vertical spacing differ, the geometry must respect both axes rather than assuming square pixels.

### Gestational-age-aware interpretation

The risk engine uses gestational age and the available measurements to compare values with configured references. Relevant configuration lives in:

- `configs/clinical.yaml` — routing, uncertainty thresholds, screening cut-offs and measurement error settings.
- `ai_engine/abnormality/risk_engine.py` — screening/risk calculations.
- `ai_engine/measurements/` — geometry and measurement calculations.

The thresholds in configuration are screening rules. They must not be presented as a substitute for clinical guidelines, a diagnostic conclusion or a clinician's judgement.

---

## 🛡️ Trust, transparency and human review

MAACS is designed to make uncertainty visible rather than hide it.

- **Confidence:** how strongly the classifier favours its selected class.
- **MC Dropout uncertainty:** how much predictions vary across stochastic passes.
- **Quality flags:** whether the input image or detected boundary needs attention.
- **Calibration flags:** whether measurements can legitimately be expressed in millimetres.
- **Grad-CAM++:** a visual explanation aid for classification.
- **Method labels:** whether a measurement came from a learned segmentation model or a classical fallback.
- **Audit trail:** records important user and system actions.
- **Role-based access:** separates administrator, clinician and sonographer capabilities.
- **Clinician sign-off:** the report is intended to be reviewed, not autonomously issued as a diagnosis.

---

## 🧰 Technology stack

| Area | Technologies |
|---|---|
| Frontend | React 19, TypeScript, Vite, React Router |
| Backend | Python, FastAPI, Pydantic, Uvicorn |
| AI / deep learning | PyTorch, torchvision, timm, segmentation-models-pytorch |
| Image processing | OpenCV, NumPy, SciPy, Pillow |
| Medical imaging | pydicom, SimpleITK |
| Persistence | SQLAlchemy, SQLite / PostgreSQL |
| Background jobs | Thread runner or Celery + Redis |
| Authentication | JWT, bcrypt, role-based access |
| Reporting | ReportLab (PDF), python-docx (DOCX) |
| Deployment | Docker, Docker Compose, Nginx |

---

## 🗂️ Repository map

```text
MAACS_P/
├── ai_engine/                  # Core image-analysis and ML pipeline
│   ├── ingestion/               # PNG/JPEG/DICOM loading and metadata
│   ├── preprocessing/           # Image transforms and quality checks
│   ├── classification/          # Plane and brain-subplane classifiers
│   ├── segmentation/            # Head, abdomen and ventricle segmenters
│   ├── measurements/            # Geometry, HC/AC/LVW calculations
│   ├── uncertainty/             # Monte Carlo Dropout
│   ├── explainability/          # Grad-CAM++
│   ├── abnormality/             # Risk engine and optional fusion model
│   ├── postprocessing/          # Heatmaps, overlays and annotated scans
│   ├── registry.py              # Loads available model implementations
│   └── pipeline.py              # Orchestrates one complete scan analysis
│
├── backend/
│   └── app/
│       ├── api/                 # Auth, patients, studies, scans, reports
│       ├── core/                # Settings, logging and security
│       ├── db/                  # SQLAlchemy models and sessions
│       ├── schemas/              # API schemas
│       ├── services/             # Analysis, queue, audit, storage, exports
│       └── workers/              # Celery and thread-based execution
│
├── frontend/
│   └── src/
│       ├── components/           # Shared UI and layout
│       ├── features/             # Authentication, upload and scan viewer
│       ├── hooks/                # Auth and data hooks
│       ├── pages/                # Dashboard, patients, studies, reports, etc.
│       ├── services/             # API client and formatting
│       └── types/                # TypeScript types
│
├── configs/
│   ├── models.yaml               # Architectures, classes, weights and inputs
│   ├── clinical.yaml             # Routing and screening configuration
│   └── training.yaml             # Dataset paths and training parameters
├── model_weights/                # Installed model checkpoints
├── scripts/                      # Dataset preparation, training and evaluation
├── samples/                      # Small demonstration inputs
├── docker/                       # API/frontend Dockerfiles and Nginx config
├── docker-compose.yml
├── requirements.txt
├── start.sh                      # Local startup (macOS/Linux)
└── start.bat                     # Local startup (Windows)
```

### Where should I look to understand a feature?

| If you want to understand… | Start here |
|---|---|
| The full scan workflow | `ai_engine/pipeline.py` |
| How model checkpoints are loaded | `ai_engine/registry.py` |
| Plane classifier architecture | `ai_engine/classification/` |
| Image quality checks | `ai_engine/preprocessing/quality.py` |
| HC / AC / LVW calculations | `ai_engine/measurements/` |
| Screening rules | `ai_engine/abnormality/risk_engine.py` |
| API routes | `backend/app/api/` |
| Job execution | `backend/app/services/queue.py`, `backend/app/workers/` |
| Database entities | `backend/app/db/models.py` |
| PDF and DOCX exports | `backend/app/services/exports/` |
| Frontend routes and access control | `frontend/src/App.tsx` |
| Model and clinical configuration | `configs/` |
| Training orchestration | `scripts/train_pipeline.py` |

---

## 🚀 Run MAACS locally

### Prerequisites

- Python 3.10+ (the report's experiment environment used Python 3.13)
- Node.js 18+ and npm (needed if the frontend must be built)
- Git (optional, for cloning)
- 8 GB RAM recommended for a comfortable local development experience
- No GPU is required for the lightweight classifier inference path

### 1. Get the code

```bash
git clone <your-repository-url>
cd MAACS_P
```

If you received the project as a ZIP, extract it and open a terminal in the `MAACS_P` folder.

### 2. Create the environment

**macOS / Linux**
```bash
python3 -m venv .venv
source .venv/bin/activate
```

**Windows PowerShell**
```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
```

### 3. Install Python dependencies

```bash
python -m pip install --upgrade pip
pip install -r requirements.txt
```

> PyTorch wheels can be platform-specific. If installation fails, install the appropriate CPU build from the official [PyTorch installation selector](https://pytorch.org/get-started/locally/), then install the remaining requirements.

### 4. Configure environment variables

```bash
cp .env.example .env
```

On Windows, use:
```powershell
Copy-Item .env.example .env
```

Open `.env` and set a unique `MAACS_SECRET_KEY` and a strong administrator password. Do not commit `.env` or production secrets to version control.

### 5. Build the frontend

```bash
cd frontend
npm install
npm run build
cd ..
```

### 6. Start the application

**macOS / Linux**
```bash
./start.sh
```

**Windows**
```bat
start.bat
```

The startup scripts create a virtual environment if needed, install Python requirements, build the frontend if its production bundle is missing, create `.env` from the example if needed, and launch the API.

Open:

- **Application:** http://localhost:8000
- **API documentation:** http://localhost:8000/docs
- **Alternative API docs:** http://localhost:8000/redoc

Stop the local server with `Ctrl + C`.

<details>
<summary><strong>Run frontend and backend separately (developer mode)</strong></summary>

Terminal 1 — backend:
```bash
uvicorn backend.app.main:app --reload --host 127.0.0.1 --port 8000
```

Terminal 2 — frontend:
```bash
cd frontend
npm install
npm run dev
```

Use the Vite URL printed in the terminal. Ensure the frontend API base URL and backend CORS origins are configured consistently for your local setup.
</details>

---

## 🐳 Run with Docker

Docker Compose starts PostgreSQL, Redis, the API, a Celery worker and the frontend/Nginx service.

```bash
cp .env.example .env
docker compose up --build
```

Open:

- **Web application:** http://localhost:8080
- **API documentation:** http://localhost:8080/docs (if proxied by the configured Nginx route)

Stop the stack:
```bash
docker compose down
```

Stop and remove persisted database volumes (destructive — deletes local database data):
```bash
docker compose down -v
```

### What each container does

| Service | Responsibility |
|---|---|
| `frontend` | Serves the built React application through Nginx |
| `api` | Handles HTTP requests, authentication and analysis-job creation |
| `db` | Stores users, patients, studies, scans, jobs and results |
| `redis` | Message broker and result backend for asynchronous jobs |
| `worker` | Executes analysis jobs using Celery |

**Security before deployment:** change the example database password, admin credentials and secret key; configure HTTPS, allowed origins, backups and access controls. The Compose defaults are for development, not production.

---

## 🧪 Training and model management

The repository includes scripts for dataset preparation, classifier training, segmentation training, abnormality-model training, hyperparameter tuning and evaluation.

### Check which models are available

```bash
python scripts/manage.py check-models
```

### Run the full training pipeline

First edit `configs/training.yaml` so each dataset path points to data available on your machine. Then:

```bash
python scripts/train_pipeline.py
```

### Run a quick wiring check

```bash
python scripts/train_pipeline.py --quick
```

This is a short pipeline check, **not** a meaningful full training run.

### Train selected components only

```bash
python scripts/train_pipeline.py --only plane_classifier brain_subplane
```

Other supported task names:

```text
head_hc
ventricular_lvw
abdomen_ac
abnormality_fusion
```

### Run one image through the AI pipeline

```bash
python scripts/manage.py analyze samples/head_transventricular.png \
  --ga 28 \
  --spacing 0.15 \
  --output analysis_output
```

The spacing and gestational age above are **illustrative inputs only**. Use values that are genuinely known for the scan. The command writes a JSON result and visual artefacts to the output directory.

### Model checkpoint reality check

The supplied project package contains:

- `model_weights/plane_classifier.pth`
- `model_weights/brain_subplane_classifier.pth`

The configuration also describes segmentation and fusion checkpoints, but those additional weight files are not included in this package. The corresponding modules provide fallback paths where implemented. Use `check-models` to inspect what is actually loadable in your installation.

---

## 🔌 API and useful commands

FastAPI exposes interactive API documentation at `/docs` when the server is running.

The backend is organised into route modules:

| Route module | Responsibility |
|---|---|
| `auth.py` | Login and authentication |
| `users.py` | User administration |
| `patients.py` | Patient records |
| `studies.py` | Study metadata and gestational age |
| `scans.py` | Scan upload, analysis status and results |
| `reports.py` | Review and report operations |
| `system.py` | System and model information |

Useful management commands:

```bash
# Initialise the database
python scripts/manage.py init-db

# Inspect installed models
python scripts/manage.py check-models

# Analyse a sample scan
python scripts/manage.py analyze samples/abdomen.png --output output

# Create or update a clinician account
python scripts/manage.py create-user \
  --email clinician@example.com \
  --password 'ReplaceWithAStrongPassword123!' \
  --name 'Demo Clinician' \
  --role clinician
```

Available roles in the management command are `admin`, `clinician` and `sonographer`. Exact endpoint permissions are enforced by the backend, not just by hiding frontend pages.

---

## 🗃️ Sample data

The project package includes small demonstration images in `samples/` and the separately supplied test archive contains examples such as:

- Abdomen images
- Head images and the three brain subplanes
- Other-plane examples
- A low-quality head image
- DICOM examples with pixel spacing
- `manifest.csv` describing the test examples

A separate dataset archive contains research data organised around FETAL_PLANES_DB, HC18, ACOUSLIC-AI and curated abnormality labels. Check each dataset's original licence, consent, usage terms and citation requirements before redistribution or use.

**Do not upload identifiable patient scans to a public repository or demo instance.** Use approved, de-identified data and follow institutional data-governance requirements.

---

## 📊 Reported results

The December 2026 capstone report records the following results for the evaluated build:

| Evaluation | Reported result |
|---|---:|
| Plane-classifier held-out test set | 2,482 images |
| Plane classification accuracy | **99.68%** |
| Macro F1 | **0.992** |
| Classification errors | 8 |
| Errors flagged by the selected MC Dropout threshold | 7 of 8 |
| Scans flagged for review at that threshold | 0.8% |
| Functional tests | 22 / 22 passed |
| Curated sample scans routed correctly | 13 / 13 |
| End-to-end analysis latency | Under 2 seconds per scan in the reported CPU test environment |

The report describes a CPU-only evaluation environment (2 virtual CPU cores and 7 GB RAM). Results are specific to the dataset, split, software version and test setup used in the report; they are not a guarantee of performance on a different hospital, scanner, population or acquisition protocol.

### Read the metrics carefully

- The 99.68% accuracy and 0.992 macro F1 refer to the **plane classifier**, not every module in the platform.
- The MC Dropout result describes the chosen evaluation threshold and test set.
- The subplane evaluation is described in the report as a distribution-level check, not a directly comparable held-out accuracy result.
- Segmentation and abnormality-risk evidence is more limited than the plane-classification evidence.

---

## ⚠️ Clinical safety & limitations

**MAACS is an academic research prototype and decision-support platform. It is not a validated medical device and must not be used as a standalone diagnostic system or to make treatment decisions.**

The project report explicitly identifies important limitations:

1. The supplied build does not include the trained HC, LVW and AC segmentation checkpoints; classical detectors are used as fallbacks where available.
2. LVW heuristic output is indicative and requires manual verification.
3. Abnormality risk is currently rule-based; labelled abnormal cases were not available for full validation of a learned diagnostic model.
4. Evaluation uses public, retrospective datasets and curated samples. Prospective, multi-site clinical validation is still required.
5. Measurements require trustworthy pixel spacing. Without calibration, values remain in pixels.
6. A heatmap, confidence score or low uncertainty does not prove that a prediction is clinically correct.

Before any clinical deployment, the system needs appropriate ethics approval, expert annotation, prospective validation, security review, clinical workflow testing and regulatory assessment. A qualified clinician must independently review the source images and all measurements.

---

## 🧯 Troubleshooting

<details>
<summary><strong>Application starts, but the frontend is missing</strong></summary>

Build the React app:
```bash
cd frontend
npm install
npm run build
cd ..
```
Then restart the backend. Check that `frontend/dist/index.html` exists.
</details>

<details>
<summary><strong>Model weights are missing</strong></summary>

Run:
```bash
python scripts/manage.py check-models
```
Only checkpoints present in `model_weights/` can be loaded. A YAML configuration entry is not itself a trained checkpoint.
</details>

<details>
<summary><strong>DICOM measurements show pixels instead of millimetres</strong></summary>

The file may not contain usable pixel-spacing metadata. Confirm the DICOM metadata or enter a verified calibration value through the supported workflow. Do not guess a spacing value.
</details>

<details>
<summary><strong>PostgreSQL or Redis connection fails</strong></summary>

For Docker, check:
```bash
docker compose ps
docker compose logs db
docker compose logs redis
docker compose logs api
docker compose logs worker
```
For local development, the default task backend is `thread`; the database can use the lightweight local configuration. Ensure `.env` matches the services you actually started.
</details>

<details>
<summary><strong>Python package installation fails</strong></summary>

Use a fresh virtual environment, upgrade pip, and install a PyTorch build compatible with your OS and CPU/GPU setup. Then rerun `pip install -r requirements.txt`.
</details>

---

## 👥 Team and acknowledgements

**Capstone project:** Maternal Assistive AI Care System (MAACS) for Automated Fetal Ultrasound Analysis  
**Department:** Computer Science and Engineering, Thapar Institute of Engineering & Technology  
**Project mentors:** Dr. Kapil Tomar and Dr. Sumit Kumar Varshney

**Team**
- Saksham Singh
- Akshat Bhatnagar
- Ananya
- Saumya Kumari
- Anshika Ahuja

The project builds on publicly available research datasets and established work in fetal ultrasound plane recognition, fetal biometry, uncertainty estimation and explainable AI. Please consult the final project report and the original dataset publications for full citations and licensing details.

---

<div align="center">

### 🌱 Built to assist — designed to keep clinicians in control.

**MAACS | Maternal Assistive AI Care System**

</div>
