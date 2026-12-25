# reviewers

Two review skills for coding agents, and the principles they judge against. Call one when a
change feels ready to submit as a pull request; each gives a closed verdict and leaves what
happens next to you.

| | Who reviews | Call it on | It gives |
|---|---|---|---|
| [`council-review`](skills/council-review/SKILL.md) | Subagents of your own session, with fresh context: per value a reviewer, an adversary who defends the code, and a referee who rules | A committed branch or a draft PR | Five cells, one per value, each `0` clear, `1` caveat or `2` to fix; `PASS` or `FIX` |
| [`alien-review`](skills/alien-review/SKILL.md) | Models of other makers than the author's, each in a sandbox: two finders blind to each other, a referee, and a last say | A committed change, or a plan before anything is built from it | Four records, the finders' merged list, and one verdict: ready, fix the work, or rethink the ticket |

Both stand on [`principles.md`](principles.md): one objective, five values in order (effective,
secure, human first, minimal, efficient), a short table of constraints, and one way to score a
finding, S x L x D. A reviewer without them has only taste to go by.

```mermaid
flowchart LR
    P[principles.md] --> C[council-review]
    P --> A[alien-review]
    C --> CV["[e,s,h,m,f] · PASS or FIX"]
    A --> AV["records · ready, fix the work, or rethink the ticket"]
```

Neither skill sets a process: not when to review, not how often, not what a verdict leads to.
The council is the cheaper one; the alien review costs four passes by other models and is there for what
a model does not see in its own work. Running the council first is a sensible order, not a rule.

## Install

Each skill is a folder that stands on its own: its instructions, its scripts and its copy of the
principles. Install one or both.

**Claude Code, as a plugin**, with `<owner>/reviewers` this repository's path on GitHub:

```
/plugin marketplace add <owner>/reviewers
/plugin install reviewers@reviewers
```

**Any agent that reads skills, by copy** (into a repo's `.claude/skills/` or `.agents/skills/`, or
your own `~/.claude/skills/`), from a clone of this repository:

```bash
cp -R reviewers/skills/council-review reviewers/skills/alien-review <your skills folder>/
```

`council-review` needs `git`, `gh`, `python3` and an agent that can start subagents.
`alien-review` needs more: Linux, bubblewrap, and three CLIs signed in, Codex (`codex`), Claude
Code (`claude`) and Antigravity (`agy`), which it calls Astra, Fable and Gemini. No maker reviews its
own model's work: you say who wrote the change, and that decides the reviewers. See its
[setup](skills/alien-review/setup.md).

## The principles in your repo

The skills read the reviewed repo's `.agents/principles.md` as its `main` holds it, and fall back
to their own copy. To make them yours:

```bash
mkdir -p .agents && cp reviewers/principles.md .agents/principles.md
```

Then set your thresholds there: the coverage you hold, the linter you run, what counts as
application code. Keep the values and their order, and the S x L x D rule: the skills' prompts and
scorers are built on them.

Per value, `.agents/reviewers/<ground>.md` (`effective`, `secure`, `human-first`, `minimal`,
`efficient`) extends that council reviewer's charge with the repo's own idioms and invariants.

## What is here

```
principles.md                       the base; each skill carries a copy
skills/council-review/
  SKILL.md                          the council
  templates/                        the shape of a review, a reply, a ruling, the conflicts
  scripts/council-verdict           the scorer: a folder of rulings in, the verdict vector out
skills/alien-review/
  SKILL.md                          the review, its vocabulary and its records
  setup.md                          what the runner needs
  briefs/                           what each pass is told: find, rule, last
  scripts/alien-review              one pass in its sandbox; --check, the records' grammar
tests/                              the scripts' tests
scripts/sync-principles             copies principles.md into each skill
AGENTS.md, CLAUDE.md                for an agent working on this repository
```

## Changing it

```bash
python3 -I -m unittest discover -s tests -p 'test_*.py' -v
bash scripts/sync-principles --check
```

The sandbox's tests need Linux and bubblewrap, and fail without them; CI runs them all.
After a change to `principles.md`, run `bash scripts/sync-principles`.

## Licence

MIT, see [LICENSE](LICENSE).
