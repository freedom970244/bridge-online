from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.room_routes import router as room_router
from app.api.ws_room import router as ws_room_router

app = FastAPI(title="Bridge Online API", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # 正式上線前建議改為 PWA 網域
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(room_router)
app.include_router(ws_room_router)