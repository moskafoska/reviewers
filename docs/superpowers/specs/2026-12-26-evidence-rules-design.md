# Design: agents name the risk, a script weighs it

Status: draft, for the owner's approval. Covers parts 1 and 2 of issue #3.

## Goal

Decide which findings deserve work, given what the change is for and how much it matters to the
product. Look equally hard everywhere; let importance affect only what is done about a finding.

Today a referee gives three marks from 1 to 5, and a product of 27 sends work back. Nobody measured
27; it is 3 × 3 × 3. A guess counts as much as a shown failure, and what the change is for not at all.

## The idea

- **Agents find and map.** They say what the code does, name the risk, and follow it to one outcome.
  This is where models differ, and why more than one looks.
- **A script scores.** Agents state facts in fixed words. They never write a score.

## What an agent states for each finding

1. **Risk:** its name, in a few words.
2. **Outcome:** who or what is harmed, and how. One outcome for each finding; if there are two, the
   one the script puts higher counts, and the other is named.
3. **Facts about that outcome**, from the table below. `unknown` is a proper answer.
4. **Proof:** `Start:`, `Steps:` and `Result:`, each traced to `file:line`; or `Unproven:` and what is
   missing. Where nothing runs, as in a document: what the reader has read, does next, and gets wrong.
5. **Smallest remedy:** the least change that brings the harm under the bar, and its size.

The referee checks every fact in the code, for conceded findings too. Where it changes a fact, the
ruling shows both.

## The model

A step is a factor, so adding points is multiplying risks. "How bad" climbs in steps twice as large as
the others: one disaster outweighs many annoyances.

    harm = how bad + how often + how hidden

| How bad | | How often | | How hidden | |
|---|---:|---|---:|---|---:|
| `cosmetic`: nobody acts differently | 0 | `always` | 0 | `at_once` | 0 |
| `nuisance`: worked around on the spot | 2 | `common`: many ordinary uses | -1 | `later`: comes to light by itself | 1 |
| `redo`: wrong result, can be put right | 4 | `sometimes`: now and then | -2 | `silent`: only if someone looks | 2 |
| `down`: does not work until repaired | 6 | `rare`: one unusual condition | -3 | | |
| `permanent`: data gone, a secret out, a person harmed | 8 | `contrived`: several together | -5 | | |

**Harm is a range.** An `unknown` fact spans every value it could have. An unproven finding has no low
end, because there may be nothing there.

**Importance sets the bar, never the harm.** The bar is 4, plus:

| | `core` | `supporting` | `extra` |
|---|---:|---:|---:|
| the change, to the product | 0 | 1 | 2 |
| what the failure harms, to the change | 0 | 1 | 2 |

The owner sets the first, once, in the review's request; if it is missing, it is `core`. The reviewer
states the second. It follows the damage, not the place: decoration that destroys an upload is `core`.

**Range against bar:**

| The range is | Action | Cell |
|---|---|---:|
| at or above the bar | **fix** | 2 |
| across it | **investigate**, after the proven ones | 1 |
| 1 point below it, or less | **close call**: fix if the remedy is small, else note | 1 |
| lower | **note** | 1 |

**Hard limit.** `permanent` harm is never only noted, however rare it is or minor the feature. Proven:
fix. Unproven: investigate before the work ships, and if it stays unclear, the owner decides. Cell 2.

**How much to fix.** The smallest remedy that brings harm under the bar: part of the fix, all of it, or
dropping the feature. Dropping a feature, or a fix that costs more than the feature is worth, goes to
the owner.

The report shows the facts behind each number, and groups findings by action.

## What we tested

40 invented problems, written as plain statements with no code. Three models of one maker scored each
twice, in separate sessions, in two ways: today's marks, and the facts above.

| How often two runs agreed on fix or not | Today's marks | Facts and script |
|---|---:|---:|
| First 24 problems | 93% | 95% |
| 16 new problems | 80% | 89% |

- **Scoring a stated problem is not where models differ most.** Two different models agreed about as
  often as one model asked twice. That supports leaving agents the discovery and a script the score.
- **Agreeing is not being right.** With today's marks, all six runs let a dead pay button and an
  unclosable banner over a news site pass as caveats, because people notice them at once. With facts,
  all six said fix.
- **Guesses.** Today's marks sent back a suspicion about duplicate student numbers in four runs of six.
  With facts, five of six said investigate.
- **The first round changed the model.** One run in six for a suspected reactor-cooling failure came
  out as "note" though it was marked permanent, and one more because it was not. The hard limit was
  added for the first kind. The second round tested it on new problems.
- **Owner-set importance did not raise agreement.** It is there because the judgement is the owner's.

**Limits.** One maker's models only. The author wrote the problems, the weights and the reading of the
results. Two outcomes look too mild: a wrong amount shown on every bank transfer was noted in four runs
of six, and uploads lost without a message in all six, mostly where the change was called `supporting`.
With close calls the first is noted in one run. The statements also say who is harmed, which in a real
review is the hard part.

## Before building

1. The owner marks the 40 problems (`2026-12-26-scoring-problems.md`, beside this file) fix,
   investigate or note, without seeing the results. Those answers, not the models' agreement, are what the weights are fitted to.
2. The other two makers' models score the same 40.
3. Past findings from this repository are rescored, as a check on real cases.

If facts do not match the owner's answers better than today's marks do, the change is not built.

## Then measure discovery

Small pieces of code with a known risk, given with no hint. Did the agent name the risk, and follow it
to the right outcome? That is where makers should differ, so it belongs to issue #6, and later decides
who reviews what.

## What the author does with a proof

Run it first, as a failing test where it is about behaviour. If it fails as described, fix it and keep
the test. If not, change nothing for it and give the command and its output to the next review, whose
referee rules again. The author never dismisses a finding alone. Reviewers still run nothing.

## What changes, by pull request

1. **Council:** the facts and the table in `principles.md`, the prompts, the reply and ruling templates,
   `verdict.py`, its tests, and the report. The rule for code that could be removed stays: no
   references is a note, and otherwise the facts decide.
2. **Alien review:** the three briefs, `check.py`, its tests and `SKILL.md`. Until it lands, that skill
   keeps its own marks, so `principles.md` holds both during the change.

The 40 problems and the owner's answers join the tests as facts with an expected action, so a changed
weight shows every decision it moves. Old rulings stay valid with the scorer of their own commit.

## Approaches weighed

- **Facts scored by a script, against a bar (chosen).** Small rater differences rarely move the action.
- **Multiply everything into one number.** Simpler, but it shrinks what is found in minor features
  until nobody looks at it.
- **Keep the marks, and only ask for proof.** The smallest change; it leaves importance out.

## Risks

- The weights are estimates. They change by pull request, with the 40 answers as the check.
- An agent could pick a fact to get the action it wants. Facts can be checked in the code; a mark cannot.
- A real defect that is hard to prove is only investigated. It stays on its own list.
