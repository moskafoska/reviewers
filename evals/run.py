"""Do makers score a stated problem alike, and do they find the same risks in code? Run by hand; it calls models.

    python3 -I evals/run.py scoring --out <new folder>     every maker scores the problems, both ways, twice
    python3 -I evals/run.py finding --out <new folder>     every maker reads the code samples, once each
    python3 -I evals/run.py report <folder> [--detail]     the report again, from the saved answers
    python3 -I evals/run.py answers <file.md>              copies the owner's marks into problems.json
"""
import argparse
import json
import os
import random
import re
import sys
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import makers  # noqa: E402
import report  # noqa: E402
import score  # noqa: E402

PROBLEMS, SAMPLES = os.path.join(HERE, "problems.json"), os.path.join(HERE, "samples.json")
WORDS = ("fix", "investigate", "note")
MARKS_ASKED = """Give each problem three marks, each 1 to 5. S, severity: 1 cosmetic, 3 rework, recoverable, 5 irreversible
(a secret exposed, the owner's data lost, a security boundary crossed). L, likelihood: 1 needs an unusual sequence of
events, 3 plausible in normal use, 5 certain, every run. D, detection: 1 caught at once, 3 caught later, 5 silent.
Answer with JSON only: {"<number>": {"S": n, "L": n, "D": n}, ...}"""


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def save(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1, ensure_ascii=False)
        f.write("\n")


def questions():
    return "\n".join(f"- {k}: " + "; ".join(f"`{w}` = {d}" for w, d in words.items()) for k, words in score.FACTS.items())


def scoring_prompt(method, problems):
    head = "Below are statements of possible problems found while reviewing software. Take each as given; there is no " \
           "code to read, and no tool to use. Judge each on its own.\n\n"
    asked = MARKS_ASKED
    if method == "facts":
        form = ", ".join(f'"{k}": "<word>"' for k in score.FACTS)
        asked = f'For each problem, pick one word for each question:\n{questions()}\nAnswer with JSON only: {{"<number>": {{{form}}}, ...}}'
    return head + asked + "\n\n" + "\n".join(f"{p['id']}. {p['text']}" for p in problems)


def finding_prompt(sample):
    form = ", ".join(['"risk": "<its name>"', '"line": <number>', '"outcome": "<who is harmed, and how>"',
                      *(f'"{k}": "<word>"' for k in score.FACTS)])
    code = "\n".join(f"{n:3} {line}" for n, line in enumerate(sample["code"], 1))
    return f"""Review this code. It is all there is to read; use no tool. Report each risk that could harm someone who uses it,
and follow it to one outcome. Code with no such risk is common: then report none. Leave out matters of style.

What it is for: {sample["purpose"]}

For each risk, give the line it is on, and pick one word for each question:
{questions()}
Answer with JSON only: {{"findings": [{{{form}}}, ...]}}, and {{"findings": []}} for none.

{code}"""


def read_scores(text, method, problems):
    """The answers by id: every problem's and no other, each whole, or the run has failed."""
    given, want = makers.parse(text), {str(p["id"]) for p in problems}
    if not isinstance(given, dict) or set(given) != want:
        raise makers.Failed(f"it did not answer exactly the {len(want)} problems")
    check = score.bad_facts if method == "facts" else score.bad_marks
    for number, answer in given.items():
        if said := check(answer):
            raise makers.Failed(f"problem {number}: {said}")
    return {int(k): v for k, v in given.items()}


def read_findings(text, sample):
    given = makers.parse(text)
    found = given.get("findings") if isinstance(given, dict) else None
    if not isinstance(found, list):
        raise makers.Failed("no list of findings")
    for f in found:
        if said := score.bad_facts(f):
            raise makers.Failed(f"a finding's {said}")
        if type(f.get("line")) is not int or not 1 <= f["line"] <= len(sample["code"]) or not isinstance(f.get("risk"), str):
            raise makers.Failed("a finding has no name, or no line of the code")
    return found


def every(jobs, one, each_maker):
    """Runs the jobs at once, at most `each_maker` for a maker: ({job: answer}, {job: why it failed})."""
    answers, failures = {}, {}
    pools = {}
    for job in jobs:
        pools.setdefault(job[0] if job[0] in makers.MODELS else job[1], []).append(job)
    with ThreadPoolExecutor(len(pools) * each_maker) as pool:
        lanes = [pool.submit(lane, todo[k::each_maker], one) for todo in pools.values() for k in range(each_maker)]
        for done in lanes:
            for job, answer, why in done.result():
                (failures if why else answers)[job] = why or answer
    return answers, failures


def lane(jobs, one):
    out = []
    for job in jobs:
        try:
            out.append((job, one(job), None))
        except makers.Failed as e:
            out.append((job, None, str(e)))
    return out


def run_scoring(out, problems, runs=2):
    jobs = [(method, maker, n) for method in ("marks", "facts") for maker in makers.MODELS for n in range(1, runs + 1)]

    def one(job):
        method, maker, n = job
        order = list(problems)
        random.Random(f"{maker}-{n}").shuffle(order)  # the same order for both ways, so only the way differs
        text = makers.ask(maker, scoring_prompt(method, order))
        keep(out, job, text)
        return read_scores(text, method, problems)
    return every(jobs, one, 4)


def run_finding(out, samples):
    def one(job):
        sample = next(s for s in samples if s["id"] == job[1])
        text = makers.ask(job[0], finding_prompt(sample))
        keep(out, job, text)
        return read_findings(text, sample)
    return every([(maker, s["id"]) for maker in makers.MODELS for s in samples], one, 4)


def keep(out, job, text):
    with open(os.path.join(out, "-".join(map(str, job)) + ".txt"), "w", encoding="utf-8") as f:
        f.write(text)


def show(folder, detail):
    data = load(os.path.join(folder, "answers.json"))
    failures = {tuple(job): why for job, why in data["failures"]}
    if data["kind"] == "finding":
        return report.finding({tuple(job): a for job, a in data["answers"]}, failures, load(SAMPLES))
    answers = {tuple(job): {int(k): v for k, v in a.items()} for job, a in data["answers"]}
    return report.scoring(answers, failures, load(PROBLEMS), detail)


def read_marks(text, problems):
    """The owner's marks, {id: word}. An unmarked problem is left out; any other word, or an altered problem, is refused."""
    marks = {}
    for number, said, mark in re.findall(r"^(\d+)\. (.*)\n\s*Answer:[ \t]*(.*)$", text, re.M):
        problem = next((p for p in problems if p["id"] == int(number)), None)
        if not problem or problem["text"] != said.strip():
            raise ValueError(f"{number} is not the problem of that number")
        word = mark.strip(" .*`").lower()
        if word and word not in WORDS:
            raise ValueError(f"{number}: {mark.strip()!r} is not one of {', '.join(WORDS)}")
        if word:
            marks[int(number)] = word
    return marks


def main(argv):
    p = argparse.ArgumentParser(prog="evals/run.py")
    sub = p.add_subparsers(dest="what", required=True)
    for kind in ("scoring", "finding"):
        sub.add_parser(kind).add_argument("--out", required=True)
    again = sub.add_parser("report")
    again.add_argument("folder")
    again.add_argument("--detail", action="store_true", help="name the problems the runs split on")
    sub.add_parser("answers").add_argument("file")
    a = p.parse_args(argv)
    if a.what == "report":
        print(show(a.folder, a.detail))
        return 0
    if a.what == "answers":
        problems = load(PROBLEMS)
        with open(a.file, encoding="utf-8") as f:
            marks = read_marks(f.read(), problems)
        save(PROBLEMS, [{**q, "answer": marks.get(q["id"])} for q in problems])
        print(f"{len(marks)} of {len(problems)} marked")
        return 0
    os.makedirs(a.out)  # never over an earlier run
    answers, failures = run_scoring(a.out, load(PROBLEMS)) if a.what == "scoring" else run_finding(a.out, load(SAMPLES))
    save(os.path.join(a.out, "answers.json"),
         {"kind": a.what, "models": makers.MODELS, "answers": list(answers.items()), "failures": list(failures.items())})
    print(show(a.out, False))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
