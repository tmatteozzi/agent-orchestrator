"""Task bank: format, validation and loading.

The bank is a JSON file written before any run (the thesis fixes the expected
areas and the acceptance criteria in advance):

    {
      "nombre": "Banco de tareas v1",
      "contexto": {"org": "Perfil de la startup ficticia…", "marketing": "…"},
      "tareas": [
        {
          "id": "LEG-01",
          "area": "legal",
          "areas_aceptables": ["legal"],
          "ambiguedad": "baja",
          "consigna": "Redactá los términos y condiciones de nuestra app",
          "criterios": ["Incluye una cláusula de limitación de responsabilidad", "…"]
        }
      ]
    }

`area` is the task's main area (the bank keeps 10 per area); `areas_aceptables`
is the set every assigned node must belong to for the assignment to be correct.
`contexto` (optional) is the organization memory every run must start from.
"""

import json
from collections import Counter
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, ValidationError, field_validator, model_validator

from app.ai.context import MAX_CHARS, SECTIONS
from app.ai.prompts import AREA_LABELS

AREAS = tuple(AREA_LABELS)  # marketing, legal, crm, bm, cx, ac
TASKS_PER_AREA = 10
REPETITIONS = 3

Area = Literal["marketing", "legal", "crm", "bm", "cx", "ac"]


class Task(BaseModel):
    id: str = Field(min_length=1, max_length=32, pattern=r"^[A-Za-z0-9_.-]+$")
    area: Area
    areas_aceptables: list[Area] = Field(min_length=1)
    ambiguedad: Literal["baja", "media", "alta"]
    consigna: str = Field(min_length=1, max_length=20000)
    criterios: list[str] = Field(min_length=1)

    @field_validator("consigna")
    @classmethod
    def _strip(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("la consigna está vacía")
        return v

    @field_validator("criterios")
    @classmethod
    def _criteria(cls, v: list[str]) -> list[str]:
        v = [c.strip() for c in v]
        if any(not c for c in v):
            raise ValueError("hay un criterio vacío")
        return v

    @model_validator(mode="after")
    def _main_area_accepted(self) -> "Task":
        if len(set(self.areas_aceptables)) != len(self.areas_aceptables):
            raise ValueError("areas_aceptables tiene áreas repetidas")
        if self.area not in self.areas_aceptables:
            raise ValueError("el área principal tiene que estar en areas_aceptables")
        return self


class Bank(BaseModel):
    nombre: str = ""
    version: str = ""
    contexto: dict[str, str] | None = None
    tareas: list[Task] = Field(min_length=1)

    @field_validator("contexto")
    @classmethod
    def _context(cls, v: dict[str, str] | None) -> dict[str, str] | None:
        if v is None:
            return None
        unknown = sorted(set(v) - set(SECTIONS))
        if unknown:
            raise ValueError(
                f"secciones de contexto desconocidas: {unknown} (válidas: {list(SECTIONS)})"
            )
        out = {k: c.strip() for k, c in v.items() if c.strip()}
        long = [k for k, c in out.items() if len(c) > MAX_CHARS]
        if long:
            raise ValueError(f"secciones de contexto de más de {MAX_CHARS} caracteres: {long}")
        return out

    @model_validator(mode="after")
    def _unique_ids(self) -> "Bank":
        dupes = [i for i, n in Counter(t.id for t in self.tareas).items() if n > 1]
        if dupes:
            raise ValueError(f"ids de tarea repetidos: {dupes}")
        return self

    def warnings(self) -> list[str]:
        """Departures from the thesis design that don't block a (pilot) run."""
        out = []
        per_area = Counter(t.area for t in self.tareas)
        for area in AREAS:
            if per_area[area] != TASKS_PER_AREA:
                out.append(
                    f"{AREA_LABELS[area]}: {per_area[area]} tareas (la tesis fija {TASKS_PER_AREA})"
                )
        if not self.contexto:
            out.append("el banco no define 'contexto': no se puede verificar el contexto inicial")
        return out


class BankError(Exception):
    pass


def load(path: str | Path) -> Bank:
    path = Path(path)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as e:
        raise BankError(f"No existe el banco {path}") from e
    except json.JSONDecodeError as e:
        raise BankError(f"{path} no es JSON válido: {e}") from e
    try:
        return Bank.model_validate(data)
    except ValidationError as e:
        lines = []
        for err in e.errors():
            loc = ".".join(str(x) for x in err["loc"])
            lines.append(f"  {loc}: {err['msg']}")
        raise BankError(f"Banco inválido ({path}):\n" + "\n".join(lines)) from e


def export_csv(bank: Bank, path: str | Path) -> None:
    """The bank as a spreadsheet (Anexo A): one row per task, criteria numbered."""
    import csv

    with Path(path).open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["id", "area_principal", "areas_aceptables", "ambiguedad", "consigna", "criterios"])
        for t in bank.tareas:
            w.writerow(
                [
                    t.id,
                    AREA_LABELS[t.area],
                    ", ".join(AREA_LABELS[a] for a in t.areas_aceptables),
                    t.ambiguedad,
                    t.consigna,
                    "\n".join(f"{n}. {c}" for n, c in enumerate(t.criterios, start=1)),
                ]
            )


if __name__ == "__main__":
    import argparse
    import sys

    p = argparse.ArgumentParser(
        prog="python -m eval.bank", description="Valida el banco y lo exporta a una planilla."
    )
    p.add_argument("--banco", required=True)
    p.add_argument("--csv", help="archivo de salida (por ejemplo, eval/banco.csv)")
    a = p.parse_args()
    try:
        b = load(a.banco)
    except BankError as e:
        sys.exit(str(e))
    print(f"{a.banco}: {len(b.tareas)} tareas válidas.")
    for w in b.warnings():
        print(f"Aviso: {w}")
    if a.csv:
        export_csv(b, a.csv)
        print(f"Planilla: {a.csv}")
