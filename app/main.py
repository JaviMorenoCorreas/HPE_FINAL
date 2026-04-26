from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.db.init import init_db
from app.db.seed import seed_all
from app.ws.manager import WSManager

from app.routers.telemetry import router as telemetry_router
from app.routers.trucks import router as trucks_router
from app.routers.bases import router as bases_router
from app.routers.incidents import router as incidents_router
from app.routers.ws import router as ws_router
from app.routers.auto_incidents import router as auto_incidents_router
from app.routers.audit import router as audit_router
from app.routers.security import router as security_router
from app.routers.chatbot import router as chatbot_router
from app.routers.external_data import router as external_data_router


app = FastAPI(title="FireTrucks Digital Twin - Telemetry")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

ws_manager = WSManager()


@app.on_event("startup")
async def startup() -> None:
    init_db()
    seed_all()


@app.get("/health")
async def health():
    return {
        "status": "ok",
        "service": "nexora-digital-twin"
    }

# Routers
app.include_router(telemetry_router)
app.include_router(trucks_router)
app.include_router(bases_router)
app.include_router(incidents_router)
app.include_router(ws_router)
app.include_router(auto_incidents_router)
app.include_router(audit_router)
app.include_router(security_router)
app.include_router(chatbot_router)
app.include_router(external_data_router)