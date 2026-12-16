# Three-week device plans on a real phone: declaration

This declaration fixes a report-only reading of the plain three-week device plan (most
points, no chip, at most one transfer a week) solved with the budget rows on a real phone.
It precedes every phone run it scores. It admits nothing: `admission.ts`,
`PUBLISH_DEVICE_HORIZON`, the member page and the service stay as they are.

The rules are in the code before any run: what the page runs and repeats in
`web/src/features/league/device/benchmark/phone/plan.ts`, and what a run and a phone are
judged by in `tests/unit/device_horizon_phone.py`, both with unit tests. The page is
outside the app's build; no page of the site changes.

## Why this reading

The desktop half passed ([record](device_window_admission_w3.md)): 90 of 90 runs under 60
seconds on a worker slowed so that a data-free kernel runs about 4 times slower. No phone
was timed there, and its squads were one league's in one week. Its
[declaration](device_window_admission_w3_prereg.md#what-a-pass-allows) asks for two
readings before any visitor's three-week plan is solved on the device: a report-only run
on at least one real phone, and a further reading that covers other squads. This reading
is both.

## What runs

- The page makes the calls of the desktop half: the product's one-shot solves in order
  (arm "A"), the budget rows, seed 0 (the product sets none, and 0 is the solver's
  default), three weeks, a 120-second limit on the whole request.
- Every run has a new worker. The page loads the solver into it first; the scored plan is
  that worker's first solve.
- Two clocks run from the request to its answer: the page's, which was the desktop half's
  page timer, and the phone's own time of day.
- After the plan, the same worker runs the desktop half's kernel for 300,000,000 steps
  after 50,000,000 to warm up. It says how fast the phone was at that moment. At its full
  rate the desktop half's processor takes 298 milliseconds for this many.
- The page rests 10 seconds between runs, and keeps the screen on where the phone lets it.
- Whoever hosts the page adds one thing to it, the store its attempts are written to. The
  record names the SHA-256 of every file the phone was served.

The phone is charging, with low power mode off, and the page stays in front. The owner may
pause between runs; the page goes on from where it stopped.

## Population

45 cells, one run each:

- **GW15, own free transfers** (15 cells) and **GW15, no free transfer** (15 cells): the
  desktop half's cells, with the references its step 0 proved.
- **GW16, other managers** (15 cells): squads no earlier reading used. The document is the
  one the weekly publication builds from the GW16 decision capture
  `fpl-live-20261216T020103Z-26a8af265e25` and its projection handoff (fingerprint
  `6bafd46d0119df98d221c29cd2d9121807349f76febf3265e061b8b9e1122bdf`): 683 players,
  document SHA-256 `d027e57f14bc88a56af11f724fabcef658f9e1d3e6b999ca96b9d48c20a150ef`.
  The squads come from the capture of the overall top 100's teams of the same morning,
  `fpl-elite-picks-20261216T020055Z-e0e00eb1f0cb`.

The 15 managers are the first 15 of the 100, in the order of the SHA-256 of `phone:`
followed by the entry id, after leaving out the managers whose last team was a free hit (2
of the 100), since that team is not the one they hold. The public document of a team does
not say what each player cost, so the publication's own path for that case prices them:
today's price for each player, and never more for the fifteen together than the value the
document states. Each manager has one free transfer; with at most one transfer a week,
every count from 1 to 5 gives the same plans. The 15 squads are all different: any two of
them share 3 to 12 players, and none shares more than 11 with a squad of the desktop
half's league in the same week. The SHA-256 of their entry digests joined in order is
`ec2000a73b0d42d5fb7f9dc9bdc414b9a04f1af6b43acca2fc59e0d7ad8034a5`. Manager ids stay out
of the page, the logs and the record.

The cells run in the order of the SHA-256 of `phone:` followed by the cell's name, which
mixes the three groups, so that no group meets a warmer phone than another.

## References

The GW16 cells get their references before any phone run, untimed, on the computer: the
plain model and the model with the budget rows, each within 900 seconds, the question
whether another plan has the same four numbers (300 seconds), and the service planner's
own answer. A cell has a reference when both models are proved and give one answer and the
service planner does not disagree, by the desktop half's rules. The page is not prepared
unless the population is the declared one and all 45 cells have a reference. The phone
never receives the references.

## Which attempts count

An attempt counts when it reported and is not void. It is void when the page was hidden at
any moment of the plan, or when the two clocks differ by more than 1 second, which is how
a page the phone suspended shows. An attempt that started and never reported (the page was
closed, or the phone ended it) is lost. A void or lost attempt is repeated, at most five
attempts a cell in all. The page decides this without looking at the answer or the time,
and the first attempt that counts settles its cell. Every void and lost attempt is
reported.

## What decides

A run **passes** when all of these hold:

1. its four horizon stages (primary, captain, starter, squad) are proved optimal;
2. its answer is the reference: the same four numbers, and the same plan where the
   reference is the only plan with them;
3. both clocks are strictly below 60 seconds, the line of the device admission rule.

Any other attempt that counts is a failure, a worker that breaks or runs over included.

- **The phone agrees** when all 45 cells pass.
- **It disagrees** when any cell fails.
- **Not determined** otherwise: some cell has no attempt that counts.

There is no margin. A phone that disagrees or is not determined keeps three-week plans on
the service. Another phone may be read under these same rules; each phone gets its own
outcome, and every phone that ran is reported.

Reported beside the outcome, deciding nothing: per group, the passes and the median and
largest time; every cell's stage times, kernel time and start; the kernel's median and
largest time, and the median over the desktop's 298 milliseconds; the phone's model as its
owner names it, its browser, its processor count and its screen.

## What an agreement does not decide

- Other phones. One phone is one phone; an older or cheaper one can be slower, and the
  kernel time says how this one compares with the 4-times worker profile.
- Other leagues and weeks. The 30 squads are one ordinary league's and the overall top
  100's, in two neighbouring weeks of one season, and the top 100's squads resemble each
  other more than any 15 squads would.
- A phone in daily use: low on battery, hot, or busy with other work.
- Five-week plans, which stay on the service.

## What an agreement allows

It completes the evidence the desktop half asked for. Two steps remain before any
visitor's three-week plan is solved on the device, each with the owner's yes: the rows
wired into the member page's horizon request, and then `admission.ts` and
`PUBLISH_DEVICE_HORIZON`, in separate one-line pull requests.

## Expected length

If the phone runs about as slow as the 4-times profile, the 45 plans take about 15
minutes, and the whole page 25 to 30 with its rests and kernel runs. On a faster phone it
is shorter.
