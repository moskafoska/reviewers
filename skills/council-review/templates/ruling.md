# <Ground> ruling — referee

> Commit: <sha>

- **<Id>1 — UPHELD** — S=<1-5> L=<1-5> D=<1-5> [removes_only refs=<n>] — <one-line reason> — `path/to/file:123`
- **<Id>2 — DISMISSED** — <one-line reason> — `path/to/file:123`

<!-- In a slice ground's ruling the ids carry the slice: **S2.1 — UPHELD**, in secure-s2-ruling.md. -->
<!-- If a ground has zero findings, write a single line: No findings. -->
<!-- removes_only marks a fix that only removes or simplifies; refs is how many places outside the removed lines name or call what is removed, 0 where nothing named is removed. Above 0, name them in the reason. -->
<!-- Write the marker bare, straight after the scores: `S=1 L=1 D=1 removes_only refs=0 — reason`. The square brackets above only mean it is optional. -->
<!-- A note that is not an item must not start with an id. A reason must not contain S=, L=, D=, removes_only or refs=. -->
