from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config.settings import get_settings
from app.routes.analytics import router as analytics_router
from app.routes.ask import router as ask_router
from app.routes.auth import router as auth_router
from app.routes.budgets import router as budgets_router
from app.routes.cache import router as cache_router
from app.routes.chat import router as chat_router
from app.routes.evaluations import router as evaluations_router
from app.routes.gateway import router as gateway_router
from app.routes.health import router as health_router
from app.routes.history import router as history_router
from app.routes.observability import router as observability_router
from app.routes.providers import router as providers_router
from app.routes.routing import router as routing_router
from app.routes.tasks import router as tasks_router

settings = get_settings()

app = FastAPI(
    title=settings.app_name,
    version="1.0.0"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(ask_router)
app.include_router(chat_router)
app.include_router(history_router)
app.include_router(analytics_router)
app.include_router(health_router)
app.include_router(gateway_router)
app.include_router(providers_router)
app.include_router(routing_router)
app.include_router(cache_router)
app.include_router(budgets_router)
app.include_router(observability_router)
app.include_router(tasks_router)
app.include_router(evaluations_router)
app.include_router(auth_router)


@app.get("/health")
def health_check():
    return {"status": "ok"}