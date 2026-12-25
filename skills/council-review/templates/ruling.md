# <Ground> ruling — referee

> Commit: <sha>

- **<Id>1 — UPHELD** — S=<1-5> L=<1-5> D=<1-5> — <one-line reason> — `path/to/file:123`
- **<Id>2 — UPHELD** — S=<1-5> L=<1-5> D=<1-5> removes_only refs=<n> — <one-line reason> — `path/to/file:123`
- **<Id>3 — DISMISSED** — <one-line reason> — `path/to/file:123`

<!-- In a slice ground's ruling the ids carry the slice: **S2.1 — UPHELD**, in secure-s2-ruling.md. -->
<!-- If a ground has zero findings, write a single line: No findings. -->
<!-- removes_only marks a fix that only removes or simplifies and leaves what the program does unchanged; a fix that removes a condition, a validation, a check or a guard never carries it. refs is how many places outside the removed lines name or call what is removed, 0 where nothing named is removed. Above 0, name them in the reason. -->
<!-- Write the marker as the UPHELD line that carries it shows, bare and straight after the scores: the scorer reads it by its form and refuses it anywhere else. -->
<!-- A note that is not an item must not start with an id. A reason must not contain S=, L=, D=, removes_only or refs=. -->
