"""Run the task bank against the API (thesis C1–C3).

    python -m eval.run_bank --banco eval/banco.json

Each (task, repetition) runs once, in a new chat, in evaluation mode (the
organization memory is not updated, so every run starts from the same
context). The server records each run; the script can be stopped (Ctrl+C) and
started again: it skips what already ran and repeats only what was cut off.
Credentials: --email / EVAL_EMAIL and EVAL_PASSWORD (asked if missing).
"""

import argparse
import getpass
import os
import sys
import threading
import time
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait

from eval.bank import AREA_LABELS, REPETITIONS, BankError, Task, load
from eval.client import DEFAULT_API, Api, ApiError, utf8_output
from eval.metrics import INTERRUPTED, latest_attempts, needs_run

MESSAGE_MAX = 20000
_print_lock = threading.Lock()


def say(*parts: object) -> None:
    with _print_lock:
        print(*parts, flush=True)


def check_context(api: Api, wanted: dict[str, str] | None, apply: bool) -> None:
    current = api.context()
    if wanted is None:
        say(
            "Aviso: el banco no define 'contexto'; se usa la memoria actual de la cuenta "
            f"({', '.join(current) or 'vacía'})."
        )
        return
    differs = sorted(
        k for k in set(current) | set(wanted) if current.get(k, "").strip() != wanted.get(k, "")
    )
    if not differs:
        say("Contexto inicial: coincide con el del banco.")
        return
    if not apply:
        raise SystemExit(
            "La memoria de la cuenta no coincide con el 'contexto' del banco "
            f"(secciones: {', '.join(differs)}). Corré con --aplicar-contexto para "
            "reemplazarla por la del banco."
        )
    for key in differs:
        if key in wanted:
            api.put_context(key, wanted[key])
        else:
            api.delete_context(key)
    say(f"Contexto inicial: reemplazadas las secciones {', '.join(differs)} por las del banco.")


def run_one(api: Api, task: Task, rep: int) -> dict:
    """Run one (task, repetition) and mirror it into its chat. Returns a short result."""
    chat_id = api.create_chat(f"[Banco] {task.id} · rep. {rep} · {task.consigna}", task.consigna)
    body = {
        "message": task.consigna,
        "chat_id": chat_id,
        "persist_context": False,
        "bank_task_id": task.id,
        "repetition": rep,
    }
    plan: list[dict] = []
    outputs: dict[str, str] = {}
    result: dict = {"run_id": None, "areas": [], "summary": None, "error": None, "reply": False}
    for ev in api.run(body):
        kind = ev.get("type")
        if kind == "plan":
            result["run_id"] = ev.get("run_id")
            plan = ev.get("nodes", [])
            result["areas"] = [n["area"] for n in plan]
        elif kind == "node_done":
            outputs[ev["node_id"]] = ev.get("text", "")
        elif kind == "summary":
            result["summary"] = ev.get("text", "")
        elif kind == "error":
            result["error"] = ev.get("message") or "Error"
    if not plan and result["summary"] is not None:
        result["reply"] = True
    # The run record is what counts; the chat copy only lets people read the
    # run in the app, so a failure here is just reported.
    try:
        for n in plan:
            if n["id"] in outputs:
                api.append_message(
                    chat_id,
                    role="discipline",
                    content=(outputs[n["id"]] or "(sin respuesta)")[:MESSAGE_MAX],
                    label=n.get("title") or AREA_LABELS.get(n["area"], n["area"]),
                    area=n["area"],
                    status="done",
                )
        closing = result["summary"] or (f"Error: {result['error']}" if result["error"] else None)
        if closing:
            api.append_message(chat_id, role="orchestrator", content=closing[:MESSAGE_MAX])
    except ApiError as e:
        say(f"  (no se pudo copiar la corrida al chat: {e})")
    return result


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        prog="python -m eval.run_bank", description="Corre el banco de tareas contra la API."
    )
    p.add_argument("--banco", required=True, help="archivo JSON del banco")
    p.add_argument("--api", default=os.environ.get("EVAL_API", DEFAULT_API))
    p.add_argument("--email", default=os.environ.get("EVAL_EMAIL"))
    p.add_argument("--repeticiones", type=int, default=REPETITIONS)
    p.add_argument("--solo", help="ids de tarea separados por coma (por defecto, todas)")
    p.add_argument("--paralelo", type=int, default=1, help="corridas simultáneas (1–5)")
    p.add_argument(
        "--reintentar-errores",
        action="store_true",
        help="volver a correr las que terminaron en error (por defecto cuentan como fallo)",
    )
    p.add_argument(
        "--aplicar-contexto",
        action="store_true",
        help="reemplazar la memoria de la cuenta por el 'contexto' del banco",
    )
    p.add_argument(
        "--permitir-mock",
        action="store_true",
        help="correr aunque el backend use el proveedor mock (solo para probar)",
    )
    p.add_argument("--modelo", help="abortar si el backend no usa este modelo")
    p.add_argument("--simular", action="store_true", help="mostrar qué correría, sin correr")
    a = p.parse_args(argv)
    if not 1 <= a.repeticiones <= 100:
        p.error("--repeticiones va de 1 a 100")
    if not 1 <= a.paralelo <= 5:
        p.error("--paralelo va de 1 a 5")
    if not a.email:
        p.error("falta --email (o la variable EVAL_EMAIL)")
    return a


def main(argv: list[str] | None = None, api: Api | None = None) -> int:
    utf8_output()
    a = parse_args(argv)
    try:
        bank = load(a.banco)
    except BankError as e:
        raise SystemExit(str(e))
    for w in bank.warnings():
        say(f"Aviso: {w}")
    tasks = bank.tareas
    if a.solo:
        wanted = {s.strip() for s in a.solo.split(",") if s.strip()}
        unknown = wanted - {t.id for t in tasks}
        if unknown:
            raise SystemExit(f"Tareas que no están en el banco: {', '.join(sorted(unknown))}")
        tasks = [t for t in tasks if t.id in wanted]

    api = api or Api(a.api)
    try:
        password = os.environ.get("EVAL_PASSWORD") or getpass.getpass(f"Contraseña de {a.email}: ")
        api.login(a.email, password)
        ai = api.ai_config()
        say(f"Backend {a.api} · proveedor {ai['provider']} · modelo {ai['model']}")
        if ai["provider"] == "mock" and not a.permitir_mock:
            raise SystemExit(
                "El backend usa el proveedor mock: las corridas no medirían nada. "
                "Configurá AI_PROVIDER en backend/.env (o pasá --permitir-mock para probar)."
            )
        if a.modelo and ai["model"] != a.modelo:
            raise SystemExit(f"El backend usa {ai['model']}, no {a.modelo}.")
        agents = [n for n in api.orchestrator()["nodes"] if n["type"] == "subdiscipline"]
        say(f"Equipo: {len(agents)} agentes.")
        check_context(api, bank.contexto, a.aplicar_contexto)

        latest, _ = latest_attempts(api.runs(bank_only=True))
        todo = [
            (t, rep)
            for rep in range(1, a.repeticiones + 1)
            for t in tasks
            if needs_run(latest.get((t.id, rep)), a.reintentar_errores)
        ]
        total = len(tasks) * a.repeticiones
        say(f"Corridas: {total - len(todo)} de {total} ya hechas, {len(todo)} por correr.")
        if a.simular or not todo:
            for t, rep in todo:
                prev = latest.get((t.id, rep))
                why = "" if prev is None else f" (anterior: {prev['status']} {prev.get('error') or ''})"
                say(f"  {t.id} · rep. {rep}{why}")
            return 0

        counts = {"ok": 0, "error": 0}
        started = time.monotonic()

        def tally(key: str) -> None:
            with _print_lock:
                counts[key] += 1

        def job(i: int, t: Task, rep: int) -> None:
            t0 = time.monotonic()
            try:
                res = run_one(api, t, rep)
            except ApiError as e:
                tally("error")
                say(f"[{i}/{len(todo)}] {t.id} · rep. {rep} ✗ {e}")
                return
            dt = time.monotonic() - t0
            if res["error"]:
                tally("error")
                say(f"[{i}/{len(todo)}] {t.id} · rep. {rep} ✗ {res['error']} ({dt:.0f} s)")
                return
            tally("ok")
            areas = ", ".join(res["areas"]) or "respondió sin asignar"
            say(f"[{i}/{len(todo)}] {t.id} · rep. {rep} ✓ {areas} ({dt:.0f} s)")

        pool = ThreadPoolExecutor(max_workers=a.paralelo)
        futures: set[Future] = {
            pool.submit(job, i, t, rep) for i, (t, rep) in enumerate(todo, start=1)
        }
        try:
            while futures:
                finished, futures = wait(futures, timeout=1, return_when=FIRST_COMPLETED)
                for f in finished:
                    f.result()
        except KeyboardInterrupt:
            pool.shutdown(wait=False, cancel_futures=True)
            say(
                "\nCortando: se esperan las corridas en curso (Ctrl+C de nuevo para salir ya; "
                f"esas quedan como '{INTERRUPTED}' y se repiten al volver a correr)."
            )
            try:
                wait(futures)
            except KeyboardInterrupt:
                os._exit(130)
            return 130
        finally:
            pool.shutdown(wait=True)
        mins = (time.monotonic() - started) / 60
        say(
            f"\nListo en {mins:.1f} min: {counts['ok']} completas, {counts['error']} con error. "
            f"Reporte: python -m eval.report --banco {a.banco}"
        )
        return 0
    except ApiError as e:
        raise SystemExit(f"Error de la API: {e}")
    finally:
        api.close()


if __name__ == "__main__":
    sys.exit(main())
