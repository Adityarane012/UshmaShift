"""FastAPI app: router registration and CORS only. Run: uvicorn api.main:app --reload --port 8000"""
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware

from api.routes import dispatch, evidence, health, overview, planner, recipes, scenarios, status

WEB_ORIGINS = ["http://localhost:3000", "http://127.0.0.1:3000"]

app = FastAPI(
    title="UshmaShift API",
    version="0.1.0",
    description="Every number is tagged with its provenance. Nothing here writes to equipment or to disk.",
)
app.add_middleware(CORSMiddleware, allow_origins=WEB_ORIGINS, allow_methods=["GET", "POST"],
                   allow_headers=["Content-Type"], allow_credentials=False)
# Scenario payloads are ~350 KB of repetitive JSON and ~21 KB gzipped (D33).
app.add_middleware(GZipMiddleware, minimum_size=1000)

for module in (status, scenarios, overview, dispatch, planner, recipes, evidence, health):
    app.include_router(module.router)
