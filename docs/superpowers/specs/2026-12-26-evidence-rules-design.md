# Design: a finding must show its failure before it sends work back

Status: draft, for the owner's approval. Covers parts 1 and 2 of issue #3.

## Why

A finding forces a fix when its score, S × L × D, reaches 27. The scores are a referee's opinion, and
nothing asks for the failure behind them. In issue #3, 17 of 17 findings were conceded and upheld, one
set of scores described two different outcomes, and a one-point change would have flipped the verdict.

**Goal:** work goes back only for a failure someone can follow or run.
**Not a goal:** fewer findings. Nothing found is hidden, and there is no quota for dismissals.

## What the owner decided

- A finding of 27 or more with no proof is listed as **unproven** and does not force a fix.
- The exception is a leak or a loss of data: it stops the work and goes to the owner, proof or not.
- Reviewers still run nothing. The author runs the proof.
- Both skills get the rule, in two pull requests: the council first, then the alien review.

## The rule

| The referee upholds a finding that is | With proof | Without proof |
|---|---|---|
| a blocker: S 5, L 2 or more | must be fixed | **stops, and goes to the owner** |
| 27 or more | must be fixed | **unproven**: listed on its own, forces nothing |
| under 27 | caveat | caveat; none is asked for |

S 5 already means a harm that cannot be undone: a secret exposed, data lost, a boundary crossed. So the
exception needs no new class.

**A proof has three parts**, each traced to a `file:line`:

- **Start:** the state or input it begins from, which ordinary use can reach.
- **Steps:** what is done, exactly, or the test to write.
- **Result:** what happens, and what should have happened.

Where nothing runs, as with a name, a document or a plan, the same three parts hold: what the reader
has read, what they do next, and what they get wrong. "Hard to follow" alone is not a result.

**The scores describe the proof.** S, L and D are of that one start, those steps and that result. A
finding with two outcomes is scored on the one that scores higher by itself, and the reason names the
other. The worst S of one is never multiplied by the L of the other. A failure that is certain once a
rare condition holds is still rare.

**Agreement is not proof.** The referee reads the code for every finding, conceded ones too. An
adversary who concedes says what existing guard it looked for, and where.

## In the records

Council, `<file>-ruling.md`: under an item of 27 or more, or a blocker, either the three lines of a
proof or one line that says what is missing.

```
- **E1 — UPHELD** — S=4 L=3 D=4 — an empty file is saved over a good one — `store:40`
  Start: a saved file, and a disk with no space left
  Steps: save again; `write` at `store:38` fails, and `store:40` renames the empty file anyway
  Result: the good file is gone and the command reports success; it should fail and keep it
- **E2 — UPHELD** — S=3 L=3 D=3 — two saves at once may mix — `store:52`
  Unproven: no caller found that saves twice at once
```

The scorer refuses such an item with neither, with both, or with a part missing or empty. It reads the
form, not whether the proof is true: that stays the referee's word, until the author runs it.

- The verdict keeps its five cells and its three values. An unproven item is 1; an unproven blocker is 2.
- The report gains two lists: **Unproven**, apart from the caveats, and **For the owner**, the blockers
  with no proof.

Alien review, second pull request: the same lines under a ruling, and a fourth class, `unproven`, beside
`blocker`, `fixed` and `caveat`. The last say may find a proof wanting and lower the finding to
`unproven`. A blocker with no proof still sends the work back, listed for the owner.

## What the author does with a proof

1. Run it before fixing anything, as a test that fails, where the finding is about behaviour.
2. It fails as described: fix it, and the test stays.
3. It does not: change nothing for that finding. Keep the command and its output as a record, and give
   it to the next review, whose referee rules on the finding again with that output in hand.

The author never dismisses a finding alone. With nothing else to fix, that next review is a Focused
council on the same commit, holding only the disputed findings.

## What changes, by pull request

1. **Council:** the reviewer's, adversary's and referee's prompts (full and light), the reply and ruling
   templates, `verdict.py`, its tests, "Apply" and the report. In `principles.md`, one sentence that
   suits both skills at every step: where a review asks for proof, a finding of 27 or more without it is
   recorded as unproven, and does not send work back.
2. **Alien review:** the three briefs, `check.py`, its tests, `SKILL.md`.

Rulings from before the change have no proof lines, so the new scorer refuses them. They stay valid
with the scorer of the commit that made them.

## Tests

- 27 or more with a proof is 2; with `Unproven:` it is 1; with neither, both, or a part missing, refused.
- A blocker is 2 with a proof and with `Unproven:`, and refused with neither.
- Under 27, no line is needed, and one that is there changes nothing.
- Issue #3's two outcomes: 2 × 4 × 1 and 4 × 1 × 5 are both caveats; 4 × 2 × 5 with a proof is 2.
- The shipped template passes the scorer, and a light ruling follows the same rule.

## Approaches weighed

- **Proof lines the scorer checks for (chosen).** A missing proof cannot pass unseen. The records grow.
- **Ask for proof in the prompts only.** Smaller, but nothing notices when a referee skips it.
- **Let reviewers run the code.** The strongest proof, but it means running a branch's code inside a
  review, which both skills rule out.

## Risks

- A real defect that is hard to prove passes as unproven. It is listed on its own, so the owner sees it.
- A referee could write `Unproven:` to avoid work. It must say what is missing, which a reader can judge.
- Reviews get slower and longer, though only findings of 27 or more need a proof.

## Left for later

From issue #3: telling a new defect from one found late, linking the same defect across grounds, and
measuring reviewers on known cases (with issue #6).
