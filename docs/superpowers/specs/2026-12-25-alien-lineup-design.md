# Alien review: no reviewer from the author's maker (issue #5, part 1)

## Why

The alien review promises models "none of which wrote the work". Its fixed lineup breaks that
whenever Claude, Codex or Gemini wrote the change: one of the three always shares the author's
maker. Part 1 makes the author decide the lineup, and refuses any other.

## Goal

For every review, the caller declares who wrote the change. The runner and the checker each take
the lineup from one pinned table, and stop where the table has no row.

| Author | Finders, blind | Referee | Last say |
|---|---|---|---|
| `openai` | Gemini, Fable | Fable | Gemini |
| `google` | Astra, Fable | Fable | Astra |
| `anthropic` | Astra, Gemini | Gemini | Astra |
| `human` (no model wrote any of it) | Astra, Gemini | Fable | Astra |

## Not in part 1

Part 2 holds the append-only history, the hashes, invocation ids, the check of the model the
provider reports, and the binding of an amended plan's two commits. Until then a review relies on
a true declaration, and on each provider serving the model it was asked for. The skill says so.
The council review does not change.

## Approaches

- **A. Lineup first, proof second (picked).** The rule is usable soonest, in two reviewable changes.
- **B. Both in one change.** The whole guarantee at once, but a much larger change to review.
- **Dropped: the coordinator picks the reviewers and the skill only states the rule.** Nothing
  would refuse a wrong lineup.

## Behaviour

**Declaring the author.** `--author openai|google|anthropic|human` is required on every pass and on
`--check`. It repeats when more than one wrote the change. `human` beside a maker counts as that
maker. Two makers leave one eligible, so the runner stops and says why. If the author is unknown or
disputed, the skill tells the coordinator to stop and ask the owner.

**What makes a maker an author.** Any of its models wrote lines in the change, from base to head,
squashed commits and later fixes included. Work copied from elsewhere counts. A ticket, a
discussion or advice does not. Pasting a reviewer's patch does: reviewers describe a fix in prose
and the author writes it. An identical one-line fix written independently does not count.

So a change that Claude wrote and Codex then edited cannot have an alien review.

**The runner** (`run.py`) refuses, before the sandbox and the lock, a reviewer outside the author's
row. A retry meets the same check, so nobody can be substituted. It also refuses a `--given` record
whose own request, beside it, names another author or policy, or is missing.

**The request header** gains `policy: 1` and `author: <maker>`.

**The checker** (`check.py`) flags:
- a last say whose header differs from the caller's `--author`, or whose reviewers are not that row;
- a finder's or referee's request that is missing, or names another author or policy;
- a finding whose id is not its finder's letter: `A` Astra, `G` Gemini, `F` Fable;
- a record with no `policy`. It predates this rule and is history only.

**The table** lives in a new `scripts/alien_review/lineup.py`, with the policy number, each
reviewer's maker and its model. It changes only by pull request, and the repository's owner
maintains it. The checker is started the way the runner is, so that it can import the table.

**The briefs** stop naming Astra, Fable and Gemini as holders of a role. They also:
- ask for fixes and solutions in prose, never a patch;
- make a finding both finders made a duplicate of the first list's, in the order the request names;
- tell the referee and the last say that one list may come from their own maker, and to give it no
  credit for that. In every row but `human`, the referee's maker is also a finder's.

**By hand.** Each pass's record needs its request header beside it, not only the last say's.

## Files

`lineup.py` (new), `run.py`, `check.py`, `request.py`, `scripts/alien-review`, the three briefs,
`SKILL.md`, `setup.md`, `README.md`, and the tests. `proxy.py` and `bridge.py` do not change, nor
do the sandbox's mounts.

## Tests

Test first. These run anywhere, without the sandbox:
- each of the four rows, in `plan` and in `build`: the runner takes its four passes and refuses
  every other pair of pass and reviewer, and the checker accepts a full set of records;
- refusals: no author, two makers, a retry by a reviewer outside the row, a given record from
  another author, a given record with no request;
- one test per flag above.

On Linux in CI, the stand-in tools run Fable as a finder and Gemini as referee and as last say.
The existing sandbox tests must still pass, changed only to declare an author.

## Rolling it out

1. The pull request gets its alien review from the runner on `main`. That review still has Claude
   ruling on Claude's work, and its report says so.
2. Before merging, a trial of the new runner on the Linux machine, on a commit already merged, with
   the `anthropic` row. It shows whether the real Gemini keeps to the referee's grammar. Its verdict
   counts for nothing.
3. After merging, the new runner, from `main`, reviews the same commit again.

## Left to the builder

The names of functions, the wording of messages, and how the tests build their records.
