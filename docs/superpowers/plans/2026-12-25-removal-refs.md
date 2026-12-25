# Removal References Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A removal is scored by its S·L·D alone, and its ruling carries a count of references that sorts the report.

**Architecture:** The removal clause leaves the definition of "fixed" in the principles. In council-review the marker becomes `removes_only refs=<n>`, which the scorer requires in form and ignores for the cell. In alien-review the records keep their form and the checker starts flagging `fixed` under 27.

**Tech Stack:** Python 3 standard library, `unittest`, Markdown.

**Spec:** `docs/superpowers/specs/2026-12-25-removal-refs-design.md`

## Global Constraints

- Work on a branch named `removal-refs`, cut from `main`.
- A grammar and its checker change in one commit, per skill: Task 1 is one commit, Task 2 is one commit.
- Edit `principles.md` at the root only, then run `bash scripts/sync-principles`.
- Each skill stands alone: no file in one skill names a file outside its folder.
- Standard library only; run Python with `python3 -I`.
- The parser stays strict: a line that starts as an item and is not one in form is still refused.
- No person's name, account, host, path or project in any file.
- Do not commit anything under `docs/superpowers/` while the plan runs. (The owner had both files committed afterwards, with the reviews' changes to the design.)
- Baseline: on a host without Linux and bubblewrap, the 13 tests of `test_sandbox.SandboxTest` fail before this change. Nothing else may fail.

## Review Focus

Each line is pinned by a test in the task named.

- The ruling template's own form (bold, em dashes) with `removes_only refs=0`: scores 1. Task 1.
- `REMOVES_ONLY REFS=0` in capitals: accepted, as the scores are today. Task 1.
- A count that is not a plain non-negative integer (`refs=-1`, `refs=03`, `refs=x`, `refs=`): refused. Task 1.
- `refs=<n>` with no `removes_only` before it: refused. Task 1.
- A DISMISSED line whose reason says `removes_only` or `refs=2`: still accepted, as today. Task 1.
- `fixed` at exactly 27 is not flagged; a blocker scored under 27 is not flagged as "under 27". Task 2.

---

### Task 1: Principles and council-review

**Files:**
- Modify: `principles.md:86-90`, then the two copies by script
- Modify: `skills/council-review/scripts/verdict.py:1-23,38-39,56-60,109-113`
- Modify: `skills/council-review/templates/ruling.md`, `skills/council-review/templates/review.md`
- Modify: `skills/council-review/SKILL.md` (Focused tier, referee instructions full and light, cell definitions, report)
- Test: `tests/test_council_verdict.py`

**Interfaces:**
- Produces: `verdict.item_cell(s: int, l: int, d: int) -> int`. No later task uses it.

- [ ] **Step 1: Replace the two removal tests and add the new ones in `tests/test_council_verdict.py`**

In `test_caveat_blocker_and_removes_only_fixtures`, the minimal ruling becomes
`"Ground: minimal\n- M1: UPHELD S=1 L=1 D=1 removes_only refs=0 dead helper\n"`, its comment
becomes `# A removal with no reference: scored by its S*L*D -> 1`, and the expected vector becomes
`[1, 2, 0, 1, 0]` / `"[1,2,0,1,0]"`. Keep `test_only_the_explicit_removal_marker_changes_the_score`
under the name `test_a_reason_that_says_removes_is_not_the_marker`. Add:

```python
    def cell(self, line, name="minimal-ruling.md"):
        return verdict.parse_text(line, name)[1][verdict.infer_ground_from_name(name)]

    def test_a_removal_is_scored_by_its_sld_whatever_its_refs(self):
        self.assertEqual(1, self.cell("- M1: UPHELD S=1 L=1 D=1 removes_only refs=0 blank line"))
        self.assertEqual(1, self.cell("- M1: UPHELD S=2 L=3 D=4 removes_only refs=3 inline wrapper"))
        self.assertEqual(2, self.cell("- M1: UPHELD S=3 L=3 D=3 removes_only refs=0 dead branch"))
        self.assertEqual(2, self.cell("- M1: UPHELD S=3 L=3 D=3 removes_only refs=12 dead branch"))
        self.assertEqual(2, self.cell("- M1: UPHELD S=5 L=2 D=1 removes_only refs=0 dead check"))

    def test_the_template_form_and_capitals_carry_the_count(self):
        self.assertEqual(1, self.cell("- **M1 — UPHELD** — S=1 L=1 D=1 removes_only refs=0 — blank line — `a.py:12`"))
        self.assertEqual(1, self.cell("- M1: UPHELD S=1 L=1 D=1 REMOVES_ONLY REFS=0 blank line"))

    def test_a_removal_without_its_count_is_refused(self):
        for tail in ("removes_only dead helper", "removes_only — dead helper", "removes_only"):
            with self.assertRaisesRegex(verdict.VerdictError, r"minimal-ruling\.md:1: .*M1.*removes_only without refs=<n>"):
                self.cell(f"- M1: UPHELD S=1 L=1 D=1 {tail}")

    def test_a_count_out_of_form_or_out_of_place_is_refused(self):
        for tail in (
            "removes_only refs=-1 x", "removes_only refs=03 x", "removes_only refs=x", "removes_only refs= x",
            "refs=0 no marker", "removes_only refs=0 — callers, refs=2 more", "— not removes_only, it adds a line",
        ):
            with self.assertRaises(verdict.VerdictError, msg=tail):
                self.cell(f"- M1: UPHELD S=1 L=1 D=1 {tail}")

    def test_a_dismissed_reason_may_name_the_marker(self):
        self.assertEqual(0, self.cell("- M1: DISMISSED it adds a line, so it is not removes_only, refs=2"))

    def test_a_light_ruling_carries_the_count_too(self):
        self.assertEqual(1, verdict.parse_text("- M1: UPHELD S=1 L=1 D=1 removes_only refs=0 x", "light-ruling.md")[1]["minimal"])
```

- [ ] **Step 2: Run them and see them fail**

Run: `python3 -I -m unittest tests.test_council_verdict -v`
Expected: the fixture test and the new tests FAIL or ERROR (the old scorer gives 2, and has no count).

- [ ] **Step 3: Change `verdict.py`**

- `SLD_RE`: the optional tail becomes `(?:\s+(removes_only)\s+refs=(0|[1-9][0-9]*)\b)?`.
- `EXTRA_SCORE`: add `refs\s*[=:]` as a third alternative.
- `item_cell(s, l, d)`: 2 for a blocker or `s * l * d >= 27`, else 1. The marker is no longer a parameter.
- In `parse_text`, where an upheld item's scores match and what follows them starts with
  `removes_only` (any case) with no well-formed `refs=<n>`, raise
  `VerdictError(f"{path}:{lineno}: UPHELD item {item_id}: removes_only without refs=<n>")`.
  Every other stray score word keeps today's message.
- Module docstring: cell 1 is "upheld item with S*L*D < 27, not a blocker"; cell 2 loses "or
  removes/simplifies only"; add one sentence: a ruling that marks a removal states
  `removes_only refs=<n>`, which is held to its form and changes no cell.

- [ ] **Step 4: Run the tests and see them pass**

Run: `python3 -I -m unittest tests.test_council_verdict -v`
Expected: all pass.

- [ ] **Step 5: Change the principle and sync it**

In `principles.md`, the sentence `**Fixed** is S x L x D of 27 or more, or a fix that only removes
or simplifies.` becomes `**Fixed** is S x L x D of 27 or more.` Reflow the paragraph to the file's
line width; change nothing else. Then:

Run: `bash scripts/sync-principles && bash scripts/sync-principles --check`
Expected: no output, exit 0.

- [ ] **Step 6: Change the templates**

`templates/ruling.md`: the UPHELD line's `[removes_only]` becomes `[removes_only refs=<n>]`, and
two comment lines are added after the existing two:

```
<!-- removes_only marks a fix that only removes or simplifies; refs is how many places outside the removed lines name or call what is removed, 0 where nothing named is removed. Above 0, name them in the reason. -->
<!-- A note that is not an item must not start with an id. A reason must not contain S=, L=, D=, removes_only or refs=. -->
```

`templates/review.md`: add at the end:

```
<!-- A line that is not a finding must not start with an id: write "the earlier E3", not "- E3 ...". -->
```

- [ ] **Step 7: Change `skills/council-review/SKILL.md`**

- Full referee instructions: `and append `removes_only` when the fix only removes or simplifies
  code.` becomes:

  ```
  Where the fix only removes or simplifies code, append `removes_only refs=<n>`: n counts every
  place outside the removed lines that names or calls what is removed (a caller, an import, a
  test, a configuration entry, a document, a name looked up as a string). Search for them; where
  nothing named is removed, n is 0. Above 0, name the places in the reason.
  ```
- Light referee instructions: `Include removes_only only for removal or simplification alone.`
  becomes `For removal or simplification alone, append removes_only refs=<n>, n the places
  outside the removed lines that name or call what is removed; above 0, name them.`
- Cell definitions: cell 1 is `caveat: `S*L*D < 27`, not a blocker, recorded in the PR body,
  advances without rebuild`; cell 2 is `blocker `S=5, L>=2`, or `S*L*D >= 27`: must be fixed`.
  Add after them: `A `removes_only` item is scored like any other; its `refs` changes no cell.
  At cell 1 with `refs=0` it is a tidy-up: nothing depends on what it removes.`
- Report block: the caveats line becomes
  `Known caveats: <id> <file:line> <one line>, per cell-1 item that is not a tidy-up, or "none"; a removal shows its refs`
  and a line follows it:
  `Tidy-ups: <id> <file:line> <one line>, per cell-1 `removes_only refs=0` item, or "none"`
- Any other sentence in the file that says where cell-1 items go ("Known caveats") gains "or
  Tidy-ups" where it lists the report's lines; read the file for them.
- Focused tier, after `Any unrelated edit, security-boundary change, or unclear impact makes it
  Full.`: `A Focused council reads only the fixes: what the council before it missed, only a Full
  council on the whole change can find.`

- [ ] **Step 8: Check the wording left behind**

Run: `grep -rn -i "removes_only\|only removes\|simplif" principles.md skills/council-review tests/test_council_verdict.py`
Expected: every hit reads true under the new rule; none says a removal is must-fix.

- [ ] **Step 9: Run the checks and commit**

Run: `python3 -I -m unittest tests.test_council_verdict -v && bash scripts/sync-principles --check`
Expected: all pass.

```bash
git add principles.md skills/council-review skills/alien-review/principles.md tests/test_council_verdict.py
git commit -m "Score a removal by its S·L·D, and count the references to what it removes"
```

---

### Task 2: Alien-review

**Files:**
- Modify: `skills/alien-review/SKILL.md:64-66`, `skills/alien-review/briefs/rule.md:16-18`, `skills/alien-review/briefs/find.md:40-41`
- Modify: `skills/alien-review/scripts/alien_review/check.py:123-132`
- Test: `tests/test_check.py`

**Interfaces:**
- Consumes: nothing from Task 1.

- [ ] **Step 1: Add the failing tests, beside `test_a_caveat_scored_27_or_more_is_flagged`**

```python
    def test_a_fixed_finding_scored_under_27_is_flagged(self):
        fable = FABLE.replace("S1 L1 D1 = 1, caveat", "S2 L3 D4 = 24, fixed")
        self.assertFlag(self.records(fable=fable), "A2: under 27 is a caveat, not fixed (24)")

    def test_fixed_at_27_and_a_blocker_under_27_are_not_flagged_as_under_27(self):
        for scores in ("S3 L3 D3 = 27, fixed", "S5 L2 D1 = 10, blocker"):
            flags = self.records(fable=FABLE.replace("S1 L1 D1 = 1, caveat", scores))
            self.assertFalse(any("under 27" in f for f in flags), flags)
```

If the replaced finding then needs a `Solution:` line for the set to be otherwise well formed,
the first test still holds: it asserts one flag, not the absence of others.

- [ ] **Step 2: Run and see the first fail**

Run: `python3 -I -m unittest tests.test_check -v`
Expected: `test_a_fixed_finding_scored_under_27_is_flagged` FAILS; the second passes already.

- [ ] **Step 3: Add the rule to `check_scores`**

Where `r.disposition == "fixed"` and `score < 27`, append
`f"{r.ident}: under 27 is a caveat, not fixed ({score})"`.

- [ ] **Step 4: Run and see them pass**

Run: `python3 -I -m unittest tests.test_check tests.test_export_request tests.test_proxy -v`
Expected: all pass.

- [ ] **Step 5: Change the three texts**

- `SKILL.md`: `**fixed** (score 27 or more, or its fix only removes or simplifies)` becomes
  `**fixed** (score 27 or more)`.
- `briefs/rule.md`: `**Fixed**: 27 or more, or a fix that only removes or simplifies.` becomes
  `**Fixed**: 27 or more.`
- `briefs/find.md`: the same sentence, the same change.

Reflow each paragraph; change nothing else.

- [ ] **Step 6: Check the wording left behind and commit**

Run: `grep -rn -i "only removes\|simplif" skills/alien-review`
Expected: no hit.

```bash
git add skills/alien-review tests/test_check.py
git commit -m "Alien review: fixed is 27 or more, and the checker holds a record to it"
```

---

### Task 3: The whole change

- [ ] **Step 1: Run the repository's checks**

Run: `python3 -I -m unittest discover -s tests -p 'test_*.py' 2>&1 | grep -E "^(FAIL|ERROR):" | grep -v "test_sandbox.SandboxTest"; bash scripts/sync-principles --check`
Expected: no line printed, exit 0 from the sync check. On Linux with bubblewrap, the full suite passes.

- [ ] **Step 2: Score a folder by hand**

Build a folder with five clear reviews, then replace the minimal one with a review raising `M1`
and `M2` and a ruling:

```
- **M1 — UPHELD** — S=1 L=1 D=1 removes_only refs=0 — stray blank line — `a.py:12`
- **M2 — UPHELD** — S=2 L=2 D=2 removes_only refs=3 — inline wrapper; callers b.py:4, c.py:9, c.py:30 — `a.py:40`
```

Run: `python3 -I skills/council-review/scripts/verdict.py <folder>`
Expected: `[0,0,0,1,0]`. With M1's line ending `removes_only — stray blank line`, expected:
`REFUSED: … removes_only without refs=<n>`.

- [ ] **Step 3: Read the diff against the spec**

Run: `git diff main...HEAD --stat` and read the full diff once. Every section of the spec has its
change; nothing outside the spec changed; no file names a person, host or path.
