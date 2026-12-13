"""C1–C3 from the run records (GET /runs) and the bank. Pure functions, no I/O.

- C1 (asignación correcta): the plan came from the model (not the keyword
  fallback), assigned at least one node, and every assigned node belongs to
  one of the task's acceptable areas. A run that failed before planning counts
  as incorrect.
- C2 (completitud autónoma): the run completed without error and without human
  intervention.
- C3 (criterios de aceptación): share of the autonomous runs whose deliverable
  meets ALL the acceptance criteria of its task, from the evaluators' grades.
  A run counts once every criterion is graded, or as soon as one is not met.

Each (task, repetition) is measured on its latest attempt; earlier attempts
(re-run after an interruption or with --reintentar-errores) are only counted.
"""

import math
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from statistics import median

from eval.bank import AREAS, Bank, Task

INTERRUPTED = "Ejecución interrumpida"
PLANNED_BY_MODEL = {"model", "explicit", "mock"}
NO_ASSIGNMENT = "sin asignación"
THRESHOLDS = {"C1": 0.90, "C2": 0.70, "C3": 0.85}


def ts(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


def seconds(start: str | None, end: str | None) -> float | None:
    a, b = ts(start), ts(end)
    return (b - a).total_seconds() if a and b else None


def latest_attempts(runs: list[dict]) -> tuple[dict[tuple[str, int], dict], Counter]:
    """Latest attempt per (task, repetition), and how many attempts each had."""
    latest: dict[tuple[str, int], dict] = {}
    attempts: Counter = Counter()
    for r in sorted(runs, key=lambda r: ts(r["started_at"])):
        if r.get("bank_task_id") is None or r.get("repetition") is None:
            continue
        key = (r["bank_task_id"], r["repetition"])
        latest[key] = r
        attempts[key] += 1
    return latest, attempts


def needs_run(run: dict | None, retry_errors: bool = False) -> bool:
    """Whether a (task, repetition) still has to be run, given its latest attempt."""
    if run is None or run["status"] == "running":
        return True
    if run["status"] == "error":
        return retry_errors or run.get("error") == INTERRUPTED
    return False


def assigned_areas(run: dict) -> list[str]:
    seen: list[str] = []
    for n in sorted(run.get("nodes", []), key=lambda n: n["position"]):
        if n["area"] not in seen:
            seen.append(n["area"])
    return seen


def assignment_ok(run: dict, task: Task) -> bool:
    nodes = run.get("nodes", [])
    return (
        run.get("plan_source") in PLANNED_BY_MODEL
        and bool(nodes)
        and all(n["area"] in task.areas_aceptables for n in nodes)
    )


def autonomous(run: dict) -> bool:
    return run["status"] == "completed" and not run["intervention"]


@dataclass
class Row:
    task: Task
    repetition: int
    run: dict | None
    attempts: int = 0

    @property
    def done(self) -> bool:
        return self.run is not None and not needs_run(self.run)

    @property
    def c1(self) -> bool | None:
        return assignment_ok(self.run, self.task) if self.done else None

    @property
    def c2(self) -> bool | None:
        return autonomous(self.run) if self.done else None

    @property
    def areas(self) -> list[str]:
        return assigned_areas(self.run) if self.run else []

    @property
    def duration(self) -> float | None:
        return seconds(self.run["started_at"], self.run["finished_at"]) if self.run else None

    @property
    def planning(self) -> float | None:
        return seconds(self.run["started_at"], self.run["planned_at"]) if self.run else None


@dataclass
class Rate:
    hits: int
    total: int

    @property
    def value(self) -> float | None:
        return self.hits / self.total if self.total else None

    def __str__(self) -> str:
        v = self.value
        return "—" if v is None else f"{v:.1%} ({self.hits}/{self.total})".replace(".", ",")

    def interval(self, z: float = 1.96) -> tuple[float, float] | None:
        """Wilson score interval (95 % by default) of the proportion."""
        if not self.total:
            return None
        n, p = self.total, self.hits / self.total
        center = (p + z * z / (2 * n)) / (1 + z * z / n)
        half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
        return max(0.0, center - half), min(1.0, center + half)

    def interval_str(self) -> str:
        ci = self.interval()
        if ci is None:
            return "—"
        return f"{ci[0]:.1%} – {ci[1]:.1%}".replace(".", ",")


def rate(flags: list[bool | None]) -> Rate:
    known = [f for f in flags if f is not None]
    return Rate(sum(known), len(known))


@dataclass
class Evaluation:
    bank: Bank
    repetitions: int
    rows: list[Row]
    extra: list[dict] = field(default_factory=list)  # bank runs for ids/reps not in the bank

    @property
    def done(self) -> list[Row]:
        return [r for r in self.rows if r.done]

    @property
    def missing(self) -> list[Row]:
        return [r for r in self.rows if not r.done]

    def c1(self, rows: list[Row] | None = None) -> Rate:
        return rate([r.c1 for r in (self.done if rows is None else rows)])

    def c2(self, rows: list[Row] | None = None) -> Rate:
        return rate([r.c2 for r in (self.done if rows is None else rows)])

    def by(self, key) -> dict[str, list[Row]]:
        groups: dict[str, list[Row]] = {}
        for r in self.done:
            groups.setdefault(key(r), []).append(r)
        return groups

    def confusion(self) -> dict[str, Counter]:
        """Expected main area → how many runs assigned each area (a run counts
        once per distinct area), or none at all."""
        out = {a: Counter() for a in AREAS}
        for r in self.done:
            areas = r.areas if r.run.get("plan_source") in PLANNED_BY_MODEL else []
            if areas:
                out[r.task.area].update(areas)
            else:
                out[r.task.area][NO_ASSIGNMENT] += 1
        return out

    def plan_sources(self) -> Counter:
        return Counter(r.run.get("plan_source") or "sin plan" for r in self.done)

    def distinct(self, field_name: str) -> Counter:
        return Counter(r.run.get(field_name) for r in self.done)

    def durations(self) -> dict[str, float | None]:
        values = sorted(d for r in self.done if (d := r.duration) is not None)
        if not values:
            return {"mediana": None, "p90": None, "max": None}
        return {
            "mediana": median(values),
            "p90": values[min(len(values) - 1, int(round(0.9 * (len(values) - 1))))],
            "max": values[-1],
        }


def evaluate(bank: Bank, runs: list[dict], repetitions: int) -> Evaluation:
    latest, attempts = latest_attempts(runs)
    rows = [
        Row(task, rep, latest.get((task.id, rep)), attempts[(task.id, rep)])
        for rep in range(1, repetitions + 1)
        for task in bank.tareas
    ]
    known = {(r.task.id, r.repetition) for r in rows}
    extra = [run for key, run in latest.items() if key not in known]
    return Evaluation(bank, repetitions, rows, extra)


# --- C3 -------------------------------------------------------------------

YES = {"1", "si", "sí", "s", "x", "true", "cumple"}
NO = {"0", "no", "n", "false", "no cumple"}


def parse_grade(value: str | None) -> bool | None:
    v = (value or "").strip().lower()
    if v in YES:
        return True
    if v in NO:
        return False
    return None


@dataclass
class C3Result:
    runs_met: int  # autonomous runs that meet every criterion
    runs_graded: int  # autonomous runs with a verdict (all graded, or one not met)
    runs_expected: int  # autonomous runs
    criteria_met: int
    criteria_graded: int
    criteria_expected: int
    unparsed: int = 0  # marks that are neither yes nor no
    per_run: dict = field(default_factory=dict)  # run id → True / False / None

    @property
    def rate(self) -> Rate:
        return Rate(self.runs_met, self.runs_graded)

    @property
    def criteria_rate(self) -> Rate:
        return Rate(self.criteria_met, self.criteria_graded)

    @property
    def complete(self) -> bool:
        return self.runs_expected > 0 and self.criteria_graded == self.criteria_expected

    def of(self, rows: list[Row]) -> Rate:
        verdicts = [self.per_run.get(r.run["id"]) for r in rows if r.c2]
        return rate(verdicts)


def c3(evaluation: Evaluation, grades: dict[tuple[str, int], str]) -> C3Result:
    """grades: (run_id, criterion number starting at 1) → the evaluator's mark."""
    res = C3Result(0, 0, 0, 0, 0, 0)
    for r in evaluation.done:
        if not r.c2:
            continue
        res.runs_expected += 1
        marks = []
        for n in range(1, len(r.task.criterios) + 1):
            res.criteria_expected += 1
            raw = grades.get((r.run["id"], n))
            g = parse_grade(raw)
            if g is None and (raw or "").strip():
                res.unparsed += 1
            if g is not None:
                res.criteria_graded += 1
                res.criteria_met += g
            marks.append(g)
        if False in marks:
            verdict = False
        elif None in marks:
            verdict = None
        else:
            verdict = True
        res.per_run[r.run["id"]] = verdict
        if verdict is not None:
            res.runs_graded += 1
            res.runs_met += verdict
    return res
