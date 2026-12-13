# Backend (FastAPI + Postgres)

## Requisitos
- Python 3.13
- Docker (Postgres) — desde la raíz del repo: `docker compose up -d`
- Base de tests `app_test`: se crea sola la primera vez que arranca el contenedor (`docker/initdb/01-create-test-db.sql`). Si el volumen ya existía: `docker compose exec db createdb -U app app_test`

## Setup
```bash
cd backend
python3.13 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
cp .env.example .env   # y generar JWT_SECRET: python -c "import secrets; print(secrets.token_urlsafe(48))"
.venv/bin/alembic upgrade head
.venv/bin/uvicorn app.main:app --reload --port 8000
```

## Tests
```bash
.venv/bin/pytest
```
Usan `TEST_DATABASE_URL` (por defecto la base `app_test`); el esquema se recrea en cada corrida.

## Evaluación (banco de tareas)
Scripts para correr el banco y calcular C1–C3: ver [eval/README.md](eval/README.md).

## Endpoints
| Método | Ruta | Descripción |
|---|---|---|
| GET | /health | Estado del servicio y la DB (503 si la DB falla) |
| POST | /auth/register | `{email, password}` → 201 `{user, access_token, token_type, expires_in}` |
| POST | /auth/login | `{email, password}` → 200 `{access_token, token_type, expires_in}` |
| GET | /auth/me | Usuario actual (Bearer) |
| POST | /auth/logout | 204, no-op |
| GET | /orchestrator | Orquestador y grafo del usuario (lo crea si no existe) con skills por nodo |
| GET | /orchestrator/ai | `{provider, model}` con los que corren las ejecuciones |
| PUT | /orchestrator/graph | `{nodes, edges}` → 200 grafo guardado (upsert de nodos, reemplaza aristas); 422 si es inválido, si supera 14 agentes o si tiene más de 2 niveles |
| GET | /orchestrator/nodes/{node_id}/skills | Skills del nodo (404 si no existe) |
| POST | /orchestrator/nodes/{node_id}/skills | `{name, content}` → 201 skill (máx. 200 KB) |
| DELETE | /orchestrator/nodes/{node_id}/skills/{skill_id} | 204 |
| POST | /orchestrator/run | `{message, chat_id?, node_ids?, persist_context?, bank_task_id?, repetition?}` → stream NDJSON (`plan` con `run_id`, `node_*`, `context`, `summary` o `error`); header `X-Run-Id`. `persist_context: false` = modo evaluación (no cura la memoria) |
| GET | /runs | Ejecuciones propias con sus nodos, en orden cronológico. Filtros: `bank_task_id`, `bank_only`, `chat_id`, `limit`, `offset` |
| GET | /runs/{run_id} | Una ejecución con sus nodos |
| PATCH | /runs/{run_id} | `{intervention}` → corrección del observador (hubo o no intervención humana) |
| GET | /chats | Chats propios, más nuevos primero |
| POST | /chats | `{title, messages?}` → 201 chat con mensajes |
| GET | /chats/{chat_id} | Chat con mensajes ordenados por `position` |
| PATCH | /chats/{chat_id} | `{title}` → 200 resumen del chat |
| DELETE | /chats/{chat_id} | 204 |
| POST | /chats/{chat_id}/messages | `{role, content, label?, area?, status?}` → 201 mensaje (se agrega al final) |

Los errores son `{"detail": "<mensaje en español>"}`.

Los recursos de otro usuario responden 404.

## Modelo de datos
- `orchestrators`: uno por usuario (`user_id` único).
- `flow_nodes` / `flow_edges`: grafo del orquestador, PK `(orchestrator_id, id)`; ids elegidos por el cliente. Las aristas referencian nodos con FK compuesta.
- `skills`: texto asociado a un nodo (FK compuesta).
- `chats` y `chat_messages`: historial por usuario; los mensajes se ordenan por `position`.
- `runs` / `run_nodes`: registro de evaluación de cada ejecución (fuente de C1–C3). Guarda la tarea del banco y la repetición, el plan (`plan_source`: `model`, `reply`, `fallback`, `explicit` o `mock`; motivo y salida cruda del modelo), los nodos asignados en orden con área, padre, subtarea, entregable y tiempos, el estado final (`completed`/`error`), si hubo intervención humana (un nuevo pedido en el mismo chat la marca), el modelo configurado y el que informó la API, y huellas SHA-256 del equipo y de la memoria al empezar (`graph_hash`, `context_hash`) para verificar que las variables controladas no cambiaron.
- Todo cascadea con `ON DELETE CASCADE`: borrar un nodo borra sus skills y aristas; borrar un usuario borra todo.

## Logout
El JWT es stateless: `/auth/logout` no hace nada en el servidor. El cliente debe
descartar el token. No hay revocación del lado del servidor; el token expira por `exp`.
