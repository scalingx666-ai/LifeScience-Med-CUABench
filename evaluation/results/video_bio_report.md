# LifeScience-Med CUABench 1.0 (Initial Release) — Report

### Can Frontier CUA Agents Complete Complex Life-Science Tasks?

- **Tasks:** 20 (18 new video-derived + 2 flagship), 9 Bilibili tutorials, 20 segments, 60 evidence keyframes.
- **Strict GUI-only:** image `lifesci-gui:1.6` removes terminals, terminal shortcuts and run dialogs; a per-task terminal-process watcher zeroes violating runs.
- **Oracle:** 20/20 reward=1.0; 125 offline tests passing.
- **Agent benchmark:** 20/20 evaluated, mean reward 0.0865, median 0.0000, full pass 0/20, 5 non-zero tasks (max 0.591); 0 tasks pending.
- **Paper:** `docs/video_paper/main.tex` + `docs/video_paper/main.pdf`
- **Videos:** `evaluation/videos/video_bio_benchmark_overview_h264.mp4`; timelapses `evaluation/videos/timelapse_*_h264.mp4`
- **Chart:** `evaluation/results/video_bio_benchmark_scores.png`
- **Hugging Face:** https://huggingface.co/datasets/scalingX/LifeScience-Med-CUABench

## Oracle results

| Task | run_id | reward | seconds |
|---|---|---|---|
| imagej-fluor-batch-report | bf3cd056 | 1.0 | 47.0 |
| qupath-ihc-full-workflow | b6860b64 | 1.0 | 47.6 |
| video-imagej-cell-count | d712d766 | 1.0 | 20.0 |
| video-imagej-intensity-area | 1ef1f3f2 | 1.0 | 21.2 |
| video-imagej-roi-intensity | 31e94fe1 | 1.0 | 21.2 |
| video-fiji-batch-threshold | 1bf348b9 | 1.0 | 21.0 |
| video-imagej-scale-density | dfec49c8 | 1.0 | 20.8 |
| video-imagej-channel-ratio | 83a1090b | 1.0 | 20.7 |
| video-imagej-colony-confluence | 14f418db | 1.0 | 20.4 |
| video-igv-chr22-review | 29108eff | 1.0 | 81.8 |
| video-igv-lead-locus | f5a9185b | 1.0 | 80.5 |
| video-igv-region-summary | 85737b22 | 1.0 | 80.8 |
| video-igv-multi-locus-panel | 821a8c31 | 1.0 | 82.8 |
| video-qupath-single-case | 8e32dc70 | 1.0 | 28.3 |
| video-qupath-two-case | 7f2e918b | 1.0 | 30.8 |
| video-qupath-qc-exclusion | e7097021 | 1.0 | 30.8 |
| video-pymol-clean-1eve | 7dda5b63 | 1.0 | 23.2 |
| video-pymol-pocket-1eve | 11188dbe | 1.0 | 22.9 |
| video-pymol-pocket-1p5e | cc3af988 | 1.0 | 22.4 |
| video-gimp-fluorescence-panel | e0f2fb7c | 1.0 | 20.1 |

## Strict GUI-only agent benchmark

| Task | state | status | reward | seconds | steps | failure |
|---|---|---|---|---|---|---|
| imagej-fluor-batch-report | evaluated | failed | 0.0 | 10993.9 | 203 | TIME_LIMIT_EXCEEDED |
| qupath-ihc-full-workflow | evaluated | failed | 0.0 | 10941.1 | 209 | TIME_LIMIT_EXCEEDED |
| video-imagej-cell-count | evaluated | failed | 0.0 | 11232.6 | 109 | TIME_LIMIT_EXCEEDED |
| video-imagej-intensity-area | evaluated | failed | 0.0 | 11253.0 | 1497 | TIME_LIMIT_EXCEEDED |
| video-imagej-roi-intensity | evaluated | failed | 0.0 | 11347.8 | 1506 | TIME_LIMIT_EXCEEDED |
| video-fiji-batch-threshold | evaluated | failed | 0.0 | 10941.1 | 205 | TIME_LIMIT_EXCEEDED |
| video-imagej-scale-density | evaluated | failed | 0.0 | 11126.2 | 2208 | TIME_LIMIT_EXCEEDED |
| video-imagej-channel-ratio | evaluated | failed | 0.0 | 11123.7 | 1524 | TIME_LIMIT_EXCEEDED |
| video-imagej-colony-confluence | evaluated | failed | 0.0 | 11322.1 | 2193 | TIME_LIMIT_EXCEEDED |
| video-igv-chr22-review | evaluated | failed | 0.0 | 10916.3 | 205 | TIME_LIMIT_EXCEEDED |
| video-igv-lead-locus | evaluated | failed | 0.0 | 10941.1 | 207 | TIME_LIMIT_EXCEEDED |
| video-igv-region-summary | evaluated | failed | 0.0 | 11184.9 | 1476 | TIME_LIMIT_EXCEEDED |
| video-igv-multi-locus-panel | evaluated | failed | 0.0 | 10916.3 | 209 | TIME_LIMIT_EXCEEDED |
| video-qupath-single-case | evaluated | failed | 0.163 | 11141.0 | 3763 | TIME_LIMIT_EXCEEDED |
| video-qupath-two-case | evaluated | failed | 0.124 | 11132.4 | 3604 | TIME_LIMIT_EXCEEDED |
| video-qupath-qc-exclusion | evaluated | failed | 0.0 | 10951.0 | 1495 | TIME_LIMIT_EXCEEDED |
| video-pymol-clean-1eve | evaluated | failed | 0.591 | 11350.9 | 1482 | TIME_LIMIT_EXCEEDED |
| video-pymol-pocket-1eve | evaluated | failed | 0.426 | 11129.6 | 2086 | TIME_LIMIT_EXCEEDED |
| video-pymol-pocket-1p5e | evaluated | failed | 0.426 | 11123.7 | 1496 | TIME_LIMIT_EXCEEDED |
| video-gimp-fluorescence-panel | evaluated | failed | 0.0 | 10899.3 | 209 | TIME_LIMIT_EXCEEDED |
