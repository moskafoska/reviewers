"""What a scoring run or a finding run shows, as text."""
from itertools import combinations
from statistics import mean

import score

ACTIONS = {"facts": score.action, "marks": score.marks_action}


def share(pairs):
    pairs = list(pairs)
    return f"{mean(pairs):.0%} of {len(pairs)}" if pairs else "no pairs"


def agreement(runs, act):
    """How often two runs agree, for one model asked twice and for two makers. `runs` is {(maker, n): {id: answer}}."""
    out = {}
    for label, same in (("same model twice", True), ("different makers", False)):
        pairs = [(p, q) for p, q in combinations(sorted(runs), 2) if (p[0] == q[0]) == same]
        out[label] = [act(runs[p][i]) == act(runs[q][i]) for p, q in pairs for i in runs[p]]
    return out


def is_fix(method):
    return lambda answer: ACTIONS[method](answer) == "fix"


def with_owner(runs, method, problems, part):
    """Whether each run's fix-or-not is the owner's, over the marked problems of one part."""
    marked = [p for p in problems if p["part"] == part and p["answer"]]
    return [is_fix(method)(run[p["id"]]) == (p["answer"] == "fix") for run in runs.values() for p in marked]


def scoring(answers, failures, problems, detail):
    """`answers` is {(method, maker, n): {id: answer}}."""
    lines = [f"Runs: {len(answers)} usable, {len(failures)} failed"]
    lines += [f"  failed: {' '.join(map(str, job))}: {why}" for job, why in failures.items()]
    for method in ("marks", "facts"):
        runs = {job[1:]: a for job, a in answers.items() if job[0] == method}
        if not runs:
            continue
        lines += ["", f"## {method}"]
        for label, pairs in agreement(runs, is_fix(method)).items():
            lines.append(f"fix or not, {label}: {share(pairs)}")
        if method == "facts":
            for label, pairs in agreement(runs, score.action).items():
                lines.append(f"exact action, {label}: {share(pairs)}")
        for key in (score.FACTS if method == "facts" else score.MARKS):
            across = agreement(runs, lambda a: a[key])["different makers"]
            lines.append(f"  same {key}, different makers: {share(across)}")
        for part in ("tune", "check"):
            if own := with_owner(runs, method, problems, part):
                lines.append(f"fix or not, with the owner, {part} problems: {share(own)}")
        if detail:
            lines += split(runs, method, problems)
    if not all(p["answer"] for p in problems):
        lines += ["", "The owner has not marked every problem."]
    return "\n".join(lines)


def split(runs, method, problems):
    """The problems whose action the runs do not agree on, or that differ from the owner's."""
    out = ["problems the runs split on, or that differ from the owner's:"]
    for p in problems:
        acts = {" ".join(map(str, k)): ACTIONS[method](r[p["id"]]) for k, r in sorted(runs.items())}
        wrong = p["answer"] and any((a == "fix") != (p["answer"] == "fix") for a in acts.values())
        if len(set(acts.values())) > 1 or wrong:
            out.append(f"  {p['id']}. [{p['answer'] or 'unmarked'}] {p['text'][:90]}")
            out.append("     " + ", ".join(f"{k}: {a}" for k, a in acts.items()))
    return out


def judge(sample, findings):
    """A maker's findings on one sample: found, unclear or missed, and the findings beside the planted one.
    The line decides which finding is the planted one, and the outcome whether it was followed to the right end."""
    key, state, others = sample["key"], "missed", []
    for f in findings:
        if key and key["from"] - 1 <= f["line"] <= key["to"] + 1:
            state = "found" if state == "found" or f["loss"] in key["loss"] else "unclear"
        else:
            others.append(f)
    return (state if key else "clean" if not findings else "invented"), others


def finding(answers, failures, samples):
    """`answers` is {(maker, sample id): [finding]}."""
    lines = [f"Runs: {len(answers)} usable, {len(failures)} failed"]
    lines += [f"  failed: {' '.join(map(str, job))}: {why}" for job, why in failures.items()]
    for maker in sorted({m for m, _ in answers}):
        lines += ["", f"## {maker}"]
        for s in samples:
            if (maker, s["id"]) not in answers:
                lines.append(f"{s['id']}: no answer")
                continue
            state, others = judge(s, answers[maker, s["id"]])
            lines.append(f"{s['id']}: {state}" + (f", and {len(others)} more to settle by hand" if others and s["key"] else ""))
            shown = others if state in ("found", "clean") else answers[maker, s["id"]]
            lines += [f"    line {f['line']}, {f['loss']}, {score.action(f)}: {f['risk']}" for f in shown]
    return "\n".join(lines)
