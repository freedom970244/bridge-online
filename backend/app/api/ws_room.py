from __future__ import annotations

import asyncio
import uuid
from collections import defaultdict
from typing import Any

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.application.room_service import RoomService, SeqMismatchError
from app.domain.models import GameState, Seat
from app.infrastructure.ws.connection_manager import (
    ConnectionManager,
    build_snapshot_payload,
    deserialize_bid_wire,
    deserialize_card_wire,
    serialize_bid_wire,
)

router = APIRouter()

_room_service = RoomService()
_ws_manager = ConnectionManager()
_room_locks: dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)

# session_token -> (room_id, seat, player_name)
_sessions: dict[str, tuple[str, Seat, str]] = {}
# room_id -> {seat: player_name}
_room_names: dict[str, dict[Seat, str]] = defaultdict(dict)


def _serialize_bids(state: GameState) -> list[dict[str, Any]]:
    return [
        {"seat": rec.seat.value, "bid": serialize_bid_wire(rec.call)}
        for rec in state.auction
    ]


def _resolve_play_actor(state: GameState, connected_seat: Seat, requested_seat: Seat) -> Seat:
    """驗證連線座位是否有權替 requested_seat 出牌（一般為本人，夢家由莊家代出）。"""
    if requested_seat == connected_seat:
        return connected_seat
    if (
        state.contract is not None
        and requested_seat == state.contract.dummy
        and connected_seat == state.contract.declarer
    ):
        return state.contract.declarer
    raise ValueError(
        f"Seat {connected_seat.value} is not authorized to play card for seat {requested_seat.value}."
    )


async def _send_room_snapshot(
    websocket: WebSocket,
    room_id: str,
    seat: Seat,
) -> None:
    online = _ws_manager.online_map(room_id)
    try:
        state = _room_service.get_state(room_id)
        view = _room_service.get_player_view(room_id, viewer_seat=seat)
        snap = build_snapshot_payload(
            view=view,
            online=online,
            waiting_room=False,
            dealer=state.dealer,
            bids=_serialize_bids(state),
        )
    except KeyError:
        # 房間尚未開局，回傳 waiting 狀態快照
        from app.domain.projection import PlayerView
        from app.domain.models import Phase

        empty_view = PlayerView(
            room_id=room_id,
            board_no=0,
            seq=0,
            phase=Phase.BIDDING,
            dealer=Seat.NORTH,
            turn_seat=Seat.NORTH,
            viewer_seat=seat,
            my_hand=[],
            dummy_seat=None,
            dummy_revealed=False,
            dummy_hand=None,
            hand_counts={s: 0 for s in Seat},
            contract=None,
            current_trick=[],
            tricks_won={"NS": 0, "EW": 0},
            play_count=0,
            score=None,
        )
        snap = build_snapshot_payload(
            view=empty_view,
            online=online,
            waiting_room=True,
            dealer=Seat.NORTH,
            bids=[],
        )

    await _ws_manager.send_json(websocket, {"type": "SNAPSHOT", "snapshot": snap})


async def _broadcast_room(room_id: str) -> None:
    state = _room_service.get_state(room_id)
    seat_views = _room_service.get_all_player_views(room_id)
    await _ws_manager.broadcast_snapshots(
        room_id=room_id,
        seat_views=seat_views,
        waiting_room=False,
        dealer=state.dealer,
        bids=_serialize_bids(state),
    )


@router.websocket("/ws/room")
async def websocket_room_endpoint(websocket: WebSocket) -> None:
    await websocket.accept()

    bound_room_id: str | None = None
    bound_seat: Seat | None = None

    try:
        while True:
            msg = await websocket.receive_json()
            msg_type = msg.get("type")

            if msg_type == "JOIN_ROOM":
                room_id = str(msg["room"])
                requested_seat = Seat(msg["seat"])
                name = str(msg.get("name") or requested_seat.value)
                session_in = msg.get("session")

                async with _room_locks[room_id]:
                    if session_in and session_in in _sessions:
                        sess_room, sess_seat, sess_name = _sessions[session_in]
                        if sess_room == room_id and sess_seat == requested_seat:
                            session_token = session_in
                            name = sess_name or name
                        else:
                            await _ws_manager.send_json(
                                websocket,
                                {"type": "ERROR", "message": "Invalid session for room or seat."},
                            )
                            continue
                    else:
                        session_token = str(uuid.uuid4())

                    try:
                        assignment = _room_service.join_room(
                            room_id=room_id,
                            user_id=session_token,
                            preferred_seat=requested_seat,
                        )
                    except ValueError as exc:
                        await _ws_manager.send_json(
                            websocket,
                            {"type": "ERROR", "message": str(exc)},
                        )
                        continue

                    assert assignment.seat is not None
                    bound_room_id = room_id
                    bound_seat = assignment.seat
                    _sessions[session_token] = (room_id, bound_seat, name)
                    _room_names[room_id][bound_seat] = name
                    _ws_manager.connect(room_id=room_id, websocket=websocket, seat=bound_seat)

                    # 若四席皆有人入座且尚未開局，自動開局進入 bidding
                    online = _ws_manager.online_map(room_id)
                    if all(online.values()):
                        try:
                            _room_service.get_state(room_id)
                        except KeyError:
                            _room_service.create_or_start_board(
                                room_id=room_id,
                                board_no=1,
                                dealer=Seat.NORTH,
                            )

                    await _ws_manager.send_json(
                        websocket,
                        {"type": "JOINED", "session": session_token},
                    )

                    try:
                        _room_service.get_state(room_id)
                        await _broadcast_room(room_id)
                    except KeyError:
                        await _send_room_snapshot(websocket, room_id, bound_seat)
                continue

            if bound_room_id is None or bound_seat is None:
                await _ws_manager.send_json(
                    websocket,
                    {"type": "ERROR", "message": "Must send JOIN_ROOM first."},
                )
                continue

            async with _room_locks[bound_room_id]:
                try:
                    if msg_type == "SYNC_STATE":
                        await _send_room_snapshot(websocket, bound_room_id, bound_seat)
                        continue

                    expected_seq = int(msg["seq"])

                    if msg_type == "MAKE_BID":
                        call = deserialize_bid_wire(msg["bid"])
                        _room_service.submit_bid(
                            room_id=bound_room_id,
                            actor_seat=bound_seat,
                            call=call,
                            expected_seq=expected_seq,
                        )
                        await _broadcast_room(bound_room_id)

                    elif msg_type == "PLAY_CARD":
                        state = _room_service.get_state(bound_room_id)
                        requested_seat = Seat(msg["seat"])
                        actor_seat = _resolve_play_actor(state, bound_seat, requested_seat)
                        card = deserialize_card_wire(msg["card"])
                        _room_service.submit_play_card(
                            room_id=bound_room_id,
                            actor_seat=actor_seat,
                            card=card,
                            expected_seq=expected_seq,
                        )
                        await _broadcast_room(bound_room_id)

                    else:
                        await _ws_manager.send_json(
                            websocket,
                            {"type": "ERROR", "message": f"Unsupported message type: {msg_type}"},
                        )

                except SeqMismatchError as exc:
                    await _ws_manager.send_json(
                        websocket,
                        {"type": "ERROR", "message": str(exc)},
                    )
                    await _send_room_snapshot(websocket, bound_room_id, bound_seat)
                except (KeyError, ValueError, TypeError) as exc:
                    await _ws_manager.send_json(
                        websocket,
                        {"type": "ERROR", "message": str(exc)},
                    )

    except WebSocketDisconnect:
        if bound_room_id is not None and bound_seat is not None:
            async with _room_locks[bound_room_id]:
                _ws_manager.disconnect(
                    room_id=bound_room_id,
                    websocket=websocket,
                    seat=bound_seat,
                )
                try:
                    _room_service.get_state(bound_room_id)
                    await _broadcast_room(bound_room_id)
                except KeyError:
                    pass