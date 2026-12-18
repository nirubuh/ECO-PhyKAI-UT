# Download list for the pretrained time-series planners (step 2), for approval

Updated 2026-11-24 (version 3: newest Apache-2.0 models that run in our existing `.venv`, Python 3.14).
**Nothing has been downloaded or installed.**
- Sizes are exact. They were read on 2026-11-24 from the Hugging Face file listings and PyPI.
- The package list comes from `pip install --dry-run` (package metadata only).

## Final models (all Apache-2.0: free for research and deployment)

| Model | Repository (official) | Released | Parameters | Calendar input | Runs with |
|---|---|---|---|---|---|
| **Chronos-2** | `amazon/chronos-2` | 2025-10 | 120M | yes: past + known-future covariates | `chronos-forecasting` 2.3.2 |
| **Chronos-2-small** | `autogluon/chronos-2-small` (AutoGluon = Amazon's own team; the Chronos-2 card points to it) | 2025-12 (newest Chronos) | 28M | yes, same as Chronos-2 | `chronos-forecasting` 2.3.2 |
| **TimesFM 2.5** (transformers version) | `google/timesfm-2.5-200m-transformers` | 2026-02 (Google's conversion of the Sep 2025 weights; parity with the original checked by Google) | 200M | limited | `transformers` 5.24.0: `timesfm2_5` is included in that release (checked in its source tree) |

**Why these:**
- **Chronos-2-small** replaces TTM and Chronos-Bolt-Tiny. It is the small, Pi-friendly model of the newest family and keeps the closure-block input. It needs no extra package or Python version.
- **TimesFM 2.5 transformers version:** it runs in the same library that Chronos already needs, so the separate `timesfm` package is no longer needed.
- **Calendar rule unchanged:** the Chronos models get only the confirmed closure blocks as known-future input (the same information as C2 / LR_cal). They are zero-shot, so they are not fitted to our few holidays.

**Dropped:**
- Timestral, all sizes: $20M revenue clause.
- TimesFM 3.0, Moirai-2.0: non-commercial.
- TiRex: own license.
- IBM TTM: needs Python < 3.14 and torch < 2.12.
- Chronos-Bolt: older, no calendar input.

## Part A: Python packages into `C:\InternshipUT\.venv` (code that will run; needs explicit approval)
35 new packages, **163.6 MB** in total. Packages already installed (numpy, pandas, packaging, jinja2, …) are not downloaded again.

| Package | Version | Size | Why |
|---|---|---|---|
| torch (CPU build, `cp314-win_amd64`) | 2.15.0 | 126.74 MB | runs all three models |
| transformers | 5.24.0 | 13.55 MB | Chronos-2 dependency and TimesFM 2.5 itself |
| sympy | 1.14.0 | 6.30 MB | torch dependency |
| hf-xet | 1.8.0 | 3.91 MB | Hugging Face download helper |
| tokenizers | 0.23.3 | 2.87 MB | transformers dependency |
| pydantic_core | 2.50.5 | 2.28 MB | typer → pydantic (transformers command line) |
| networkx | 3.7 | 2.14 MB | torch dependency |
| setuptools, huggingface_hub, mpmath, pydantic, accelerate, safetensors, rich, regex, filelock, fsspec, PyYAML, anyio, click, typer, markdown-it-py, httpx2, httpcore2, chronos-forecasting, tqdm, einops, idna, h11, truststore, annotated-types, annotated-doc, mdurl, shellingham, typing-inspection | | 5.8 MB together (each 0.01–0.88 MB) | dependencies, and `chronos-forecasting` 2.3.2 itself (0.08 MB, Amazon, Apache-2.0) |

**Install command** (run in a terminal tab, shown first):
`.\.venv\Scripts\python.exe -m pip install torch==2.15.0 chronos-forecasting==2.3.2 transformers==5.24.0`

## Part B: model weights (`.safetensors` = tensors only, no code; config = JSON)
Only these files are downloaded; README and images are skipped.

| Model | Files | Size | Saved to |
|---|---|---|---|
| Chronos-2 | `model.safetensors`, `config.json` | **477.9 MB** + 1 kB | `models\chronos-2\` |
| Chronos-2-small | `model.safetensors`, `config.json` | **111.7 MB** + 1 kB | `models\chronos-2-small\` |
| TimesFM 2.5 (transformers) | `model.safetensors`, `config.json` | **925.2 MB** + 1 kB | `models\timesfm-2.5-200m-transformers\` |

**Weights subtotal:** 1,514.8 MB.

## Total
**About 1.68 GB**: 163.6 MB packages + 1,514.8 MB weights. Disk use after installing is larger, because packages are unpacked; torch takes about 0.5 GB.

## Use (unchanged design)
- **Input:** each room's hourly occupancy before the planning Monday (full-year history). The Chronos models also get the confirmed closure blocks as a known-future input, and nothing else from the calendar.
- **Output:** 168 hourly quantile forecasts, turned into the same weekly plan (heat or setback per day, plus an arrival hour). They are scored and simulated like s12, on the same days, with main and flagged rooms reported apart.
- **Pi:**
  - Laptop CPU time is measured and reported. The Pi estimate is labelled as an estimate, and the Pi stays off.
  - Rough Pi 5 estimate for a weekly plan of 79 rooms: Chronos-2-small well under a minute, Chronos-2 about 2–5 min, TimesFM 2.5 about 3–7 min.
