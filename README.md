# LifeScience-Med CUABench 1.0 (Initial Release)

### Can Frontier CUA Agents Complete Complex Life-Science Tasks?

![Oracle](https://img.shields.io/badge/Oracle-20%2F20%20reward%3D1.0-brightgreen)
![Strict GUI-only](https://img.shields.io/badge/strict-GUI--only%20image%201.6-blue)
![Tasks](https://img.shields.io/badge/tasks-20-6f42c1)
![Offline tests](https://img.shields.io/badge/offline%20tests-125%20passing-success)
![Paper](https://img.shields.io/badge/paper-LaTeX%20%2B%20PDF-orange)

**LifeScience-Med CUABench 1.0** is an initial-release benchmark of **20 strict GUI-only native
computer-use-agent (CUA) tasks** for life-science and medical desktop workflows, built on
[trycua/cua](https://github.com/trycua/cua)'s `cua-bench` runtime. Tasks are derived from
**9 public Bilibili life-science software tutorials** through a manifest-driven video-to-task
pipeline (20 time-indexed segments, 60 evidence keyframes, deterministic synthetic/open assets).

The benchmark asks a concrete research question: **can today's frontier CUA agents complete
complex, multi-application life-science tasks end-to-end when they must operate through the
graphical interface alone?** Existing scientific CUA evaluations often check only final files,
allowing terminal or scripting shortcuts that conflate coding ability with GUI competence.
LifeScience-Med CUABench seals the graphical interface and audits compliance, separating
artifact plausibility from genuine GUI capability.

![Pipeline](docs/video_paper/figures/pipeline_figure.png)
![Portfolio](docs/video_paper/figures/portfolio_figure.png)

## Highlights

- **20 native tasks**: 18 new video-derived packages in `tasks/video-bio/` plus 2 flagship
  multi-application tasks in `tasks/gui-flagship/`, covering ImageJ/Fiji, IGV, QuPath 0.6.0,
  PyMOL, GIMP 2.10 and LibreOffice Calc/Writer.
- **Strict GUI-only environment**: image `localhost:5000/lifesci-gui:1.6` removes terminal
  emulators, terminal desktop entries, terminal/run-dialog shortcuts and terminal dock launchers;
  every task setup starts a process watcher that forces reward 0 if a terminal process appears.
- **GUI-ready inputs**: pure-script VCF/PDB statistics are replaced by pre-parsed GUI reference
  tables (`variant_table.csv`, `loci_targets.csv`, `sample_stats.csv`,
  `structure_stats_1eve.csv`, `pocket_residues_*.csv`), keeping work inside visible
  applications and Calc/Writer.
- **Privileged native-state checkers**: ImageJ Results CSV/ROI zip, IGV session XML/snapshot,
  QuPath project/measurement CSV/GeoJSON, PyMOL PDB/PSE/PNG, GIMP XCF layers, ODS formulas/charts,
  ODT tables/figures; no LLM-as-sole-judge.
- **Real-sandbox Oracle 20/20 reward = 1.0** on `lifesci-gui:1.6`; 125 offline tests passing.
- **Final answer:** all **20/20 tasks evaluated** under the strict GUI-only image with a 3-hour wall-clock cap: **mean reward 0.086**, median 0.000, **0/20 full passes**, and **5 tasks earning non-zero partial credit** (video-pymol-clean-1eve 0.591, video-pymol-pocket-1eve 0.426, video-pymol-pocket-1p5e 0.426, video-qupath-single-case 0.163, video-qupath-two-case 0.124; maximum 0.591). Evaluated runs stayed inside visible GUI applications with zero terminal violations and used a median of 1488 model steps (range 109–3763); partial progress appears on a few tasks, while end-to-end completion remains out of reach.

## Results

![Strict GUI-only benchmark results](evaluation/results/video_bio_benchmark_scores.png)

![Strict GUI-only evaluated tasks montage](evaluation/results/completed_gui_only_tasks_montage.png)

- **Real-sandbox Oracle:** 20/20 reward = 1.0 in fresh local
  `runc` containers on `lifesci-gui:1.6` (`evaluation/results/video_bio_oracle.json`).
- **Agent protocol:** `cua-agent` + `openai/deepseek-v4-1-flash-1214-261214`,
  3-hour wall-clock cap per task, unlimited steps (`--max-steps 1000000`), up to 12-way
  concurrency.
- **Result:** 20/20 evaluated (mean 0.086, median 0.000,
  full-pass 0/20, 5 non-zero tasks, max 0.591); no tasks pending. Details: `evaluation/results/video_bio_benchmark.json` and
  `evaluation/results/video_bio_report.md`.

## Release artifacts

| Artifact | Location |
|---|---|
| LaTeX paper source / PDF | `docs/video_paper/main.tex` / `docs/video_paper/main.pdf` |
| Benchmark overview video (H.264, 1080p) | `evaluation/videos/video_bio_benchmark_overview_h264.mp4` |
| Tiny GUI-only timelapses (~78–174 KB) | `evaluation/videos/timelapse_*_h264.mp4` |
| Figures | `docs/video_paper/figures/` |
| Score chart | `evaluation/results/video_bio_benchmark_scores.png` |
| Provenance manifests | `manifests/segments.jsonl`, `manifests/task_candidates.jsonl`, `manifests/video_pipeline_stats.json` |
| Evidence keyframes | `evaluation/video_frames/` |
| Hugging Face dataset mirror | https://huggingface.co/datasets/scalingX/LifeScience-Med-CUABench |
| GitHub repository | https://github.com/scalingx666-ai/LifeScience-Med-CUABench |

Source videos are used only locally for workflow analysis and provenance and are **not
redistributed**; task inputs are deterministic synthetic or open assets.

### Video-pool 500-task expansion

`tasks/video-pool/{easy,medium,hard}/` adds **500 unique-video CUA tasks** grounded in
real scientific GUI tutorial videos (440 Bilibili + 60 YouTube; easy 166 / medium 168 /
hard 166, 16 software categories). Every task references its own source video, evidence
timestamps and OCR/description excerpt in `reference/expected.json`; raw videos are
deleted after evidence extraction and never committed.

- Authored specs: `manifests/video_pool/tasks.jsonl` (500 lines, one per video)
- Compiled manifest: `manifests/video_pool/compiled_tasks.jsonl`
- Evidence JSON: `evidence/video_pool/<video_id>.json` (419 frame-OCR, 77 Bilibili
  metadata/description, 4 YouTube metadata tasks among the selected 500)
- Pipeline and reproduction commands: `docs/video_pool_scaling.md`
- Tests: `.venv/bin/pytest -q tasks/video-pool evaluation/test_video_pool_export.py`

## Tasks

| Task | Source BVID | Oracle | Agent reward |
|---|---|---:|---:|
| `video-imagej-cell-count` | BV1W6CEY6E7q | 1.0 | 0.000 |
| `video-imagej-intensity-area` | BV1Xi4y1e77Z | 1.0 | 0.000 |
| `video-imagej-roi-intensity` | BV1uNZDBNEkB | 1.0 | 0.000 |
| `video-fiji-batch-threshold` | BV1ok4y1m7Ca | 1.0 | 0.000 |
| `video-imagej-scale-density` | BV1ok4y1m7Ca | 1.0 | 0.000 |
| `video-imagej-channel-ratio` | BV1Xi4y1e77Z | 1.0 | 0.000 |
| `video-imagej-colony-confluence` | BV1ok4y1m7Ca | 1.0 | 0.000 |
| `video-igv-lead-locus` | BV1RF411E7KM | 1.0 | 0.000 |
| `video-igv-region-summary` | BV1WMsBzZEXT | 1.0 | 0.000 |
| `video-igv-multi-locus-panel` | BV16J411s7Gf | 1.0 | 0.000 |
| `video-qupath-single-case` | BV1z9JGzYEMd | 1.0 | 0.163 |
| `video-qupath-two-case` | BV1z9JGzYEMd | 1.0 | 0.124 |
| `video-qupath-qc-exclusion` | BV1z9JGzYEMd | 1.0 | 0.000 |
| `video-pymol-clean-1eve` | BV1JPV7e3EUu | 1.0 | 0.591 |
| `video-pymol-pocket-1eve` | BV1JPV7e3EUu | 1.0 | 0.426 |
| `video-pymol-pocket-1p5e` | BV1JPV7e3EUu | 1.0 | 0.426 |
| `video-gimp-fluorescence-panel` | BV1uNZDBNEkB | 1.0 | 0.000 |
| `video-igv-chr22-review` | BV1RF411E7KM | 1.0 | 0.000 |
| `imagej-fluor-batch-report` | BV1ok4y1m7Ca | 1.0 | 0.000 |
| `qupath-ihc-full-workflow` | BV1z9JGzYEMd | 1.0 | 0.000 |

## Repository layout

````
tasks/video-bio/              18 new video-derived strict GUI-only tasks
tasks/gui-flagship/           2 flagship multi-application tasks
runners/                      shared native checkers, GUI-only guard, task-family Oracles
manifests/                    video/segment/task-candidate provenance JSONL + pipeline stats
docs/video_paper/             LaTeX source, PDF and release figures
docs/video_pipeline_*.md      PALLA-style video pipeline architecture and survey
evaluation/                   benchmark/oracle scripts, results, videos, video frames
images/lifesci-gui/           image build files including the strict GUI-only 1.6 layer
````

## Quickstart

```bash
.venv/bin/pytest -q tasks/video-bio tasks/gui-flagship
.venv/bin/python evaluation/run_video_bio_oracle.py
.venv/bin/python evaluation/run_video_bio_benchmark.py --budget 10800 --workers 12
.venv/bin/python evaluation/build_release_figures.py
.venv/bin/python evaluation/build_video_paper.py
```

Run a single task in a real sandbox:

```bash
.venv/bin/cb run tasks/video-bio/video-imagej-cell-count --runtime runc
```

### Desktop image on other runner hosts

Task loading defaults to `localhost:5000/lifesci-gui:1.6`. Hosts with a different accessible registry can set `LIFESCI_DESKTOP_IMAGE` before invoking `cb` or the evaluation runners:

```bash
LIFESCI_DESKTOP_IMAGE=registry.example.org/team/lifesci-gui:1.6 \
  .venv/bin/cb run tasks/video-bio/video-imagej-cell-count --runtime runc
```

Use a trusted mirror of the strict 1.6 image, preferably pinned with `@sha256:<digest>`. This option selects the image reference only; it does not build the image, change the GUI-only checks, or certify a different image as compatible.

## Version

**LifeScience-Med CUABench 1.0 (Initial Release)** — December 2026.
