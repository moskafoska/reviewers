# A removal is scored by its S·L·D, and carries a count of references

Answers issue #2.

## Why

Today every upheld finding whose fix only removes or simplifies is "to fix", whatever its score.
A stray blank line then weighs the same as a real defect, and each round of fixes leaves new
removals behind, so a run of councils does not converge.

What matters about a removal is what still depends on the thing removed, and whether the program
behaves the same without it. With no reference and no change of behaviour, it is cheap to apply
and no reason to send work back. Otherwise it is a change like any other, and its S·L·D already
says how much it matters.

## The rule

- A removal no longer forces cell 2. Every upheld finding is a blocker (S 5 and L 2 or more),
  fixed (S x L x D of 27 or more) or a caveat. "Or a fix that only removes or simplifies" leaves
  the definition of fixed.
- A ruling that marks a removal states a count of references: `removes_only refs=<n>`.
- The marker is for a fix that leaves what the program does unchanged. A fix that removes a
  condition, a validation, a check or a guard never carries it. (Added after the first council
  on the change: such a removal names nothing, so it would have counted `refs=0`.)
- The count changes no cell. It sorts the report: a caveat marked `removes_only refs=0` is a
  tidy-up.

## The count

- **What is counted:** each place outside the removed lines that names or calls what is removed:
  a caller, an import, a test, a configuration entry, a document, a name looked up as a string.
- **Nothing named is removed** (a blank line, a redundant cast, an unused call): `refs=0`.
- **Who counts:** the referee, by reading and searching the code. It is the referee's word, as
  S, L and D are. The scorer checks the form only.
- **Above zero:** the reason names the referencing places, so the reader sees what the removal
  would break.

## Council-review

Ruling line:

```
- **M1 — UPHELD** — S=1 L=1 D=1 removes_only refs=0 — stray blank line — `a.py:12`
- **M2 — UPHELD** — S=2 L=2 D=2 removes_only refs=3 — inline wrapper; callers b.py:4, c.py:9, c.py:30 — `a.py:40`
```

- `verdict.py`: `refs=<n>` is a non-negative integer and must follow `removes_only`. A
  `removes_only` without it is refused, with a message that says so, and so is a count out of
  form, with its own message. `refs=` anywhere else on the line is refused, as stray score words
  are today. `item_cell` rates on S, L and D alone.
- `templates/ruling.md`: the new form.
- `SKILL.md`: the referee instructions (full and light) say how to count; the cell definitions
  drop the removal clause; the report gains a line:

  ```
  To fix: <id> <file:line> <one line>, per cell-2 item, or "none"
  Known caveats: <id> <file:line> <one line>, per cell-1 item that is not a tidy-up, or "none"; a removal shows its refs
  Tidy-ups: <id> <file:line> <one line>, per tidy-up, or "none"
  ```
- `tests/test_council_verdict.py`: a `refs=0` removal scores 1; a removal with references scores
  by its S·L·D on both sides of 27; a bare `removes_only` is refused; `refs=` in the reason is
  refused.

Two smaller items from the same issue:

- `templates/review.md` and `templates/ruling.md` each gain one comment line: a note that is not
  an item must not start with an id, and a reason must not contain `S=`, `L=`, `D=`,
  `removes_only` or `refs=`.
- `SKILL.md`, at the Focused tier: a Focused council reads only the fixes, so it cannot find what
  the council before it missed; only a Full council on the whole change does.

## Alien-review

Its records keep their form: `S<n> L<n> D<n> = <score>, blocker|fixed|caveat`. No count is added.

- `SKILL.md`, `briefs/rule.md`, `briefs/find.md`: the removal clause leaves "fixed".
- `check.py`: with the clause gone the class follows from the scores, so `fixed` with a score
  under 27 is flagged, as `caveat` with 27 or more is today, unless the scores make it a
  blocker, which has its own flag. Its tests change with it.

## Principles

`principles.md` at the root, then `bash scripts/sync-principles`. One sentence changes.

## Constraints

- A grammar and its checker change in one commit, per skill.
- Each skill stands alone; standard library only.
- The parser stays strict: a line that starts as an item and is not one in form is still refused.

## Not in this change

- Measuring how much of the program can reach the removed code. It needs a call graph per
  language, which the skill cannot carry.
- Loosening the parser for notes that start with an id, or for score words in a reason.
- The report that council subagents could see the orchestrator's conversation.
- Any rule about when a council runs or is skipped. The cell says it: a tidy-up is cell 1.

## Approaches considered

- **A. `removes_only refs=<n>`, count required.** Chosen: the line says what the number is
  about, a referee cannot skip the search, and old rulings are refused, not rescored.
- **B. `refs=<n>` alone.** Shorter, but the number loses its label and every instruction that
  names the marker is reworded for nothing.
- **C. Count optional.** Old rulings would parse and score differently than when written, with
  nothing to show it.
