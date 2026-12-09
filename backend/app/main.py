from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.config import settings
from app.db import engine
from app.routers import auth, builder, chats, orchestrator, runs

app = FastAPI(title="Auth API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(RequestValidationError)
async def validation_handler(request: Request, exc: RequestValidationError):
    detail = "Datos inválidos"
    errors = exc.errors()
    if errors:
        field, etype = errors[0]["loc"][-1], errors[0]["type"]
        if field == "password" and etype == "string_too_short":
            detail = (
                "Ingresá una contraseña"
                if request.url.path.endswith("/login")
                else "La contraseña debe tener al menos 8 caracteres"
            )
        elif field == "email":
            detail = "Ingresá un email válido"
    return JSONResponse(status_code=422, content={"detail": detail})


@app.get("/health")
def health():
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception:
        return JSONResponse(
            status_code=503, content={"status": "error", "detail": "Base de datos no disponible"}
        )
    return {"status": "ok"}


app.include_router(auth.router)
app.include_router(builder.router)
app.include_router(orchestrator.router)
app.include_router(chats.router)
app.include_router(runs.router)
