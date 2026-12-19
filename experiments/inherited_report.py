"""Render the inherited-state control reading and its registration units."""

from __future__ import annotations

from typing import Any

from scripts._advice_fixed_lineup import paired_interval


def markdown(result: dict[str, Any]) -> str:
    summary = result["per_season"]
    noise = result["noise"]
    timing = result["timings"]
    control_net = sum(s["chain_net"] for s in summary.values())
    fresh_net = sum(s["fresh_draft"] for s in summary.values())
    inherited = noise["pooled"]["weeks"]
    replay = result["seasons"][0]["member_week_replay"]
    first_prices = sum(s["transfer_first_prices"] for s in summary.values())
    first_openers = sum(s["opening_first_prices"] for s in summary.values())
    lines = [
        "# Development decisions from an inherited squad",
        "",
        f"Across {inherited} decisions after four opening drafts, the control chain scored "
        f"{control_net:,} net points including its openers. Drafting from the opening budget "
        f"every week scored {fresh_net:,} on the same weeks. Holding a squad under the same "
        f"forecast cost {fresh_net - control_net:,} points compared with weekly redrafting.",
        "",
        "| Season | Weeks | Opening GW | Opening points, both | Chain net | Fresh draft | "
        "Difference | Transfers | Hit points | Held players absent from the week's market |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for season, s in summary.items():
        lines.append(
            f"| {season} | {s['weeks']} | {s['opening_gameweek']} | {s['opening_points']} | "
            f"{s['chain_net']} | {s['fresh_draft']} | {s['chain_minus_fresh']:+} | "
            f"{s['transfers']} | {s['hits']} | {s['held_missing_player_weeks']} |"
        )
    lines.extend(
        [
            "",
            "## Two decision populations",
            "",
            "In the free chain every arm starts from the same archived control draft and carries "
            "its bank, free transfers and purchase prices into later weeks. "
            "It measures the season return of following that policy. In paired mode every arm "
            "receives the same seed-zero control ledger each week. The experiment scores "
            "that decision once and discards its outgoing ledger. It measures the immediate effect "
            "of changing the forecast at a weekly deadline. A forecast receives only the decision "
            "market, season and gameweek. Settlement reaches only the scorer.",
            "",
            "There is no GW1 forecast in this frozen population. The first decision in each season "
            "is GW2. The four opening squads and all 147 fresh-draft scores reconstruct the "
            "[opening-budget regret decisions](advice_regret_decomposition.md). That record "
            "also documents differences from the older Phase C solve. Its first 2021-22 "
            "draft scored 66, compared with 43 for the decision held fixed here. The other "
            "three opener scores agree. All fixtures of 2022-23 GW7 "
            "were outside the population. The chain carries the squad and bank through "
            "that deadline and applies the product free-transfer accrual, with no scored decision.",
            "",
            "## Transfer and lineup rules",
            "",
            "The decision market uses the frozen four-season component-base handoff and "
            "its historical direct-control fallback. The in-season product "
            "[project](../../src/squadopt/live/recommendation.py) applies the availability rule. "
            "The archive has no historical deadline flags. Unlike the earlier position study "
            "(#1606), the member planner here receives no appearance probabilities for the "
            "control chain or either paired arm. Expected points determine bench order.",
            "",
            "The reconstructable market is the frozen historical roster for each week. "
            "Prices come from the previous observation when available. The first row for a "
            "newcomer uses that week's price. The archive does not independently timestamp it "
            f"before the deadline. This affects {first_openers} of the four opening squads' "
            f"60 player slots and {first_prices} of the control chain's later purchases. "
            "The weekly records identify each affected player.",
            "",
            "The one-week [member plan](../../src/squadopt/application/advice.py) uses "
            "[plan_transfers and MEMBER_PLANNING_POLICY](../../src/squadopt/live/transfers.py) for "
            "the hit margin and the banked-transfer schedule at that deadline. The ledger charges "
            "the game's [transfer hit](../../src/squadopt/live/rules.py), retains each acquisition "
            "price and uses the [sale-price rule](../../src/squadopt/planning/pricing.py). "
            "The product reads the bank cap and sale fraction from captured SeasonRules. "
            "The historical adapter takes the five-transfer cap from the current-rules "
            "[cap study](../../src/squadopt/experiments/component_banked_transfer_value.py) "
            "and the half-rise sale fee from the "
            "[window study](../../scripts/measure_window_solver_highs.py). Product chips "
            "require an operator's selection. The chain supplies none. The historical draft at "
            "opening pays no hit and receives a first free transfer for the next deadline.",
            "",
            "For an owned player absent from a decision roster the archive adapter retains the "
            "last decision-time club, position and price and assigns zero expected points. A "
            "missing-row player can be held or sold. They are unavailable to a squad that does "
            "not own them. Realized outcomes use points, minutes and card participation from the "
            "four season folders. The [official scorer](../../src/squadopt/evaluation/scoring.py) "
            "handles legal automatic substitutions, participation and captain succession. "
            "The [planner adapter](../../experiments/inherited_planning.py) names the product "
            "sources for cap, fee, solver effort and role order.",
            "",
            "## Control against itself",
            "",
            "The transfer reading prices each seed's proposed fifteen at its actual hit and gives "
            "it the same seed-zero control lineup policy. The eleven-and-bench reading fixes the "
            "control's post-transfer fifteen, optimizes its roles under each seed and counts the "
            "official final eleven once, excluding the extra captain points. The full reading "
            "scores the original plan, hit and captain included. The opening drafts have no "
            "inherited transfer decision and are excluded from all three noise readings.",
            "",
            f"Solver seeds {', '.join(map(str, noise['seeds']))}. "
            f"Each of {noise['bootstrap']['draws']:,} "
            "draws resamples whole gameweeks within season, preserving each season's size. "
            "The noise envelope is the largest absolute endpoint of the central 90% intervals "
            "for the three signed seed comparisons. The first whole-point mean strictly above "
            "that envelope is reported beside it, in points per inherited decision. Empirical "
            "solver noise does not supply the sampling uncertainty of an unmeasured candidate.",
            "",
            "| Population | Decisions | Transfer envelope | First mean above | XI/bench envelope | "
            "First mean above | Full plan envelope | First mean above |",
            "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
        ]
    )
    for name, group in [*noise["by_season"].items(), ("Pooled", noise["pooled"])]:
        cells = [name, str(group["weeks"])]
        for channel in ("transfer", "eleven_bench", "full_plan"):
            cells.extend(
                f"{group[channel][key]:.6f}"
                for key in ("noise_envelope_90", "smallest_mean_above_noise")
            )
        lines.append("| " + " | ".join(cells) + " |")
    weeks = [(s["season"], w["gameweek"]) for s in result["seasons"] for w in s["free_chain"][1:]]
    lines.extend(
        [
            "",
            "The smallest nonzero pooled change is one point across all decisions. A positive "
            "lower bound also depends on how the gain is distributed. The table applies the "
            "same whole-week resampling to a synthetic gain of one point on each of the first "
            "one, two or three inherited deadlines of 2021-22. Every other week gains zero.",
            "",
            "| Changed deadlines | Mean points | Pooled 90% interval |",
            "| ---: | ---: | ---: |",
        ]
    )
    for count in (1, 2, 3):
        signals = [(s, gw, float(i < count)) for i, (s, gw) in enumerate(weeks)]
        low, high = paired_interval(signals)
        lines.append(f"| {count} | {count / inherited:.6f} | [{low:.6f}, {high:.6f}] |")
    if "closed_position_spread" in result:
        spread = result["closed_position_spread"]
        factors = spread["factors"]
        bootstrap = spread["bootstrap"]
        low_q, high_q = bootstrap["quantiles"]
        coverage = high_q - low_q
        lines.extend(
            [
                "",
                "## Spread from a previously measured forecast adjustment",
                "",
                "The [closed position-level adjustment](advice_position_levels.md) multiplies "
                f"forward expected points by {factors['FWD']} and goalkeeper expected points by "
                f"{factors['GK']} ({spread['factors_source']}). "
                f"At each of the {spread['decisions']} inherited deadlines we replayed that one "
                f"decision on the identical control state, with seed {spread['solver_seed']} and "
                f"the original projection function. We used {spread['workers']} season workers. "
                f"The adjustment changed {spread['changed_decisions']} full plans, counting "
                "transfers, starters, bench order and both armbands even when points tied.",
                "",
                "| Reading | Nonzero weeks | Sample SD of weekly differences (points) | "
                f"Half-width of {coverage:.0%} interval on the mean (points/decision) |",
                "| --- | ---: | ---: | ---: |",
            ]
        )
        for channel, title in (
            ("transfer", "Transfers"),
            ("eleven_bench", "Eleven and bench"),
            ("full_plan", "Full plan"),
        ):
            stats = spread["readings"][channel]
            lines.append(
                f"| {title} | {stats['nonzero_weeks']} | "
                f"{stats['weekly_difference_sample_sd']:.6f} | "
                f"{stats['mean_interval_half_width_90']:.6f} |"
            )
        lines.extend(
            [
                "",
                f"SD uses {spread['decisions'] - 1} degrees of freedom. The half-width is half "
                f"the distance between quantiles {low_q} and {high_q} of "
                f"{bootstrap['draws']:,} bootstrap means with {bootstrap['method']} interpolation. "
                f"The resampling unit is a {bootstrap['unit']} and the seed is "
                f"{bootstrap['seed']}. Control-seed noise above "
                "measures reproducibility. This replay measures the variability of different "
                "weekly decisions on those same states. The original verdict stands.",
                "",
                "The measurement inputs retain `closed-position-differences.json`. Its rows "
                "contain season, gameweek and the transfer, eleven-and-bench and full-plan "
                f"differences ({bootstrap['contrast']}). Sort by season and gameweek and "
                "serialize the array as compact JSON without a trailing newline. Its SHA-256 "
                "must match `closed_position_spread.differences_sha256` in the record.",
            ]
        )
    lines.extend(
        [
            "",
            "## Reproduction and cost",
            "",
            f"The independent replay at {replay['season']} GW{replay['gameweek']} reconstructed "
            "entry picks from the previous decisions and acquisition prices, then invoked "
            f"the normal member control. It scored {replay['plan']['net']} net, with the same "
            "transfers, roles, bank, free transfers and purchase ledger as the chain. "
            "The full decision and ledger are included in the JSON.",
            "",
            f"Both complete runs used {timing['parallel_seasons']} season workers. Inputs, every "
            "decision, purchase ledger, score and proof status match across the two passes. "
            "The two runs' common data digests, all decisions, all seed intervals and both passes' "
            "timings are in the [machine-readable record](inherited_squad_folds.json). Timing "
            "starts separately for input assembly, the free chain and each same-state paired arm. "
            "Paired timing includes the fixed-role probes for the two isolated readings.",
            "",
            "| Season | Free chain, s | Paired seed 0, s | Paired seed 17, s | Paired seed 29, s |",
            "| --- | ---: | ---: | ---: | ---: |",
        ]
    )
    for name, runs in timing["per_season"].items():
        t = runs[0]
        lines.append(
            f"| {name} | {t['free_chain']:.2f} | "
            + " | ".join(f"{t['paired_seeds'][str(s)]:.2f}" for s in noise["seeds"])
            + " |"
        )
    lines.extend(
        [
            "",
            f"The two four-season passes took {timing['pass_wall_seconds'][0]:.2f} and "
            f"{timing['pass_wall_seconds'][1]:.2f} wall seconds including startup and reads.",
            "",
            "Start with a clean checkout and set FOLDS and SCRATCH outside it. "
            "Prepare the decision tables from the original hash-pinned four-season handoff. "
            "The default plan witnesses are the tracked development prefix of the eleven-loss "
            "record. The input digest checks precede the first solve.",
            "",
            "```sh",
            'python -m scripts._advice_regret_folds --archive "$ARCHIVE" '
            '--directory "$FROZEN_HANDOFF" --output "$FOLDS"',
            'python -m scripts.measure_inherited_squad_folds --development "$FOLDS" '
            '--archive "$ARCHIVE" --scratch "$SCRATCH" --output "$SCRATCH/record"',
            'python -m scripts.measure_inherited_squad_folds --development "$FOLDS" '
            '--archive "$ARCHIVE" --scratch "$SCRATCH" --output "$SCRATCH/record" '
            "--position-spread",
            "```",
            "",
            "## Registering a future experiment",
            "",
            f"Register the {inherited} inherited development decisions before inspecting candidate "
            "outcomes. Name one channel, its same-state counterfactual, its per-week points "
            "difference and its smallest meaningful gain. Fix a minimum mean above that channel's "
            "measured pooled noise and a positive lower paired 90% bound on each declared seed. "
            "Publish the candidate-specific interval from whole weeks. A season-policy question "
            "requires its own free-chain registration because arms can inherit different squads. "
            "This harness spends no candidate slot.",
        ]
    )
    return "\n".join(lines) + "\n"
