from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from app.api.ws_room import _room_locks, _room_service, _ws_manager, _broadcast_room
from app.domain.models import Seat
from app.infrastructure.ws.connection_manager import build_snapshot_payload

router = APIRouter(prefix="/api/rooms", tags=["rooms"])


class CreateBoardRequest(BaseModel):
    board_no: int = Field(default=1, ge=1)
    dealer: Seat = Seat.NORTH
    round_robin: bool = False


class CreateBoardResponse(BaseModel):
    room_id: str
    board_no: int
    seq: int
    phase: str
    dealer: Seat


@router.get("/health")
async def health_check() -> dict[str, str]:
    return {"status": "ok"}


@router.post("/{room_id}/board", response_model=CreateBoardResponse)
async def create_or_start_board(
    room_id: str,
    req: CreateBoardRequest,
) -> CreateBoardResponse:
    """建立房間會話並發牌開局（若已有連線，會同步廣播最新 SNAPSHOT）。"""
    async with _room_locks[room_id]:
        state = _room_service.create_or_start_board(
            room_id=room_id,
            board_no=req.board_no,
            dealer=req.dealer,
            round_robin=req.round_robin,
        )
        # 若房間已有 WebSocket 連線，立刻推播新牌局快照
        try:
            await _broadcast_room(room_id)
        except KeyError:
            pass

    return CreateBoardResponse(
        room_id=state.room_id,
        board_no=state.board_no,
        seq=state.seq,
        phase=state.phase.value.lower(),
        dealer=state.dealer,
    )


@router.get("/{room_id}/snapshot")
async def get_room_snapshot(
    room_id: str,
    seat: Seat = Query(default=Seat.NORTH),
) -> dict:
    """依指定座位取得過濾後的牌桌快照（除錯或 HTTP 初始載入用）。"""
    try:
        state = _room_service.get_state(room_id)
        view = _room_service.get_player_view(room_id, viewer_seat=seat)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=f"Room '{room_id}' not found.") from exc

    bids = [
        {"seat": rec.seat.value, "bid": rec.call}
        for rec in state.auction
    ]
    # 若需純 JSON，可改用 _serialize_bids(state)
    from app.api.ws_room import _serialize_bids

    return build_snapshot_payload(
        view=view,
        online=_ws_manager.online_map(room_id),
        waiting_room=False,
        dealer=state.dealer,
        bids=_serialize_bids(state),
    )