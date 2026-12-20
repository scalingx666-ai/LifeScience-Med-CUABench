# Paired export audit

Before: 96da9adf684a6920c1a60041d20e19b8750b1e70. After: merge of a6f56dad83b819a2e95dddf1aacc6a212a61be3f and a771dd001d8025c9ad3988ad2a4bdb2bc39bd550.

These are synthetic component checks, not full task pass rates. A miss means that an invalid export scored at least as high as its matched control. Any reduction counts as detection; it does not guarantee adequate penalties. A control is rejected below its rubric minimum. Exceptions are reported separately. Mutations of rejected or failed controls are unscorable. Unchanged counts are printed once. See export_pairs.csv for individual outcomes. The Missed invalid column uses the matched, scorable subset for both versions.

On the matched, scorable subset, misses changed from 30/140 (21.4%) to 0/140 (0.0%). The suite includes known regression cases and is not a random sample of agent submissions.

Of 31 controls scored by both versions, 0 lost credit and 1 gained credit. Among detected mutations after the change, the minimum score reduction was 0.005 and the median was 0.060.

| Task | Missed invalid (matched) | Rejected controls | Errors | Unscorable |
|---|---|---|---|---|
| imagej-fluor-batch-report | 1/4 (25.0%) → 0/4 (0.0%) | 0/1 (0.0%) | 0/5 (0.0%) | 0 |
| qupath-ihc-full-workflow | 1/6 (16.7%) → 0/6 (0.0%) | 0/1 (0.0%) | 0/7 (0.0%) | 0 |
| video-fiji-batch-threshold | 2/9 (22.2%) → 0/9 (0.0%) | 0/2 (0.0%) | 0/11 (0.0%) | 0 |
| video-gimp-fluorescence-panel | 0/3 (0.0%) | 0/1 (0.0%) | 0/4 (0.0%) | 0 |
| video-igv-chr22-review | 0/3 (0.0%) | 0/1 (0.0%) | 0/4 (0.0%) | 0 |
| video-igv-lead-locus | 1/7 (14.3%) → 0/7 (0.0%) | 0/2 (0.0%) | 1/10 (10.0%) → 0/10 (0.0%) | 0 |
| video-igv-multi-locus-panel | 0/6 (0.0%) | 0/2 (0.0%) | 0/8 (0.0%) | 0 |
| video-igv-region-summary | 3/9 (33.3%) → 0/9 (0.0%) | 1/3 (33.3%) → 0/3 (0.0%) | 1/18 (5.6%) → 0/18 (0.0%) | 5 → 0 |
| video-imagej-cell-count | 2/9 (22.2%) → 0/9 (0.0%) | 0/2 (0.0%) | 0/11 (0.0%) | 0 |
| video-imagej-channel-ratio | 2/9 (22.2%) → 0/9 (0.0%) | 0/2 (0.0%) | 0/11 (0.0%) | 0 |
| video-imagej-colony-confluence | 2/9 (22.2%) → 0/9 (0.0%) | 0/2 (0.0%) | 0/11 (0.0%) | 0 |
| video-imagej-intensity-area | 2/9 (22.2%) → 0/9 (0.0%) | 0/2 (0.0%) | 0/11 (0.0%) | 0 |
| video-imagej-roi-intensity | 2/9 (22.2%) → 0/9 (0.0%) | 0/2 (0.0%) | 0/11 (0.0%) | 0 |
| video-imagej-scale-density | 2/9 (22.2%) → 0/9 (0.0%) | 0/2 (0.0%) | 0/11 (0.0%) | 0 |
| video-pymol-clean-1eve | 1/5 (20.0%) → 0/5 (0.0%) | 0/1 (0.0%) | 0/6 (0.0%) | 0 |
| video-pymol-pocket-1eve | 3/8 (37.5%) → 0/8 (0.0%) | 0/1 (0.0%) | 1/10 (10.0%) → 0/10 (0.0%) | 0 |
| video-pymol-pocket-1p5e | 3/8 (37.5%) → 0/8 (0.0%) | 0/1 (0.0%) | 1/10 (10.0%) → 0/10 (0.0%) | 0 |
| video-qupath-qc-exclusion | 1/6 (16.7%) → 0/6 (0.0%) | 0/1 (0.0%) | 0/7 (0.0%) | 0 |
| video-qupath-single-case | 1/6 (16.7%) → 0/6 (0.0%) | 0/1 (0.0%) | 0/7 (0.0%) | 0 |
| video-qupath-two-case | 1/6 (16.7%) → 0/6 (0.0%) | 0/1 (0.0%) | 0/7 (0.0%) | 0 |
| All | 30/140 (21.4%) → 0/140 (0.0%) | 1/31 (3.2%) → 0/31 (0.0%) | 4/180 (2.2%) → 0/180 (0.0%) | 5 → 0 |

## Published run diagnostics

20/20 runs ended at the time limit. Per-task budgets (seconds): [10800]. Elapsed time: 10899.3 to 11350.9 seconds. Steps: 109 to 3763, median 1488.5. Observed steps/min: 0.58 to 20.27 (34.8x spread).

| Task | Seconds | Steps | Steps/min | Original reward |
|---|---:|---:|---:|---:|
| video-imagej-cell-count | 11232.6 | 109 | 0.58 | 0.000 |
| imagej-fluor-batch-report | 10993.9 | 203 | 1.11 | 0.000 |
| video-fiji-batch-threshold | 10941.1 | 205 | 1.12 | 0.000 |
| video-igv-chr22-review | 10916.3 | 205 | 1.13 | 0.000 |
| video-igv-lead-locus | 10941.1 | 207 | 1.14 | 0.000 |
| qupath-ihc-full-workflow | 10941.1 | 209 | 1.15 | 0.000 |
| video-igv-multi-locus-panel | 10916.3 | 209 | 1.15 | 0.000 |
| video-gimp-fluorescence-panel | 10899.3 | 209 | 1.15 | 0.000 |
| video-igv-region-summary | 11184.9 | 1476 | 7.92 | 0.000 |
| video-pymol-clean-1eve | 11350.9 | 1482 | 7.83 | 0.591 |
| video-qupath-qc-exclusion | 10951.0 | 1495 | 8.19 | 0.000 |
| video-pymol-pocket-1p5e | 11123.7 | 1496 | 8.07 | 0.426 |
| video-imagej-intensity-area | 11253.0 | 1497 | 7.98 | 0.000 |
| video-imagej-roi-intensity | 11347.8 | 1506 | 7.96 | 0.000 |
| video-imagej-channel-ratio | 11123.7 | 1524 | 8.22 | 0.000 |
| video-pymol-pocket-1eve | 11129.6 | 2086 | 11.25 | 0.426 |
| video-imagej-colony-confluence | 11322.1 | 2193 | 11.62 | 0.000 |
| video-imagej-scale-density | 11126.2 | 2208 | 11.91 | 0.000 |
| video-qupath-two-case | 11132.4 | 3604 | 19.42 | 0.124 |
| video-qupath-single-case | 11141.0 | 3763 | 20.27 | 0.163 |

Elapsed time includes overhead. A step is not a unit of model compute. All runs used the same budget and only final scores are available. Differences in task, software, latency and concurrency prevent attributing scores to the budget or estimating a shorter-budget score. For a prospective comparison, preserve the original three-hour cap and capture read-only artifact snapshots at 30, 60, 120 and 180 minutes. Score each snapshot separately and log the number of actions, model wait and GUI wait. Record missing snapshots separately from zero rewards. Compare paired changes within task over repeated runs at fixed concurrency.
