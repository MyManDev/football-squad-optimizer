# Crowd paper package

The manuscript "What Does the Fantasy Crowd Add to an Exact Squad Planner?" and its supplement.
Every number in both is read by one script from four records and from the protocol's two
receipts; the script also checks each stated summary against the per-fold rows it summarizes,
recomputes the registered reading by the protocol's rule, recomputes every derived interval
with the study's own bootstrap, and checks the directional claims the prose makes, such as
which side of zero each interval lies on at every seed.

| Item | Value |
| --- | --- |
| Protocol | `docs/research/crowd_transfer_prereg.md`, pushed before the GW15 deadline, with Amendment 1 and both receipts (#1650) |
| Records | the development reading `docs/research/crowd_transfer_development.json` (#1652), the dry run `docs/research/crowd_transfer_dry_run.json` (#1650), which scores no decision, the earlier two-by-two `docs/research/crowd_gap_two_by_two.json` (#1648) and the component evaluation `docs/phase_c_component_evaluation.json`; each research record has its row in the [measurements index](../measurements_index.md) once its pull request is merged |
| Requirements | Python 3.11 or later, standard library only, for step 1; a TeX distribution with `pdflatex`, `pgfplots` 1.18 with its `groupplots` library, `natbib`, `booktabs`, `caption` and `setspace` for steps 2 and 3 |
| Outputs in git | none; everything is written under `artifacts/paper_crowd/` (git-ignored) |
| Pending | the 2026-27 column of Table 3, the prospective section's reading and `\seasonReading` in `crowd_planner_paper.tex`, which the abstract and the conclusion print; all wait for the single reading after GW38 |

## Commands From a Clean Clone

| Step | Command | Prints or writes |
| --- | --- | --- |
| 1 | `python -m scripts.paper_crowd_tables` | `357 of 357 checks pass; wrote` and the output folder |
| 2 | `cd docs/paper_crowd && pdflatex -output-directory ../../artifacts/paper_crowd crowd_planner_paper.tex`, run three times | the 22-page manuscript in `artifacts/paper_crowd/` |
| 3 | `cd docs/paper_crowd && pdflatex -output-directory ../../artifacts/paper_crowd supplement.tex`, run three times | the 5-page supplement in `artifacts/paper_crowd/` |
| Tests | `python -m pytest tests/unit/test_paper_crowd_tables.py` | |

Step 1 exits 1 when a check fails, and then writes only `checks.txt`. Until #1648 is merged, the
two-by-two record is not on this branch: take it from that pull request's branch and pass its
path with `--two-by-two`.

## Files

| File | Holds |
| --- | --- |
| `crowd_planner_paper.tex` | the preamble, the data availability statement and the order of the parts |
| `abstract.tex` | the abstract |
| `front.tex` | introduction, related work, the game, the data and the methods |
| `results.tex` | the development results, the season test, the discussion and the conclusion |
| `supplement.tex` | the planner's formulation, the component forecast, the protocol of the season test, power, seeds, circular blocks and the seasons |
| `references.tex` | the reference list |

## What Step 1 Writes

| Output | Read by |
| --- | --- |
| `table1.tex` (the swap), `table2.tex` (selection optimism), `table3.tex` (the transfer test) | the main text's tables, read inside each tabular |
| `tableS1.tex` to `tableS4.tex` | the supplement's tables: the dry run, the seeds, circular blocks and the seasons |
| `figure1.csv` | Figure 1, drawn by `pgfplots` |
| `numbers.tex` | one macro for each number the prose quotes |
| `provenance.csv` | nothing; it names the record and key behind each macro and table cell |
| `checks.txt` | nothing; one line per check, stated value against recomputed value |

## Inputs

| Record | SHA-256 of the file with LF line endings |
| --- | --- |
| `docs/research/crowd_transfer_development.json` | `4b61df4335ecaf1df5d13f746245f2a66246972e475dc99878773051205828fa` |
| `docs/research/crowd_transfer_dry_run.json` | `75604d107ad6c4c7f2e04d4726775c23be9f2b4e50c284ac1c9661024bc72480` |
| `docs/research/crowd_gap_two_by_two.json` | `a7e470646656c0839ee58dac4b2b89632e424cc954c2d0a44cfb7c7b19f80408` |
| `docs/phase_c_component_evaluation.json` | `8e5250c0f1259bd824eea37621ca8a7abd6a5a6001fdfc5b698c7d0560f3e079` |
| `docs/research/crowd_transfer_prereg.md`, its two receipts | `edfeccec78cf75cbafd86dd9df558f9adb3050103940df9a811dc26797222e0e` |

## Facts the Prose Takes From the History

A few dates in the data section come from no record, so they are listed here with their source.

| Prose | Source |
| --- | --- |
| The code that produced the component forecasts dates from 3 September 2026 | the evaluation names producer commit `a43c0ec55`, 2026-09-03T13:48:30Z |
| Their evaluation dates from 4 September 2026 | `generated_at_utc` of `docs/phase_c_component_evaluation.json`, 2026-09-04T05:36:44Z, commit `a188475c9` |
| The first comparison of the component planner with the crowd's squad, 21 November 2026 | `33348f845` (2026-11-21T09:05:24Z) made the component planner the two-by-two study's primary arm before any scoring, and `2f6265ea5` (09:57:33Z) recorded its result |
| An August 2026 scan of the previous round's holding share | `residual_signal_scan`, `240ddcb88`, 2026-08-17 |
| A benchmark of 1 September 2026 against the form-window planner | Benchmark V2, `0a766799d`, 2026-09-01T07:21:48Z; its template-minus-system gap over the 147 folds is the paper's same-round gap against the form-window planner |
