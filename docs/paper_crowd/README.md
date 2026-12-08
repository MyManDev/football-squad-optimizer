# Crowd paper package

The manuscript "What Does the Fantasy Crowd Add to an Exact Squad Planner?" and its supplement.
Every number in both is read by one script from three records under
[research/](../research/README.md) and from the protocol's publication receipt; the script also
checks each stated summary against the per-fold rows it summarizes, recomputes the registered
reading by the protocol's rule, and checks several directional claims the prose makes, such as
which side of zero each interval lies on at every seed.

| Item | Value |
| --- | --- |
| Protocol | `docs/research/crowd_transfer_prereg.md`, pushed before the GW15 deadline (#1650) |
| Records | the development reading `docs/research/crowd_transfer_development.json` (#1652), the outcome-free dry run `docs/research/crowd_transfer_dry_run.json` (#1650) and the earlier two-by-two `docs/research/crowd_gap_two_by_two.json` (#1648); each has its row in the [measurements index](../measurements_index.md) once its pull request is merged |
| Requirements | Python 3.11 or later, standard library only, for step 1; a TeX distribution with `pdflatex`, `pgfplots` 1.18, `natbib`, `booktabs`, `caption` and `setspace` for steps 2 and 3 |
| Outputs in git | none; everything is written under `artifacts/paper_crowd/` (git-ignored) |
| Pending | the 2026-27 column of Table 2 and the prospective section, which wait for the single reading after GW38 |

## Commands From a Clean Clone

| Step | Command | Prints or writes |
| --- | --- | --- |
| 1 | `python -m scripts.paper_crowd_tables` | `322 of 322 checks pass; wrote` and the output folder |
| 2 | `cd docs/paper_crowd && pdflatex -output-directory ../../artifacts/paper_crowd crowd_planner_paper.tex`, run three times | the 21-page manuscript in `artifacts/paper_crowd/` |
| 3 | `cd docs/paper_crowd && pdflatex -output-directory ../../artifacts/paper_crowd supplement.tex`, run three times | the 4-page supplement in `artifacts/paper_crowd/` |
| Tests | `python -m pytest tests/unit/test_paper_crowd_tables.py` | |

Step 1 exits 1 when a check fails, and then writes only `checks.txt`.

## Files

| File | Holds |
| --- | --- |
| `crowd_planner_paper.tex` | the preamble, the data availability statement and the order of the parts |
| `abstract.tex` | the abstract |
| `front.tex` | introduction, related work, the game, the data and the methods |
| `results.tex` | the development results, the season test, the discussion and the conclusion |
| `supplement.tex` | the planner's formulation, the protocol of the season test, power, seeds, the earlier run and the seasons |
| `references.tex` | the reference list |

## What Step 1 Writes

| Output | Read by |
| --- | --- |
| `table1.tex` to `table3.tex`, `tableS1.tex` to `tableS4.tex` | the tables' bodies, read inside each tabular |
| `figure1.csv`, `figure2.csv` | the two figures, drawn by `pgfplots` |
| `numbers.tex` | one macro for each number the prose quotes |
| `provenance.csv` | nothing; it names the record and key behind each macro and table cell |
| `checks.txt` | nothing; one line per check, stated value against recomputed value |

## Inputs

| Record | SHA-256 of the file with LF line endings |
| --- | --- |
| `docs/research/crowd_transfer_development.json` | `4b61df4335ecaf1df5d13f746245f2a66246972e475dc99878773051205828fa` |
| `docs/research/crowd_transfer_dry_run.json` | `75604d107ad6c4c7f2e04d4726775c23be9f2b4e50c284ac1c9661024bc72480` |
| `docs/research/crowd_gap_two_by_two.json` | `a7e470646656c0839ee58dac4b2b89632e424cc954c2d0a44cfb7c7b19f80408` |
| `docs/research/crowd_transfer_prereg.md`, its publication receipt | `07852646941105f4ac1e4821625fabbf0cd8ebb5e883c7dea470aad6f6cfe897` |
