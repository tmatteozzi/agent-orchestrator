import csv
import json
from pathlib import Path

import pytest

from app.config import settings
from eval import load_flow, metrics, report, run_bank
from eval.bank import BankError, load
from eval.client import Api
from tests.test_orchestrator import auth, edge, node, put, register, root

EXAMPLE = Path(__file__).resolve().parent.parent / "eval" / "banco.ejemplo.json"
AREAS = ["marketing", "legal", "crm", "bm", "cx", "ac"]


@pytest.fixture(autouse=True)
def _mock(monkeypatch):
    monkeypatch.setattr(settings, "AI_MOCK_DELAY_SCALE", 0)
    monkeypatch.setattr(settings, "AI_PROVIDER", "mock")


def write_bank(tmp_path, data):
    p = tmp_path / "banco.json"
    p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return p


def example():
    return json.loads(EXAMPLE.read_text(encoding="utf-8"))


# --- bank -------------------------------------------------------------------


def test_example_bank_is_valid():
    bank = load(EXAMPLE)
    assert [t.area for t in bank.tareas] == AREAS
    warnings = bank.warnings()
    assert len(warnings) == 6 and all("la tesis fija 10" in w for w in warnings)


@pytest.mark.parametrize(
    "change, message",
    [
        (lambda d: d["tareas"].append(dict(d["tareas"][0])), "ids de tarea repetidos"),
        (lambda d: d["tareas"][0].update(areas_aceptables=["legal"]), "areas_aceptables"),
        (lambda d: d["tareas"][0].update(area="ventas"), "tareas.0.area"),
        (lambda d: d["tareas"][0].update(criterios=["ok", "  "]), "criterio vacío"),
        (lambda d: d["tareas"][0].update(criterios=[]), "tareas.0.criterios"),
        (lambda d: d["tareas"][0].update(consigna="   "), "consigna"),
        (lambda d: d["tareas"][0].update(ambiguedad="muy alta"), "ambiguedad"),
        (lambda d: d["tareas"][0].update(id="LEG 01"), "tareas.0.id"),
        (lambda d: d.update(contexto={"ventas": "x"}), "secciones de contexto desconocidas"),
        (lambda d: d.update(contexto={"org": "x" * 6001}), "más de 6000"),
        (lambda d: d.update(tareas=[]), "tareas"),
    ],
)
def test_bank_errors(tmp_path, change, message):
    data = example()
    change(data)
    with pytest.raises(BankError, match=message):
        load(write_bank(tmp_path, data))


def test_bank_file_errors(tmp_path):
    with pytest.raises(BankError, match="No existe"):
        load(tmp_path / "no.json")
    (tmp_path / "roto.json").write_text("{", encoding="utf-8")
    with pytest.raises(BankError, match="no es JSON"):
        load(tmp_path / "roto.json")


# --- metrics ----------------------------------------------------------------


def rec(task, rep, *, minute=0, status="completed", source="model", areas=("legal",), **kw):
    return {
        "id": f"{task}-{rep}-{minute}",
        "bank_task_id": task,
        "repetition": rep,
        "status": status,
        "error": kw.pop("error", None),
        "plan_source": source,
        "intervention": kw.pop("intervention", False),
        "started_at": f"2026-12-09T10:{minute:02d}:00+00:00",
        "planned_at": f"2026-12-09T10:{minute:02d}:02+00:00",
        "finished_at": f"2026-12-09T10:{minute:02d}:30+00:00",
        "nodes": [
            {"position": i, "area": a, "title": a, "task": "t", "output": "o"}
            for i, a in enumerate(areas)
        ],
        **kw,
    }


def two_task_bank(tmp_path):
    data = example()
    data["tareas"] = [data["tareas"][1], data["tareas"][5]]  # LEG-01, AC-01 (ac|marketing)
    return load(write_bank(tmp_path, data))


def test_needs_run():
    assert metrics.needs_run(None)
    assert metrics.needs_run({"status": "running"})
    assert not metrics.needs_run({"status": "completed"})
    assert not metrics.needs_run({"status": "error", "error": "cuota agotada"})
    assert metrics.needs_run({"status": "error", "error": "cuota agotada"}, retry_errors=True)
    assert metrics.needs_run({"status": "error", "error": metrics.INTERRUPTED})


def test_metrics(tmp_path):
    bank = two_task_bank(tmp_path)
    runs = [
        rec("LEG-01", 1, minute=1, status="error", error=metrics.INTERRUPTED),  # superseded
        rec("LEG-01", 1, minute=2, areas=("legal", "legal")),  # ok, autonomous
        rec("LEG-01", 2, minute=3, source="fallback"),  # fallback: C1 wrong
        rec("AC-01", 1, minute=4, areas=("ac", "marketing"), intervention=True),  # C2 no
        rec("AC-01", 2, minute=5, areas=("ac", "legal")),  # legal not acceptable
        rec("AC-01", 3, minute=6, source="reply", areas=()),  # reply: C1 wrong, C2 ok
        rec("LEG-01", 3, minute=7, status="error", error="se cortó", source=None, areas=()),
    ]
    ev = metrics.evaluate(bank, runs, repetitions=3)
    rows = {(r.task.id, r.repetition): r for r in ev.rows}
    assert rows[("LEG-01", 1)].attempts == 2 and rows[("LEG-01", 1)].c1
    assert [rows[k].c1 for k in [("LEG-01", 2), ("AC-01", 1), ("AC-01", 2), ("AC-01", 3)]] == [
        False,
        True,
        False,
        False,
    ]
    assert rows[("LEG-01", 3)].c1 is False and rows[("LEG-01", 3)].c2 is False
    assert rows[("AC-01", 1)].c2 is False
    assert rows[("LEG-01", 1)].duration == 30 and rows[("LEG-01", 1)].planning == 2
    assert str(ev.c1()) == "33,3% (2/6)"
    assert str(ev.c2()) == "66,7% (4/6)"
    assert ev.missing == []
    m = ev.confusion()
    assert m["legal"] == {"legal": 1, metrics.NO_ASSIGNMENT: 2}  # fallback + error
    assert m["ac"] == {"ac": 2, "marketing": 1, "legal": 1, metrics.NO_ASSIGNMENT: 1}
    assert ev.plan_sources() == {"model": 3, "fallback": 1, "reply": 1, "sin plan": 1}

    # C3 only over autonomous runs: LEG-01#1, LEG-01#2, AC-01#2, AC-01#3. A run
    # meets C3 only if every criterion is met.
    grades = {
        ("LEG-01-1-2", 1): "1",
        ("LEG-01-1-2", 2): "sí",
        ("LEG-01-1-2", 3): "no",  # one criterion not met: the run fails
        ("LEG-01-2-3", 1): "quizás",  # unreadable, rest ungraded: no verdict yet
        ("AC-01-2-5", 1): "1",
        ("AC-01-2-5", 2): "x",  # all met
        ("AC-01-3-6", 1): "0",  # fails even with criterion 2 ungraded
        ("AC-01-1-4", 1): "1",  # not autonomous: ignored
    }
    r = metrics.c3(ev, grades)
    assert (r.runs_met, r.runs_graded, r.runs_expected) == (1, 3, 4)
    assert (r.criteria_met, r.criteria_graded, r.criteria_expected, r.unparsed) == (4, 6, 10, 1)
    assert r.per_run == {"LEG-01-1-2": False, "LEG-01-2-3": None, "AC-01-2-5": True, "AC-01-3-6": False}
    assert str(r.rate) == "33,3% (1/3)" and not r.complete
    assert str(r.of([rows[("AC-01", 2)], rows[("AC-01", 3)], rows[("AC-01", 1)]])) == "50,0% (1/2)"


def test_wilson_interval():
    low, high = metrics.Rate(9, 10).interval()
    assert round(low, 3) == 0.596 and round(high, 3) == 0.982
    assert metrics.Rate(0, 0).interval() is None and metrics.Rate(0, 0).interval_str() == "—"
    assert metrics.Rate(10, 10).interval()[1] == 1.0


def test_missing_and_extra_runs(tmp_path):
    bank = two_task_bank(tmp_path)
    ev = metrics.evaluate(bank, [rec("LEG-01", 1), rec("XX-99", 1)], repetitions=1)
    assert [(r.task.id, r.c1) for r in ev.missing] == [("AC-01", None)]
    assert [r["bank_task_id"] for r in ev.extra] == ["XX-99"]
    assert str(ev.c1()) == "100,0% (1/1)"


# --- API --------------------------------------------------------------------


def test_ai_config(client, monkeypatch):
    assert client.get("/orchestrator/ai").status_code == 401
    t = register(client)
    assert client.get("/orchestrator/ai", headers=auth(t)).json() == {
        "provider": "mock",
        "model": "mock",
    }
    monkeypatch.setattr(settings, "AI_PROVIDER", "openai")
    monkeypatch.setattr(settings, "OPENAI_MODEL", "gpt-6.1-terra")
    assert client.get("/orchestrator/ai", headers=auth(t)).json() == {
        "provider": "openai",
        "model": "gpt-6.1-terra",
    }


# --- scripts end to end (mock provider) ---------------------------------------


@pytest.fixture
def team(client, monkeypatch):
    token = register(client, "banco@example.com")
    put(
        client,
        token,
        [root(), *[node(a, area=a, title=a.upper()) for a in AREAS]],
        [edge(f"e{a}", "orchestrator", a) for a in AREAS],
    )
    monkeypatch.setenv("EVAL_PASSWORD", "supersecret")
    return token


def api_for(client):
    api = Api()
    api.http.close()
    api.http = client
    api.close = lambda: None  # the TestClient is shared by the whole test
    return api


def scripted(client, argv, module=run_bank):
    return module.main(["--email", "banco@example.com", *argv], api=api_for(client))


def test_run_bank_and_report(client, team, tmp_path, capsys):
    bank = str(EXAMPLE)
    with pytest.raises(SystemExit, match="proveedor mock"):
        scripted(client, ["--banco", bank])
    with pytest.raises(SystemExit, match="no coincide con el 'contexto'"):
        scripted(client, ["--banco", bank, "--permitir-mock"])
    with pytest.raises(SystemExit, match="no gpt-6.1-terra"):
        scripted(client, ["--banco", bank, "--permitir-mock", "--modelo", "gpt-6.1-terra"])

    args = ["--banco", bank, "--permitir-mock", "--aplicar-contexto", "--repeticiones", "2"]
    assert scripted(client, [*args, "--simular"]) == 0
    assert "0 de 12 ya hechas, 12 por correr" in capsys.readouterr().out
    assert client.get("/runs", headers=auth(team)).json() == []

    assert scripted(client, args) == 0
    out = capsys.readouterr().out
    assert "[12/12]" in out and "12 completas, 0 con error" in out

    recorded = client.get("/runs", headers=auth(team)).json()
    assert len(recorded) == 12
    assert {(r["bank_task_id"], r["repetition"]) for r in recorded} == {
        (t, rep) for t in ["MKT-01", "LEG-01", "CRM-01", "BM-01", "CX-01", "AC-01"] for rep in (1, 2)
    }
    assert all(not r["persist_context"] and r["status"] == "completed" for r in recorded)
    assert len({r["chat_id"] for r in recorded}) == 12
    assert len({r["context_hash"] for r in recorded}) == 1
    ctx = client.get("/orchestrator/context", headers=auth(team)).json()
    assert [(c["key"], c["content"]) for c in ctx] == [("org", example()["contexto"]["org"])]

    # The run is readable in its chat: request, one message per node, summary.
    first = recorded[0]
    chat = client.get(f"/chats/{first['chat_id']}", headers=auth(team)).json()
    assert chat["title"].startswith(f"[Banco] {first['bank_task_id']} · rep. 1")
    assert [m["role"] for m in chat["messages"]] == [
        "user",
        *["discipline"] * len(first["nodes"]),
        "orchestrator",
    ]
    assert chat["messages"][-1]["content"] == first["summary"]

    # Running again skips what is done.
    assert scripted(client, args) == 0
    assert "12 de 12 ya hechas, 0 por correr" in capsys.readouterr().out
    assert len(client.get("/runs", headers=auth(team)).json()) == 12

    out_dir = tmp_path / "resultados"
    report_args = ["--banco", bank, "--repeticiones", "2", "--salida", str(out_dir)]
    assert scripted(client, report_args, module=report) == 0
    assert "12 de 12 corridas medidas" in capsys.readouterr().out

    def read(name):
        with (out_dir / name).open(encoding="utf-8-sig", newline="") as f:
            return list(csv.DictReader(f, delimiter=";"))

    rows = read("corridas.csv")
    assert len(rows) == 12 and {r["c2_autonoma"] for r in rows} == {"1"}
    assert {r["origen_plan"] for r in rows} == {"mock"}
    grades = read("calificacion.csv")
    criteria = sum(len(t["criterios"]) for t in example()["tareas"]) * 2
    assert len(grades) == criteria and {g["cumple"] for g in grades} == {""}
    assert len(list((out_dir / "entregables").glob("*.md"))) == 12
    md = (out_dir / "entregables" / "LEG-01_r1.md").read_text(encoding="utf-8")
    assert "Redactá la política de cancelación" in md and "1. [ ] Indica el plazo" in md
    summary = (out_dir / "resumen.md").read_text(encoding="utf-8")
    assert "Calificadas: 0 de 12 corridas autónomas (0 de 28 criterios" in summary
    assert "## Por repetición" in summary and "IC 95 %" in summary
    assert "cambió entre corridas" not in summary

    # Evaluators grade some criteria; the report keeps them and uses them.
    grades[0]["cumple"], grades[0]["nota"] = "1", "bien"
    grades[1]["cumple"] = "no"
    with (out_dir / "calificacion.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(grades[0]), delimiter=";")
        w.writeheader()
        w.writerows(grades)
    assert scripted(client, report_args, module=report) == 0
    assert "C3 0,0% (0/1)" in capsys.readouterr().out  # criterion 2 not met: the run fails
    kept = read("calificacion.csv")
    assert (kept[0]["cumple"], kept[0]["nota"], kept[1]["cumple"]) == ("1", "bien", "no")
    assert "Calificadas: 1 de 12 corridas autónomas (2 de 28 criterios" in (
        out_dir / "resumen.md"
    ).read_text(encoding="utf-8")


def test_run_bank_counts_failed_runs(client, team, monkeypatch, capsys):
    from tests.test_runs import Scripted, real

    real(monkeypatch, Scripted("no es json", fail=True))
    args = ["--banco", str(EXAMPLE), "--aplicar-contexto", "--solo", "LEG-01", "--repeticiones", "1"]
    assert scripted(client, args) == 0
    assert "0 completas, 1 con error" in capsys.readouterr().out
    [r] = client.get("/runs", headers=auth(team)).json()
    assert (r["status"], r["plan_source"], r["error"]) == ("error", "fallback", "se cortó")

    # An error counts as a result: not run again unless asked.
    assert scripted(client, args) == 0
    assert "1 de 1 ya hechas" in capsys.readouterr().out
    real(monkeypatch, Scripted(json.dumps({"reason": "r", "assignments": [{"node_id": "legal", "task": "t"}]})))
    assert scripted(client, [*args, "--reintentar-errores"]) == 0
    assert "1 completas" in capsys.readouterr().out
    latest = client.get("/runs", headers=auth(team)).json()
    assert [(r["status"], r["plan_source"]) for r in latest] == [
        ("error", "fallback"),
        ("completed", "model"),
    ]
    ev = metrics.evaluate(load(EXAMPLE), latest, repetitions=1)
    [row] = [r for r in ev.rows if r.task.id == "LEG-01"]
    assert row.attempts == 2 and row.c1 and row.c2


def test_run_bank_rejects_unknown_tasks(client, team):
    with pytest.raises(SystemExit, match="no están en el banco: ZZ-1"):
        scripted(client, ["--banco", str(EXAMPLE), "--solo", "ZZ-1"])


# --- the evaluation's bank and reference flow ---------------------------------

BANK = EXAMPLE.parent / "banco.json"
FLOW = EXAMPLE.parent / "flujo_referencia.json"
PREFIX = {"marketing": "MKT", "legal": "LEG", "crm": "CRM", "bm": "BM", "cx": "CX", "ac": "AC"}


def test_bank_follows_the_thesis_design():
    bank = load(BANK)
    assert len(bank.tareas) == 60 and bank.warnings() == []
    assert set(bank.contexto) == {"org"}
    for t in bank.tareas:
        assert t.id.startswith(PREFIX[t.area] + "-")
        assert len(t.criterios) >= 3 or t.ambiguedad != "baja", t.id
        if t.ambiguedad == "alta":  # could reasonably go to two or more areas
            assert len(t.areas_aceptables) >= 2, t.id
    per_area = {}
    for t in bank.tareas:
        per_area.setdefault(t.area, []).append(t.ambiguedad)
    assert all(sorted(v) == ["alta"] * 3 + ["baja"] * 4 + ["media"] * 3 for v in per_area.values())


def test_reference_flow():
    flow = load_flow.load(FLOW)
    assert len(flow.nodos) == 14 and len(flow.leads) == 6
    assert sorted(n.area for n in flow.leads) == sorted(AREAS)
    assert set(flow.skills_por_area) == set(AREAS)
    assert all(len(flow.skills_for(n)) == (2 if n.lider else 1) for n in flow.nodos)


@pytest.mark.parametrize(
    "change, message",
    [
        # The last node (a specialist) is replaced, so the count stays at 14.
        (lambda d: d["nodos"].__setitem__(-1, {"id": "x", "area": "crm", "titulo": "X", "lider": "crm-automatizaciones"}), "dos niveles"),
        (lambda d: d["nodos"].__setitem__(-1, {"id": "x", "area": "legal", "titulo": "X", "lider": "crm"}), "del área de su líder"),
        (lambda d: d["nodos"].__setitem__(-1, {"id": "x", "area": "legal", "titulo": "X", "lider": "nadie"}), "no existe"),
        (lambda d: d["nodos"].__setitem__(-1, dict(d["nodos"][0])), "repetidos"),
        (lambda d: d["nodos"].append({"id": "n15", "area": "cx", "titulo": "N"}), "at most 14"),
    ],
)
def test_flow_errors(tmp_path, change, message):
    data = json.loads(FLOW.read_text(encoding="utf-8"))
    change(data)
    p = tmp_path / "flujo.json"
    p.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(load_flow.FlowError, match=message):
        load_flow.load(p)


def test_load_flow_and_run_the_bank(client, team, capsys):
    args = ["--flujo", str(FLOW)]
    assert scripted(client, args, module=load_flow) == 0
    assert "6 líderes y 8 especialistas (14 agentes), 22 skills" in capsys.readouterr().out
    orch = client.get("/orchestrator", headers=auth(team)).json()
    nodes = {n["id"]: n for n in orch["nodes"] if n["type"] == "subdiscipline"}
    assert len(nodes) == 14 and "marketing" not in nodes  # the team fixture's nodes are gone
    assert [s["name"] for s in nodes["mkt-email"]["skills"]] == ["creador-de-marketing", "foco-email-marketing"]
    assert {(e["source"], e["target"]) for e in orch["edges"]} >= {("orchestrator", "mkt"), ("mkt", "mkt-email")}

    # Loading again leaves the same team (no duplicated skills).
    assert scripted(client, args, module=load_flow) == 0
    orch = client.get("/orchestrator", headers=auth(team)).json()
    assert sum(len(n["skills"]) for n in orch["nodes"]) == 22

    # The whole bank runs on it (mock), every task once.
    run_args = ["--banco", str(BANK), "--permitir-mock", "--aplicar-contexto", "--repeticiones", "1", "--paralelo", "1"]
    assert scripted(client, run_args) == 0
    assert "60 completas, 0 con error" in capsys.readouterr().out
    recorded = client.get("/runs", headers=auth(team)).json()
    assert len(recorded) == 60 and len({r["graph_hash"] for r in recorded}) == 1

    # Once the bank ran, the team can't be swapped by accident.
    with pytest.raises(SystemExit, match="ya tiene 60 corridas del banco"):
        scripted(client, args, module=load_flow)
    assert scripted(client, [*args, "--forzar"], module=load_flow) == 0
