# Crowd paper package

The manuscript "What Does the Fantasy Crowd Add to an Exact Squad Planner?" and its supplement.
Every number in both is read by one script from five records and from the protocol, its three
receipts and its own checksum; the script also checks each stated summary against the per-fold
rows it summarizes, recomputes the registered reading by the protocol's rule, recomputes every
derived interval with the study's own bootstrap, and checks the directional claims the prose
makes, such as which side of zero each interval lies on at every seed.

| Item | Value |
| --- | --- |
| Protocol | `docs/research/crowd_transfer_prereg.md`, pushed before the GW15 deadline, with Amendments 1 to 4 and the five receipts (#1650); the supplement prints the checksum of the declaration as first published and that of the whole file, the declaration in its final form, registered with the Open Science Framework on 10 December 2026 (embargoed); `REGISTERED_PROTOCOL_SHA` pins it and the build fails if the file read differs |
| Records | the development reading `docs/research/crowd_transfer_development.json` (#1652), the dry run `docs/research/crowd_transfer_dry_run.json` (#1650), which scores no decision, the earlier two-by-two `docs/research/crowd_gap_two_by_two.json` (#1648), the component evaluation `docs/phase_c_component_evaluation.json` and the benchmark of the form-window and ridge forecasts `docs/learned_benchmark_development.json`; each research record has its row in the [measurements index](../measurements_index.md) once its pull request is merged |
| Requirements | Python 3.11 or later, standard library only, for step 1; a TeX distribution with `pdflatex`, `pgfplots` 1.18 with its `groupplots` library, `natbib`, `booktabs`, `caption`, `setspace` and `placeins` for steps 2 and 3 |
| Outputs in git | none; everything is written under `artifacts/paper_crowd/` (git-ignored) |
| Pending | the 2026-27 column of Table 3, the prospective section's reading and `\seasonReading` in `crowd_planner_paper.tex`, which the abstract and the conclusion print; all wait for the single reading after GW38 |

## Commands From a Clean Clone

| Step | Command | Prints or writes |
| --- | --- | --- |
| 1 | `python -m scripts.paper_crowd_tables` | `366 of 366 checks pass; wrote` and the output folder |
| 2 | `cd docs/paper_crowd && pdflatex -output-directory ../../artifacts/paper_crowd crowd_planner_paper.tex`, run three times | the 23-page manuscript in `artifacts/paper_crowd/` |
| 3 | `cd docs/paper_crowd && pdflatex -output-directory ../../artifacts/paper_crowd supplement.tex`, run three times | the 6-page supplement in `artifacts/paper_crowd/` |
| Tests | `python -m pytest tests/unit/test_paper_crowd_tables.py` | |

Step 1 exits 1 when a check fails, and then writes only `checks.txt`. Until #1648 is merged, the
two-by-two record is not on this branch: take it from that pull request's branch and pass its
path with `--two-by-two`. Both preambles leave the build date and the file identifier out of
the PDFs.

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
| `table1.tex` (the crowd's gap split into the eleven and the captain), `table2.tex` (selection optimism), `table3.tex` (the transfer test) | the main text's tables, read inside each tabular |
| `tableS1.tex` to `tableS5.tex` | the supplement's tables: the dry run, the seeds, Tables 1 and 2 with circular blocks, and the seasons |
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
| `docs/learned_benchmark_development.json` | `2a9ac54dfe68eefd11e1c8bf68cacd0da7938e89ac0e5fd023696b4891b6ff80` |
| `docs/research/crowd_transfer_prereg.md`, its five receipts and the checksum printed as the declaration in its final form | `247307cd2ce43f36104861ee4f912366b78004f7b20278eb33718cf93f776866` |

The benchmark of the form-window and ridge forecasts names no code commit and no time: its run
metadata holds the data archive's commit `8c97b2a` and the model's version label. It arrived in
`955a5f53d` (#33, 2026-08-13T20:22:36Z), and the results say that its record names the version
label but no commit of the code that produced it.

## Facts the Prose Takes From the History

The data section dates the component forecasts and the earlier analyses of the crowd's fields.
Only the evaluation's date is printed from a record; the others are written into the prose, so
each is listed here with its source.

| Prose | Source |
| --- | --- |
| The code that produced the component forecasts dates from 3 September 2026 | the evaluation names producer commit `a43c0ec55`, 2026-09-03T13:48:30Z, a commit of #348, which was squash-merged as `9f94df171` |
| Their evaluation dates from 4 September 2026 | printed from `generated_at_utc` of `docs/phase_c_component_evaluation.json`, 2026-09-04T05:36:44Z; the record arrived in `80d7789bc` (#350, 2026-09-05T17:44:17Z) and names `a188475c9` (2026-09-04T05:36:32Z) as the commit it ran at, which only an archive ref holds |
| The first comparison of the component planner with the crowd's squad, 21 November 2026 | `33348f845` (2026-11-21T09:05:24Z, also pushed with #1648) is its first record: the two-by-two protocol's amendment, made before any scoring, computed the crowd's squad minus the component planner from two committed records, -2.891 a gameweek, and made the component planner the primary arm; the two-by-two record names `3a69e8298` (2026-11-21T09:37:13Z, pushed with #1648) as its run commit and ran from 09:37:21Z to 09:54:25Z |
| An August 2026 scan of the previous round's holding share | `residual_signal_scan`, `240ddcb88`, 2026-08-17 |
| A series from 19 August 2026 that set the crowd's most-held squad against a form-window planner season by season | `template_rival_strength`, `c49a83385` (#148, 2026-08-19T20:47:37Z), 2024-25: +7.19 a week [+2.35, +11.97]; extended to 2021-22 to 2023-24 in `37f2472f4` (#201, 2026-08-23T06:53:09Z); `windowed_rank`, `rival_calibration`, `strategy_bench` and `strategy_screening` later built the same template from the same holdings |
| A benchmark of 1 September 2026 against the form-window planner | Benchmark V2, `0a766799d`, 2026-09-01T07:21:48Z; its template-minus-system gap over the 147 folds is the paper's same-round gap against the form-window planner |
