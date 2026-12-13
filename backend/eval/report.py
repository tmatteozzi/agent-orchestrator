"""Report of the task bank (thesis C1–C3) from the server's run records.

    python -m eval.report --banco eval/banco.json [--salida eval/resultados]

Writes to the output folder:
- corridas.csv       one row per (task, repetition): plan, areas, C1, C2, times…
- calificacion.csv   one row per acceptance criterion of each autonomous run, for
                     the evaluators to fill in "cumple" (1/0, sí/no). Re-running
                     the report keeps what was already graded.
- entregables/       the full output of each run, in Markdown, to grade from.
- resumen.md         C1–C3 against the thesis thresholds, by area and ambiguity,
                     the confusion matrix (P1), times and control checks.
CSV files use ";" and UTF-8 with BOM so Excel opens them as is.
"""

import argparse
import csv
import getpass
import os
import sys
from pathlib import Path

from eval.bank import AREA_LABELS, AREAS, REPETITIONS, BankError, load
from eval.client import DEFAULT_API, Api, ApiError, utf8_output
from eval.metrics import (
    NO_ASSIGNMENT,
    THRESHOLDS,
    C3Result,
    Evaluation,
    Rate,
    Row,
    c3,
    evaluate,
)

SEP = ";"
ENCODING = "utf-8-sig"
GRADES = "calificacion.csv"
GRADE_FIELDS = ["tarea", "repeticion", "run_id", "n", "criterio", "cumple", "nota"]


def b(v: bool | None) -> str:
    return "" if v is None else str(int(v))


def num(v: float | None) -> str:
    return "" if v is None else f"{v:.1f}".replace(".", ",")


def label(area: str) -> str:
    return AREA_LABELS.get(area, area)


def write_csv(path: Path, fields: list[str], rows: list[dict]) -> None:
    with path.open("w", encoding=ENCODING, newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, delimiter=SEP)
        w.writeheader()
        w.writerows(rows)


def read_grades(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(encoding=ENCODING, newline="") as f:
        sample = f.read(4096)
        f.seek(0)
        delimiter = ";" if sample.count(";") >= sample.count(",") else ","
        return list(csv.DictReader(f, delimiter=delimiter))


def runs_rows(ev: Evaluation) -> list[dict]:
    out = []
    for r in ev.rows:
        run = r.run or {}
        nodes = sorted(run.get("nodes", []), key=lambda n: n["position"])
        out.append(
            {
                "tarea": r.task.id,
                "area_principal": r.task.area,
                "areas_aceptables": ",".join(r.task.areas_aceptables),
                "ambiguedad": r.task.ambiguedad,
                "repeticion": r.repetition,
                "intentos": r.attempts,
                "run_id": run.get("id", ""),
                "estado": run.get("status", "pendiente") if r.done else "pendiente",
                "error": run.get("error") or "",
                "origen_plan": run.get("plan_source") or "",
                "areas_asignadas": ",".join(r.areas),
                "nodos_asignados": " | ".join(f"{n['title']} ({n['area']})" for n in nodes),
                "cantidad_nodos": len(nodes),
                "incluye_area_principal": b(r.task.area in r.areas) if r.done else "",
                "c1_asignacion_correcta": b(r.c1),
                "intervencion": b(run.get("intervention")) if r.done else "",
                "c2_autonoma": b(r.c2),
                "duracion_s": num(r.duration),
                "planificacion_s": num(r.planning),
                "modelo": run.get("model", ""),
                "modelo_reportado": run.get("model_reported") or "",
                "huella_equipo": (run.get("graph_hash") or "")[:12],
                "huella_contexto": (run.get("context_hash") or "")[:12],
                "inicio": run.get("started_at", ""),
                "chat_id": run.get("chat_id") or "",
            }
        )
    return out


def grade_rows(ev: Evaluation, previous: list[dict]) -> tuple[list[dict], int]:
    """Rows to grade (criteria of autonomous runs), keeping earlier grades.
    Returns them and how many filled-in grades no longer apply."""
    kept = {(p.get("run_id", ""), str(p.get("n", ""))): p for p in previous}
    out = []
    used = set()
    for r in ev.done:
        if not r.c2:
            continue
        for n, criterion in enumerate(r.task.criterios, start=1):
            key = (r.run["id"], str(n))
            used.add(key)
            old = kept.get(key, {})
            out.append(
                {
                    "tarea": r.task.id,
                    "repeticion": r.repetition,
                    "run_id": r.run["id"],
                    "n": n,
                    "criterio": criterion,
                    "cumple": old.get("cumple", ""),
                    "nota": old.get("nota", ""),
                }
            )
    dropped = sum(
        1 for k, p in kept.items() if k not in used and (p.get("cumple") or "").strip()
    )
    return out, dropped


def deliverable(r: Row) -> str:
    run, t = r.run, r.task
    lines = [
        f"# {t.id} · repetición {r.repetition}",
        "",
        f"**Consigna:** {t.consigna}",
        "",
        f"- Área principal: {label(t.area)} · aceptables: "
        f"{', '.join(label(a) for a in t.areas_aceptables)} · ambigüedad {t.ambiguedad}",
        f"- Estado: {run['status']}"
        + (f" ({run['error']})" if run.get("error") else "")
        + (" · con intervención humana" if run["intervention"] else ""),
        f"- Plan: {run.get('plan_source') or 'sin plan'}"
        + (f" · {run['plan_reason']}" if run.get("plan_reason") else ""),
        f"- C1 asignación correcta: {'sí' if r.c1 else 'no'} · "
        f"C2 autónoma: {'sí' if r.c2 else 'no'}",
        f"- Run: `{run['id']}`",
        "",
        "## Criterios de aceptación",
        "",
        *[f"{n}. [ ] {c}" for n, c in enumerate(t.criterios, start=1)],
        "",
    ]
    if run.get("reply"):
        lines += ["## Respuesta del orquestador", "", run["reply"], ""]
    for n in sorted(run.get("nodes", []), key=lambda n: n["position"]):
        lines += [
            f"## {n['title']} ({label(n['area'])})",
            "",
            f"_Subtarea:_ {n['task'] or '(la consigna completa)'}",
            "",
            n["output"] or "_(sin entregable)_",
            "",
        ]
    if run.get("summary"):
        lines += ["## Resumen del orquestador", "", run["summary"], ""]
    return "\n".join(lines)


def verdict(name: str, value: float | None, provisional: bool = False) -> str:
    if value is None:
        return "—"
    ok = "cumple" if value >= THRESHOLDS[name] else "no cumple"
    return f"{ok} (provisorio)" if provisional else ok


def table(header: list[str], rows: list[list[str]]) -> list[str]:
    return [
        "| " + " | ".join(header) + " |",
        "|" + "|".join("---" for _ in header) + "|",
        *["| " + " | ".join(r) + " |" for r in rows],
    ]


def summary(ev: Evaluation, c3r: C3Result, dropped: int) -> str:
    total = len(ev.rows)
    done = ev.done
    c1, c2 = ev.c1(), ev.c2()
    lines = [
        f"# Resultados del banco: {ev.bank.nombre or 'sin nombre'}",
        "",
        f"Corridas medidas: {len(done)} de {total} "
        f"({len(ev.bank.tareas)} tareas × {ev.repetitions} repeticiones).",
        "",
        "## Hipótesis",
        "",
        *table(
            ["Criterio", "Resultado", "IC 95 % (Wilson)", "Umbral", "Veredicto"],
            [
                ["C1 asignación correcta", str(c1), c1.interval_str(), "≥ 90 %", verdict("C1", c1.value)],
                ["C2 completitud autónoma", str(c2), c2.interval_str(), "≥ 70 %", verdict("C2", c2.value)],
                [
                    "C3 cumplimiento de criterios (corridas autónomas)",
                    str(c3r.rate),
                    c3r.rate.interval_str(),
                    "≥ 85 %",
                    verdict("C3", c3r.rate.value, provisional=not c3r.complete),
                ],
            ],
        ),
        "",
        "C3 cuenta una corrida como cumplida solo si su entregable cumple todos los criterios "
        f"de su tarea. Calificadas: {c3r.runs_graded} de {c3r.runs_expected} corridas autónomas "
        f"({c3r.criteria_graded} de {c3r.criteria_expected} criterios en `{GRADES}`). "
        f"Criterios cumplidos, uno por uno: {c3r.criteria_rate}."
        + (f" {c3r.unparsed} marcas no se entienden (usar 1/0 o sí/no)." if c3r.unparsed else "")
        + (f" {dropped} calificaciones quedaron de corridas que se repitieron." if dropped else ""),
        "",
    ]
    if len(done) < total:
        lines += ["**Faltan corridas:** el resultado no es definitivo.", ""]

    def breakdown(title: str, groups: dict[str, list[Row]], order: list[str]) -> list[str]:
        rows = []
        for key in order:
            g = groups.get(key, [])
            if g:
                rows.append([key, str(len(g)), str(ev.c1(g)), str(ev.c2(g)), str(c3r.of(g))])
        return [
            f"## Por {title}",
            "",
            *table([title.capitalize(), "Corridas", "C1", "C2", "C3"], rows),
            "",
        ]

    lines += breakdown(
        "repetición",
        {str(k): v for k, v in ev.by(lambda r: str(r.repetition)).items()},
        [str(i) for i in range(1, ev.repetitions + 1)],
    )

    lines += breakdown(
        "área",
        {label(k): v for k, v in ev.by(lambda r: r.task.area).items()},
        [label(a) for a in AREAS],
    )
    lines += breakdown("ambigüedad", ev.by(lambda r: r.task.ambiguedad), ["baja", "media", "alta"])

    matrix = ev.confusion()
    cols = [*AREAS, NO_ASSIGNMENT]
    lines += [
        "## Matriz de confusión (P1)",
        "",
        "Filas: área principal esperada. Columnas: áreas asignadas (una corrida cuenta una vez "
        "por cada área distinta que asignó; «sin asignación» = respaldo por palabras clave, "
        "respuesta directa o error antes de planificar).",
        "",
        *table(
            ["Esperada \\ asignada", *[label(c) for c in cols]],
            [
                [label(a), *[str(matrix[a][c]) if matrix[a][c] else "·" for c in cols]]
                for a in AREAS
                if sum(matrix[a].values())
            ],
        ),
        "",
        "## Origen del plan",
        "",
        *table(
            ["Origen", "Corridas"],
            [[k, str(v)] for k, v in ev.plan_sources().most_common()],
        ),
        "",
    ]
    times = ev.durations()
    plans = sorted(p for r in done if (p := r.planning) is not None)
    lines += [
        "## Tiempos",
        "",
        f"- Duración por corrida: mediana {num(times['mediana'])} s · p90 {num(times['p90'])} s · "
        f"máx. {num(times['max'])} s",
        f"- Planificación: mediana {num(plans[len(plans) // 2] if plans else None)} s",
        "",
        "## Variables controladas",
        "",
    ]
    for field, what in [
        ("model_reported", "Modelo informado por la API"),
        ("graph_hash", "Huella del equipo (jerarquía y skills)"),
        ("context_hash", "Huella del contexto inicial"),
    ]:
        values = ev.distinct(field)
        shown = ", ".join(f"`{(k or '—')[:16]}` ×{v}" for k, v in values.most_common())
        flag = "" if len(values) <= 1 else " **← cambió entre corridas**"
        lines.append(f"- {what}: {shown}{flag}")
    lines.append("")
    attempts = sum(max(r.attempts - 1, 0) for r in ev.rows)
    if attempts:
        lines += [f"Intentos repetidos (se mide el último de cada corrida): {attempts}.", ""]
    if ev.extra:
        ids = sorted({f"{r['bank_task_id']}#{r['repetition']}" for r in ev.extra})
        lines += [f"Corridas registradas que no están en este banco (no se cuentan): {', '.join(ids)}.", ""]
    errors = [r for r in done if r.run["status"] == "error"]
    if errors:
        lines += ["## Corridas con error", ""]
        lines += [f"- {r.task.id} · rep. {r.repetition}: {r.run.get('error')}" for r in errors]
        lines.append("")
    return "\n".join(lines)


def build(ev: Evaluation, out: Path) -> tuple[C3Result, int]:
    out.mkdir(parents=True, exist_ok=True)
    rows = runs_rows(ev)
    write_csv(out / "corridas.csv", list(rows[0]), rows)
    grades, dropped = grade_rows(ev, read_grades(out / GRADES))
    write_csv(out / GRADES, GRADE_FIELDS, grades)
    folder = out / "entregables"
    folder.mkdir(exist_ok=True)
    for r in ev.done:
        (folder / f"{r.task.id}_r{r.repetition}.md").write_text(deliverable(r), encoding="utf-8")
    c3r = c3(ev, {(g["run_id"], int(g["n"])): g["cumple"] for g in grades})
    (out / "resumen.md").write_text(summary(ev, c3r, dropped), encoding="utf-8")
    return c3r, dropped


def main(argv: list[str] | None = None, api: Api | None = None) -> int:
    utf8_output()
    p = argparse.ArgumentParser(prog="python -m eval.report", description=__doc__.split("\n")[0])
    p.add_argument("--banco", required=True)
    p.add_argument("--salida", default="eval/resultados")
    p.add_argument("--api", default=os.environ.get("EVAL_API", DEFAULT_API))
    p.add_argument("--email", default=os.environ.get("EVAL_EMAIL"))
    p.add_argument("--repeticiones", type=int, default=REPETITIONS)
    a = p.parse_args(argv)
    if not a.email:
        p.error("falta --email (o la variable EVAL_EMAIL)")
    try:
        bank = load(a.banco)
    except BankError as e:
        raise SystemExit(str(e))
    api = api or Api(a.api)
    try:
        api.login(a.email, os.environ.get("EVAL_PASSWORD") or getpass.getpass(f"Contraseña de {a.email}: "))
        runs = api.runs(bank_only=True)
    except ApiError as e:
        raise SystemExit(f"Error de la API: {e}")
    finally:
        api.close()
    ev = evaluate(bank, runs, a.repeticiones)
    out = Path(a.salida)
    c3r, _ = build(ev, out)
    print(f"{len(ev.done)} de {len(ev.rows)} corridas medidas · C1 {ev.c1()} · C2 {ev.c2()} · C3 {c3r.rate}")
    print(f"Archivos en {out.resolve()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
