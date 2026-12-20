# Checking the desktop verifiers with paired exports

[Per-task results](../evaluation/results/export_audit/export_audit.md) |
[All control and mutation scores](../evaluation/results/export_audit/export_pairs.csv)

Each probe submits files to a task's real evaluate function in a read-only
in-memory session. No desktop is started. Only the specified files are
present; missing unrelated files receive their usual zero credit. The control
minimum is the expected partial score for those files, not a task pass mark.
Some probes target only part of a file (for example, the QC sheet of the
ImageJ flagship workbook).

## Reproduce

Use the repository's Python environment with cua-bench. Run from the repository
root. Compare two trusted checkouts in separate Python processes so their
same-named runner modules cannot mix. Use the same harness for both.
Use an existing checkout or create a separate worktree for the base revision.

```sh
git worktree add --detach ../cua-base 96da9ad
python -X utf8 evaluation/audit_exports.py --root ../cua-base --out ../before.json
python -X utf8 evaluation/audit_exports.py --out ../after.json
python -X utf8 evaluation/report_export_audit.py ../before.json ../after.json --out ../paired-report
python -X utf8 -m pytest -q tasks runners evaluation/test_export_audit.py
```

The comparison in this PR uses base `96da9ad` and a local integration of
[#4](https://github.com/scalingx666-ai/LifeScience-Med-CUABench/pull/4) and
[#5](https://github.com/scalingx666-ai/LifeScience-Med-CUABench/pull/5).
Neither fix is included in this evaluation-only PR. To reproduce that comparison
before both fixes land, run the following from this repository instead of using
the current checkout for the after snapshot:

```sh
git fetch origin refs/pull/4/head refs/pull/5/head
git worktree add --detach ../cua-combined a6f56da
git -C ../cua-combined merge --no-edit a771dd0
python -X utf8 evaluation/audit_exports.py --root ../cua-combined --out ../after.json
python -X utf8 evaluation/report_export_audit.py ../before.json ../after.json --out ../paired-report
```

The audit evaluates the current checkout when --root is omitted.
The report script only reads the historical benchmark; it does not re-score
or overwrite the original agent runs.

## What is covered

- IGV: session XML, partial and complete coverage of the half-open first
  region, the documented and legacy filenames, and malformed or repeated
  variant and region records. The documented path takes precedence.
- PyMOL: counts, extraneous and repeated residue keys, missing rows,
  non-numeric and incorrect distances. The pocket identity and distance
  terms now use the larger of expected and submitted row counts. Each key
  may receive credit only once and ambiguous matches are excluded.
- QuPath: deterministic pseudo-cells preserve the reference class counts
  and means. Injecting 100 excluded rows tests sample membership separately
  from per-case accuracy. This is not a reconstruction of individual cells.
- ImageJ/Fiji: per-field or per-ROI summaries, duplicate keys in both
  orders, QC coverage, and an ODT table and conclusion contradicting the
  companion CSV. The last test measures sensitivity to changed numbers,
  not understanding of natural-language claims.
- GIMP: normalization in the summary workbook. This does not test layer
  geometry or pixel fidelity.

A missing file and corrupt bytes are tested for each single-file probe.
The 31 controls and 149 mutations are deterministic regressions chosen after
inspecting the checkers. Report precision is limited by the verifiers' own
rounding. A small penalty can still leave a high reward. In particular, the
flagship QuPath contamination penalty is only 0.005. Evaluate changes to
component weights separately from these checks.

## Additional Oracle checks before release

Replay affected tasks on the strict desktop image to check real application
exports. Existing Oracle receipts predate these changes. In particular, confirm
IGV's saved interval and the QC labels in the native QuPath workbook.

Cached ODS values are not a recalculation test. On the base revision, the
following references merit separate Calc replay. These examples follow from
the generated formula strings and reference inputs, not a live Calc run:

| Builder | Cell | Formula check |
|---|---|---|
| video_igv_family.py, region | Regions.G2 | The average of C3 alone is 36659404 (the second region end), not the first mean AF of 0.015. |
| video_qupath_family.py | Cases.D2 | COUNTA of A2 alone is 1, not the 191 cells of Case01. |
| video_imagej_family.py, count | Summary.D2 | Rounding B2 yields the object count 24, not circularity 0.9703. |
| video_pymol_family.py | Summary.B2 and Pocket.D2 | VALUE(B2) and ROUND(D2,3) refer to the cells containing them. |

To reproduce, open each Oracle workbook in Calc, capture the displayed values,
force a hard recalculation, then compare the same cells with the independent
CSV. Keep this separate from testing agent exports: these issues affect the
reference builders and are not measured by the paired mutation rates.
