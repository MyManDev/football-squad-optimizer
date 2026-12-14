"""Render the forecast candidate replay record as the page a reader opens first.

Every number on the page comes from the JSON record, and every sentence that states a fact
about the run is built from the record's fields, so a rerun that changes a number changes
the sentence with it.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from decimal import ROUND_CEILING, Decimal
from pathlib import Path
from typing import Any

from scripts._forecast_replay_prepare import ARMS, CANDIDATES, ORACLES, POSITIONS
from scripts._forecast_replay_provenance import TABLE_MODULES
from scripts._forecast_replay_solve import KINDS

MINUS = chr(0x2212)

HISTORY_CLASSES = (
    "unprojected",
    "direct_control",
    "component_no_recent_minutes",
    "component_recent_minutes",
)
"""The history classes in reading order: no forecast, the direct control, then the
component model without and with recent minutes."""

ROLES = ("bought", "sold", "eleven", "captain")
"""The roles of the control's selection in reading order."""


def _signed(value: float, digits: int = 3) -> str:
    return f"{value:+.{digits}f}".replace("-", MINUS)


def _interval(values: Sequence[float]) -> str:
    return f"[{_signed(values[0])}, {_signed(values[1])}]"


def _t_cell(reading: Mapping[str, Any]) -> str:
    values = reading["t_interval_90"]
    return "n/a" if values is None else _interval(values)


def _names(names: Sequence[str]) -> str:
    quoted = [f"`{name}`" for name in names]
    return quoted[0] if len(quoted) == 1 else f"{', '.join(quoted[:-1])} and {quoted[-1]}"


def _commits(commits: Sequence[str]) -> str:
    return ", ".join(f"`{commit[:12]}`" for commit in commits)


def _ordered(entries: Mapping[str, Any], order: Sequence[str]) -> list[tuple[str, Any]]:
    """A mapping's entries in the given order. The JSON is written with sorted keys, so
    the page imposes every row order itself and renders the record read back from its
    file as the one the report built. A key the order does not name is refused, not
    dropped."""

    unknown = sorted(set(entries) - set(order))
    if unknown:
        raise ValueError(f"no row order for {', '.join(unknown)}")
    return [(key, entries[key]) for key in order if key in entries]


def _candidates(record: Mapping[str, Any]) -> list[tuple[str, Any]]:
    return _ordered(record["candidates"], tuple(CANDIDATES))


def _oracles(record: Mapping[str, Any]) -> list[tuple[str, Any]]:
    return _ordered(record["oracles"], tuple(ORACLES))


def _ratio(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.3f}"


def _rule(columns: int) -> str:
    return "|" + " --- |" * columns


def _band_start(band: str) -> float:
    return float(band.rstrip("+").split("-")[0])


def markdown(record: Mapping[str, Any]) -> str:
    provenance = record["provenance"]
    prepared = provenance["preparing_commits"]
    candidates = [arm for arm, _ in _candidates(record) if arm != "pre_repair"]
    seeds = [str(seed) for seed in record["solver_seeds"]]
    seed = seeds[0]
    by_seed = " | ".join(f"Seed {s}" for s in seeds)
    lines = [
        "# Forecast candidates on the settled league weeks",
        "",
        f"League {record['league_id']}, {record['season']}, GW{record['gameweeks'][0]} to "
        f"GW{record['gameweeks'][-1]}: {record['decisions_per_arm']} member-weeks per arm. "
        f"Report commit `{str(record['repository_commit'])[:12]}`, solves at "
        f"`{provenance['solving_commit'][:12]}`, week files from "
        + (f"a prepare at {_commits(prepared)}" if prepared else "a prepare that stamped no commit")
        + "; the numbers are in [the JSON record](forecast_candidate_replay.json).",
        "",
        "Every arm is decided from the bare base retained for the week's published decision "
        "capture, for every member from the recorded starting state. The control goes through "
        "today's recipe: the declared defensive contribution term, the availability rule and "
        f"the club appearance return. The candidates {_names(candidates)} go through the same "
        "recipe with the one change the Arms list names; `pre_repair` is the pre-repair "
        "reference, and the hindsight arms are built as the Arms list says. The one-week plan "
        "with transfers is the decision the live card makes; the fixed fifteen keeps the "
        "recorded squad and chooses only the eleven, bench order and captains. Both are scored "
        "with the official scorer on the settled week. These weeks were already read by the "
        "regret decomposition, the eleven-loss study, the price replay and the level repair, so "
        "this record is descriptive: a ranking here is a reason to register a candidate on "
        "unplayed weeks, never evidence of its own.",
        "",
        *_verdict(record),
        "## Candidates against the control, one-week plan with transfers",
        "",
        "Mean gain per decision with the whole-gameweek 90% interval, by solver seed. "
        + _t_note(record),
        "",
        f"| Arm | {by_seed} | t interval, seed {seed} | Changed squads | "
        "Wins / ties / losses | Qualifies |",
        _rule(len(seeds) + 5),
    ]
    for arm, entry in _candidates(record):
        cells = [
            f"{_signed(r['mean'])} {_interval(r['interval_90'])}"
            for r in (entry["transfers"]["by_seed"][s] for s in seeds)
        ]
        first = entry["transfers"]["by_seed"][seed]
        lines.append(
            f"| {arm} | {' | '.join(cells)} | {_t_cell(first)} | {first['changed_squads']} | "
            f"{first['wins']} / {first['ties']} / {first['losses']} | "
            f"{'yes' if entry['transfers']['qualifies'] else 'no'} |"
        )
    lines += [
        "",
        "## Candidates against the control, fixed fifteen",
        "",
        f"| Arm | {by_seed} | t interval, seed {seed} | Changed decisions |",
        _rule(len(seeds) + 3),
    ]
    for arm, entry in _candidates(record):
        cells = [
            f"{_signed(r['mean'])} {_interval(r['interval_90'])}"
            for r in (entry["fixed"]["by_seed"][s] for s in seeds)
        ]
        first = entry["fixed"]["by_seed"][seed]
        lines.append(
            f"| {arm} | {' | '.join(cells)} | {_t_cell(first)} | {first['changed_decisions']} |"
        )
    lines += [
        "",
        f"## Room left by one kind of perfect information (seed {seed})",
        "",
        "| Oracle | Transfers | t interval | Fixed fifteen | t interval |",
        "| --- | --- | --- | --- | --- |",
    ]
    for arm, entry in _oracles(record):
        lines.append(
            f"| {arm} | {_signed(entry['transfers']['mean'])} "
            f"{_interval(entry['transfers']['interval_90'])} | {_t_cell(entry['transfers'])} | "
            f"{_signed(entry['fixed']['mean'])} {_interval(entry['fixed']['interval_90'])} | "
            f"{_t_cell(entry['fixed'])} |"
        )
    lines += [
        "",
        "## What the decisions see",
        "",
        "Both decisions read expected points alone. The one-week planner drops the appearance "
        "chance before it builds its horizon and orders the bench by expected points, and the "
        "fixed fifteen does the same, so an arm that changes only the chance reaches a "
        "decision through the chance times the points if the player appears and through the "
        "defensive contribution term, which is linear in the chance. Minutes never reach "
        "either decision. The development folds of the "
        "[regret decomposition](advice_regret_decomposition.md) see one channel too: "
        "`scripts/_advice_regret_development.py` hands `optimize_squad` the market columns "
        "with expected points as the only forecast.",
    ]
    lines += _power(record) + _diagnosis(record["diagnosis"], seed) + _checks(record)
    lines += ["", "## Arms", "", f"- `control`: {record['control']['description']}"]
    for arm, entry in [*_candidates(record), *_oracles(record)]:
        lines.append(f"- `{arm}`: {entry['description']}")
    return "\n".join(lines) + "\n"


def _t_note(record: Mapping[str, Any]) -> str:
    """Why a t interval stands beside each bootstrap interval, from the record's numbers."""

    bootstrap, t = record["bootstrap"], record["t_interval"]
    weeks = len(record["gameweeks"])
    return (
        f"With {weeks} weekly clusters the percentile interval is about "
        f"{bootstrap['percentile_half_width_over_t']:.3f} of the t half-width, a two-sided "
        f"coverage near {bootstrap['two_sided_coverage_if_weekly_means_are_normal']:.0%} if "
        f"the weekly means were normal, so the {t['level']:.0%} t interval on the {weeks} "
        f"weekly means ({t['degrees_of_freedom']} degrees of freedom) stands beside it. The "
        "rule fixed before the first solve reads the bootstrap interval, and the verdict "
        "stays on it."
    )


def _verdict(record: Mapping[str, Any]) -> list[str]:
    """The qualification outcome and the ranking, from the numbers alone."""

    seed = str(record["solver_seeds"][0])
    rule = record["qualification_rule"]
    ranked = sorted(
        (
            (entry["transfers"]["by_seed"][seed], arm)
            for arm, entry in _candidates(record)
            if arm != "pre_repair"
        ),
        key=lambda item: item[0]["interval_90"][0],
        reverse=True,
    )
    passed = [arm for arm, entry in _candidates(record) if entry["transfers"]["qualifies"]]
    oracles = record["oracles"]
    lines = [
        "## Verdict",
        "",
        "The qualification rule was fixed before the first solve was read: on the one-week plan "
        f"with transfers, a mean gain of at least {rule['minimum_mean_gain']:.2f} points per "
        "decision with a 90% lower endpoint above zero at every seed, and decisions that do not "
        "depend on the seed.",
        "",
    ]
    if passed:
        lines.append(f"Candidates that meet it: {', '.join(passed)}.")
    else:
        lines.append(
            "No candidate meets it. No candidate is shown to beat the served forecast on these "
            "weeks, and nothing here earns a pre-registered prospective reading."
        )
    lines += [
        "",
        f"Ranked by the lower endpoint on the plan with transfers (seed {seed}): "
        + "; ".join(
            f"{arm} {_signed(r['mean'])} {_interval(r['interval_90'])}" for r, arm in ranked
        )
        + ". `defcon_sharp` was added after the diagnosis and the hindsight arms were seen, so "
        "its reading carries that selection as well.",
        "",
        "Hindsight on defensive contribution would have been worth "
        f"{_signed(oracles['oracle_defcon']['transfers']['mean'])} "
        f"{_interval(oracles['oracle_defcon']['transfers']['interval_90'])} per decision with "
        "transfers, against "
        f"{_signed(oracles['oracle_appearance']['transfers']['mean'])} for knowing who plays and "
        f"{_signed(oracles['oracle_position_level']['transfers']['mean'])} for knowing each "
        "position's level. Knowing the points of those who play is almost all of the room: "
        f"{_signed(oracles['oracle_conditional']['transfers']['mean'], 1)} of "
        f"{_signed(oracles['oracle_points']['transfers']['mean'], 1)}.",
        "",
    ]
    return lines


def _power(record: Mapping[str, Any]) -> list[str]:
    power = record["power"]
    members = f"{power['members_per_week']:g}"
    seed = str(record["solver_seeds"][0])
    lines = [
        "",
        f"## What a {power['weeks']}-week prospective reading could detect",
        "",
        f"The smallest mean gain a one-sided z test would detect with {power['power']:.0%} "
        f"power over {power['weeks']} weeks of {members} members, taking each candidate's "
        f"spread of weekly mean differences here (seed {seed}) as known. That spread comes "
        "from "
        f"{len(record['gameweeks'])} weeks and can fall below the floor that {members} "
        "independent member differences would leave: their standard deviation over the square "
        f"root of {members}. The conservative columns use a one-sided t test with "
        f"{power['weeks'] - 1} degrees of freedom and the larger of the spread and the floor.",
        "",
        "| Arm | Decision | Weekly spread | Floor | At 5% | At 2.5% | Conservative at 5% | "
        "Conservative at 2.5% |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for arm, entry in _candidates(record):
        for kind in KINDS:
            r = entry[kind]["by_seed"][seed]
            mde = r["minimum_detectable_gain_10_weeks"]
            safe = r["minimum_detectable_gain_10_weeks_conservative"]
            lines.append(
                f"| {arm} | {kind} | {r['weekly_mean_spread']:.3f} | "
                f"{r['independence_floor']:.3f} | {mde['alpha_0.05']:.3f} | "
                f"{mde['alpha_0.025']:.3f} | {safe['alpha_0.05']:.3f} | "
                f"{safe['alpha_0.025']:.3f} |"
            )
    return lines


def _diagnosis(diagnosis: Mapping[str, Any], seed: str) -> list[str]:
    lines = [
        "",
        "## Where the control forecast missed",
        "",
        "Every market row of every week, control forecast against official points.",
        "",
        "| Position | Rows | Forecast | Realized | Ratio | Rows forecast 2+ | Ratio there |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for position, entry in _ordered(diagnosis["calibration_by_position"], POSITIONS):
        a, b = entry["all_rows"], entry["forecast_at_least_2"]
        lines.append(
            f"| {position} | {a['player_weeks']} | {a['forecast']:.1f} | {a['realized']} | "
            f"{_ratio(a['realized_per_forecast'])} | {b['player_weeks']} | "
            f"{_ratio(b['realized_per_forecast'])} |"
        )
    lines += [
        "",
        "| Forecast band | Rows | Forecast | Realized | Ratio |",
        "| --- | --- | --- | --- | --- |",
    ]
    for band, entry in sorted(
        diagnosis["calibration_by_forecast_band"].items(), key=lambda item: _band_start(item[0])
    ):
        lines.append(
            f"| {band} | {entry['player_weeks']} | {entry['forecast']:.1f} | "
            f"{entry['realized']} | {_ratio(entry['realized_per_forecast'])} |"
        )
    lines += [
        "",
        "Recent history is the newcomer proxy: no minutes in the five weeks before the "
        "decision, read from the capture alone.",
        "",
        "| History class | Rows | Forecast | Realized | Ratio | Hauls of 10+ |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for name, entry in _ordered(diagnosis["calibration_by_history"], HISTORY_CLASSES):
        lines.append(
            f"| {name} | {entry['player_weeks']} | {entry['forecast']:.1f} | "
            f"{entry['realized']} | {_ratio(entry['realized_per_forecast'])} | "
            f"{entry['hauls_of_10_or_more']} |"
        )
    rule = diagnosis["availability_rule"]
    lines += [
        "",
        f"The availability rule removed {rule['removed_rows']} modelled rows with a base "
        f"forecast above 0.5; {rule['removed_rows_that_played']} of them played and scored "
        f"{rule['points_of_removed_rows']} points in all.",
        "",
        "| Position | Declared defensive contribution term | Points awarded for it |",
        "| --- | --- | --- |",
    ]
    for position, entry in sorted(diagnosis["defensive_contribution_by_position"].items()):
        lines.append(f"| {position} | {entry['declared_term']:.1f} | {entry['awarded']} |")
    lines += [
        "",
        "Defenders and midfielders with a chance above 0.8, in fifths of the declared term:",
        "",
        "| Position | Fifth | Rows | Mean declared term | Mean awarded |",
        "| --- | --- | --- | --- | --- |",
    ]
    for position, fifths in sorted(diagnosis["defensive_contribution_by_term_fifth"].items()):
        for entry in fifths:
            lines.append(
                f"| {position} | {entry['fifth']} | {entry['rows']} | "
                f"{entry['mean_declared_term']:.3f} | {entry['mean_awarded']:.3f} |"
            )
    lines += [
        "",
        f"Players the control's own plans with transfers chose, seed {seed}:",
        "",
        "| Role | Players | Mean forecast | Mean realized | Played |",
        "| --- | --- | --- | --- | --- |",
    ]
    for role, entry in _ordered(diagnosis["selection"], ROLES):
        lines.append(
            f"| {role} | {entry['players']} | {entry['mean_forecast']:.3f} | "
            f"{entry['mean_realized']:.3f} | {entry['played_share']:.3f} |"
        )
    return lines


def _largest(record: Mapping[str, Any], key: str, restored: bool | None = None) -> float:
    return max(
        float(entry[key])
        for entry in record["week_checks"].values()
        if restored is None or entry["chances_restored"] == restored
    )


def _by_week(counts: Mapping[str, int]) -> str:
    ordered = sorted(counts.items(), key=lambda item: int(item[0]))
    return ", ".join(f"GW{week} {count}" for week, count in ordered if count)


def _within(value: float) -> str:
    """No difference reads "exactly"; any other reads as a bound at two significant
    figures, rounded up so that it never falls below the measured difference."""

    if value == 0.0:
        return "exactly"
    exact = Decimal(value)
    step = Decimal(1).scaleb(exact.adjusted() - 1)
    bound = (exact / step).to_integral_value(rounding=ROUND_CEILING) * step
    if bound < exact:
        bound += step
    return f"to within {bound:.1e}"


def _checks(record: Mapping[str, Any]) -> list[str]:
    published = record["published_reproduction"]
    provenance = record["provenance"]
    seeds = [str(seed) for seed in record["solver_seeds"]]
    invariance = [
        f"{arm} {kind} {entry[kind]['seed_invariance']['decisions_differing']}"
        for arm, entry in _candidates(record)
        for kind in KINDS
    ]
    limits = record["solves"]["limits"]
    lines = [
        "",
        "## Checks",
        "",
        f"- Solves: {record['solves']['count']}; "
        + "; ".join(
            f"{status}: {count}" for status, count in sorted(record["solves"]["by_status"].items())
        )
        + f". Unproved solves: {len(record['solves']['unproved'])}, each listed in the JSON "
        "record and left out of every reading. Every solve ran with "
        f"{limits['search_workers']} search worker"
        + ("" if limits["search_workers"] == 1 else "s")
        + f" (read from the {limits['search_workers_read_from']}) under a deterministic limit "
        f"of {limits['deterministic_time']:g} with a wall clock of "
        f"{limits['wall_clock_seconds']:g} seconds far above it, so a proved decision does not "
        "depend on the machine's speed.",
        f"- Member-weeks whose decision differs between seeds {_plain(seeds)}: "
        + ", ".join(invariance)
        + "; control "
        + ", ".join(
            f"{kind} {record['control'][kind]['seed_invariance']['decisions_differing']}"
            for kind in KINDS
        )
        + ".",
        *_published_lines(published),
        *_rerun_lines(record),
        *_budget_lines(record["states_planned_on_capture_prices"]),
        *_refit_lines(record),
        *_provenance_lines(provenance),
    ]
    return lines


def _published_lines(published: Mapping[str, Any]) -> list[str]:
    parted = published["other_points"]
    chips = published["published_chip"]
    weeks = published["by_gameweek"]
    return [
        f"- The bare base decided by today's planner gave the published points in "
        f"{published['equal_points']} of {published['compared']} member-weeks, the published "
        f"fifteen in {published['equal_squad']} and the published captain in "
        f"{published['equal_captain']}. Equal points by gameweek: "
        + ", ".join(
            f"GW{week} {counts['equal_points']} of {counts['compared']}"
            for week, counts in sorted(weeks.items(), key=lambda item: int(item[0]))
        )
        + f". Of the {published['compared'] - published['equal_points']} with other points, "
        f"{parted['other_squad']} had another fifteen, {parted['same_squad_other_captain']} the "
        f"same fifteen with another captain and {parted['same_squad_and_captain']} the same "
        "fifteen and captain. "
        + (
            "No published suggestion played a chip. "
            if chips == 0
            else f"{chips} published suggestions played a chip, which the replay never plays. "
        )
        + "This record does not establish why the rest differ."
    ]


def _rerun_lines(record: Mapping[str, Any]) -> list[str]:
    if "rerun_check" not in record:
        return []
    rerun = record["rerun_check"]
    missing = dict(_ordered(rerun["tasks_not_compared_by_arm"], ARMS))
    line = (
        f"- An earlier, independent solve run at {_commits(rerun['earlier_commits'])} wrote "
        f"{rerun['tasks_compared']} of these tasks; {len(rerun['tasks_differing'])} differ in "
        "any decision, point or proof status."
    )
    if missing:
        whole = [arm for arm, count in missing.items() if count == rerun["tasks_by_arm"][arm]]
        line += (
            f" It did not write the other {sum(missing.values())} ("
            + ", ".join(f"{arm} {count}" for arm, count in missing.items())
            + ")"
            + (f", so every task of {_names(whole)} rests on one run." if whole else ".")
        )
    return [line]


def _budget_lines(states: Mapping[str, int]) -> list[str]:
    total = sum(states.values())
    if not total:
        return ["- Every member state records purchase prices or a squad selling value."]
    return [
        f"- {total} member-weeks ({_by_week(states)}) record neither purchase prices nor a "
        "squad selling value, which the held-squad reader refuses; every arm plans those "
        "states on the capture's prices, and each such decision is labelled in its result row."
    ]


def _refit_lines(record: Mapping[str, Any]) -> list[str]:
    checks = record["week_checks"]
    restored = sorted((w for w, e in checks.items() if e["chances_restored"]), key=int)
    stated = sorted((w for w, e in checks.items() if not e["chances_restored"]), key=int)
    zero = sum(entry["zero_chance_players"] for entry in checks.values())
    lines = []
    if restored:
        modelled = sum(checks[week]["modelled_players"] for week in restored)
        lines.append(
            f"- The retained handoffs of {_plain([f'GW{week}' for week in restored])} state no "
            "chances, so the chances were restored from the linear refit; composed, the refit "
            f"gives back every served number of the {modelled:,} player-weeks it models there "
            f"{_within(_largest(record, 'largest_refit_points_difference', True))}."
        )
    if stated:
        modelled = sum(checks[week]["modelled_players"] for week in stated)
        lines.append(
            "- On the weeks whose handoff states its chances, the linear refit gives them back "
            f"{_within(_largest(record, 'largest_refit_chance_difference', False))} and every "
            f"served number of the {modelled:,} player-weeks it models "
            f"{_within(_largest(record, 'largest_refit_points_difference', False))}."
        )
    lines += [
        "- At the declared prior weight, the sharper term's arithmetic gives back the served "
        "defensive contribution term "
        f"{_within(_largest(record, 'largest_sharp_term_served_difference'))} every week.",
        "- The boosted pair's points model and the boosted points model, fitted to the same "
        "rows under the same declared settings, give the same conditional points "
        f"{_within(_largest(record, 'largest_boosted_points_model_difference'))} for every "
        "modelled player of every week.",
        (
            "- No modelled player of any week has a stated chance of zero, so no arm reads an "
            "unrecoverable conditional mean."
            if zero == 0
            else f"- {zero} modelled player-weeks have a stated chance of zero; an arm composes "
            "zero for them whatever chance it gives."
        ),
    ]
    return lines


def _plain(names: Sequence[str]) -> str:
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


def _provenance_lines(provenance: Mapping[str, Any]) -> list[str]:
    code = provenance["table_code"]
    modules = {
        Path(path).stem.removeprefix("_forecast_replay_"): entry
        for path, entry in _ordered(code["modules"], TABLE_MODULES)
    }
    groups = {
        "byte-identical": [name for name, e in modules.items() if e["bytes_identical"]],
        "identical apart from docstrings": [
            name
            for name, e in modules.items()
            if not e["bytes_identical"] and e["code_identical_without_docstrings"]
        ],
        "changed in code": [
            name for name, e in modules.items() if not e["code_identical_without_docstrings"]
        ],
    }
    prepared = provenance["preparing_commits"]
    source = (
        f"a prepare at {_commits(prepared)}" if prepared else "a prepare that stamped no commit"
    )
    baseline = "preparing" if prepared else "solving"
    linked = provenance["result_files_naming_their_week_file"]
    return [
        f"- The week files came from {source}. Set against the {baseline} commit "
        f"`{code['compared_with'][:12]}`, the modules that build the arm tables are, at this "
        "record's commit: "
        + ", ".join(f"{_plain(names)} {how}" for how, names in groups.items() if names)
        + ".",
        "- The JSON holds a digest of every week file, of the training frame and the three "
        "fitted models, and of every arm table of every week.",
        (
            f"- None of the {provenance['result_files']} result files names the week file it "
            "was solved from: the solve stage wrote no such link at the solving commit."
            if linked == 0
            else f"- {linked} of the {provenance['result_files']} result files name the week "
            "file they were solved from, and each names the one in the work directory."
        ),
    ]
