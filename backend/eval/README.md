# Evaluación con el banco de tareas (C1–C3)

Corre el banco contra la API y calcula los criterios de la hipótesis a partir
del registro de ejecuciones del servidor (`runs` / `run_nodes`).

## Banco y flujo de referencia

- [`banco.json`](banco.json): el banco de la evaluación (Anexo A). 60 tareas, 10
  por área (4 de ambigüedad baja, 3 media y 3 alta, según la Tabla 4), con sus
  áreas aceptables y criterios, y el contexto de una startup **ficticia**
  (Turnalia) con el que arrancan todas las corridas. Las de ambigüedad alta
  tienen dos o más áreas aceptables. Los criterios tienen que quedar fijos
  antes de la primera corrida: si se cambian después, hay que volver a correr.
- [`flujo_referencia.json`](flujo_referencia.json): la jerarquía de referencia.
  14 agentes en dos niveles: un líder por área y 8 especialistas (2 de
  Marketing, 2 de Modelo de Negocio y 1 en cada una de las otras áreas). Cada
  nodo lleva la skill por defecto de su área, como al crearlo en el lienzo, y
  los especialistas una skill más con su foco.
- [`banco.ejemplo.json`](banco.ejemplo.json): 6 tareas para probar el formato.

Para revisarlo en Excel: `.venv\Scripts\python -m eval.bank --banco eval/banco.json --csv eval/banco.csv`
(valida el banco y lo exporta como planilla, una fila por tarea).

Formato del banco:

| Campo | Qué es |
|---|---|
| `nombre` | Nombre del banco (aparece en el resumen) |
| `contexto` | Memoria de la startup ficticia con la que arranca cada corrida: secciones `org`, `marketing`, `legal`, `crm`, `bm`, `cx`, `ac` (máx. 6000 caracteres cada una) |
| `tareas[].id` | Identificador único (`LEG-01`…) |
| `tareas[].area` | Área principal (la tesis fija 10 por área) |
| `tareas[].areas_aceptables` | Áreas en las que puede caer cada nodo asignado para que la asignación sea correcta; incluye la principal |
| `tareas[].ambiguedad` | `baja`, `media` o `alta` |
| `tareas[].consigna` | Lo que se le pide al orquestador |
| `tareas[].criterios` | Criterios de aceptación verificables |

## Antes de correr

1. Backend con el modelo real: `AI_PROVIDER=openai` y `OPENAI_MODEL=gpt-6.1-terra`
   en `backend/.env`, y `alembic upgrade head`.
2. Una cuenta solo para el banco (registrarla en la app). Credenciales en
   variables de entorno (o el script las pide):

```powershell
$env:EVAL_EMAIL = "banco@ejemplo.com"; $env:EVAL_PASSWORD = "..."
```

3. Cargar el flujo de referencia en esa cuenta. Reemplaza el equipo entero; se
   niega si la cuenta ya tiene corridas del banco (salvo `--forzar`), porque
   cambiar el equipo a mitad de camino rompe la comparación:

```powershell
.venv\Scripts\python -m eval.load_flow --flujo eval/flujo_referencia.json
```

## Correr

Desde `backend/`:

```powershell
.venv\Scripts\python -m eval.run_bank --banco eval/banco.json --aplicar-contexto --modelo gpt-6.1-terra --simular
.venv\Scripts\python -m eval.run_bank --banco eval/banco.json --aplicar-contexto --modelo gpt-6.1-terra --paralelo 3
```

- Cada corrida (tarea × repetición) va en un chat nuevo y en modo evaluación: la
  memoria no se actualiza, así que todas parten del mismo contexto.
- `--aplicar-contexto` reemplaza la memoria de la cuenta por el `contexto` del
  banco; sin él, el script se niega a correr si no coinciden.
- Se puede cortar con Ctrl+C y volver a lanzar: saltea lo ya corrido y repite
  solo lo que quedó interrumpido. Una corrida que terminó en error cuenta como
  fallo; `--reintentar-errores` la vuelve a correr (por ejemplo, si se agotó la
  cuota de la API) y se mide el último intento.
- `--simular` muestra qué correría; `--solo LEG-01,MKT-02` limita las tareas.
- Cada corrida queda también en su chat (`[Banco] LEG-01 · rep. 1 …`) para verla
  en la app.

## Reporte

```powershell
.venv\Scripts\python -m eval.report --banco eval/banco.json --salida eval/resultados
```

En la carpeta de salida:

- `corridas.csv`: una fila por corrida con el plan, las áreas asignadas, C1, C2,
  tiempos, modelo y huellas del equipo y del contexto.
- `calificacion.csv`: una fila por criterio de cada corrida autónoma. Los
  evaluadores completan `cumple` con `1`/`0` (o `sí`/`no`) y, si quieren, `nota`.
  Al volver a generar el reporte se conservan las calificaciones cargadas.
- `entregables/`: el entregable completo de cada corrida, para calificar.
- `resumen.md`: C1–C3 frente a los umbrales, por área y por ambigüedad, la matriz
  de confusión (P1), tiempos y el control de las variables fijas.

### Cómo se mide

- **C1 (≥ 90 %)**: el plan lo hizo el modelo (no el respaldo por palabras
  clave), asignó al menos un nodo y todos los nodos asignados son de un área
  aceptable. Responder sin asignar o fallar antes de planificar cuenta como error.
- **C2 (≥ 70 %)**: la corrida terminó sin error y sin intervención humana.
- **C3 (≥ 85 %)**: corridas autónomas cuyo entregable cumple **todos** los
  criterios de su tarea, sobre las corridas autónomas calificadas. Una corrida
  queda calificada cuando tiene todos sus criterios marcados o en cuanto uno no
  se cumple. Es provisorio hasta que estén todas calificadas. El resumen informa
  también los criterios cumplidos uno por uno, como dato complementario.
- Cada proporción va con su intervalo de confianza del 95 % (Wilson), y el
  resumen las desglosa por repetición, por área y por ambigüedad (sección 1.6.5).
- Variables controladas: el resumen avisa si cambió el modelo informado por la
  API, la huella del equipo o la del contexto entre corridas.
