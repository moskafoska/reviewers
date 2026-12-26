# AGENTS.md

This repository publishes two agent skills and the principles they judge against. It is the
skills' source: people install from it, so what `main` holds is what they run.

## What is here

- `principles.md`: the base both skills review against. The objective, five values in order,
  the constraints, and the S x L x D scoring rule.
- `skills/council-review/`: a review by subagents of the author's own session. `SKILL.md` is the
  instructions, `templates/` the shape of each record, `scripts/verdict.py` the scorer that turns
  a folder of rulings into the five-cell verdict.
- `skills/alien-review/`: a review by models outside the author's session. `SKILL.md` is the
  instructions, `briefs/` what each pass is told, `setup.md` what the host needs, and
  `scripts/alien_review/` the runner: `run.py` builds the sandbox and runs one pass, `proxy.py`
  adds the login outside it, `bridge.py` is the sandbox's one way out, `export.py` and
  `request.py` make what a pass reads, `lineup.py` says who reviews by who wrote the change,
  `merge.py` hides who found what from the judges, `records.py` reads the records' names and headers,
  and `check.py` holds a set of records to the grammar.
- `tests/`: the scripts' tests, standard library only.
- `evals/`: the scoring model under trial, and `run.py`, which has each maker's model score invented
  problems and read code samples. Run by hand; it calls models. No skill uses it.
- `.claude-plugin/`: the manifest that makes the repository installable as a Claude Code plugin.
- `README.md`: for the people who install the skills. `CLAUDE.md` loads this file.

## Rules for changing it

- **Each skill stands alone.** Someone may copy one folder and nothing else. A skill never refers
  to a file outside its own folder, and never requires the other skill.
- **`principles.md` has two copies**, one in each skill. Edit the root file only, then run
  `bash scripts/sync-principles`. CI fails where a copy differs.
- **A skill gives a closed result and sets no process.** It defines its records and its verdict
  completely, and leaves when to call it, how often, and what follows a verdict to the caller.
  The step names in the alien review's records (`BUILD-5`, `GOTO SHIP-1`) are vocabulary, explained
  in its `SKILL.md`; the checker and its tests are built on them, so they change together or not
  at all.
- **A grammar and its checker change in one commit**: a brief in `briefs/` with `check.py` and
  `tests/test_check.py`; a template in `templates/` with `verdict.py` and
  `tests/test_council_verdict.py`.
- **The sandbox fails closed.** A change to `run.py`, `proxy.py` or `bridge.py` that lets a pass
  run with less than the whole sandbox is a defect, whatever it makes easier. Its tests fail,
  never skip, where bubblewrap is missing.
- **Nothing personal, nothing private.** No person's name, account, host, path or project in any
  file; no credential, real or sample. The skills must read the same to everyone.
- **Standard library only** in the scripts, run with `python3 -I`; skills call them through
  `bash` or `python3`, never by bare path.

## Checks

```bash
python3 -I -m unittest discover -s tests -p 'test_*.py' -v
bash scripts/sync-principles --check
```

The sandbox's tests need Linux and bubblewrap. CI (`.github/workflows/ci.yml`) runs both commands
on every pull request.
