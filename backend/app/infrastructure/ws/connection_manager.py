from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any, Protocol

from app.domain.models import BidCall, CallType, Card, Phase, Rank, Seat, Suit
from app.domain.projection import PlayerView

_INT_TO_RANK_STR: dict[int, str] = {
    2: "2",
    3: "3",
    4: "4",
    5: "5",
    6: "6",
    7: "7",
    8: "8",
    9: "9",
    10: "10",
    11: "J",
    12: "Q",
    13: "K",
    14: "A",
}

_RANK_STR_TO_INT: dict[str, int] = {v: k for k, v in _INT_TO_RANK_STR.items()}


def rank_to_wire(rank: Rank | int | str) -> str:
    if isinstance(rank, str) and rank in _RANK_STR_TO_INT:
        return rank
    val = int(rank)
    if val not in _INT_TO_RANK_STR:
        raise ValueError(f"Unsupported rank value: {rank}")
    return _INT_TO_RANK_STR[val]


def rank_from_wire(rank_str: str) -> Rank:
    if rank_str not in _RANK_STR_TO_INT:
        raise ValueError(f"Invalid rank string: {rank_str}")
    return Rank(_RANK_STR_TO_INT[rank_str])


def serialize_card_wire(card: Card) -> dict[str, str]:
    return {"suit": card.suit.value, "rank": rank_to_wire(card.rank)}


def deserialize_card_wire(raw: dict[str, Any]) -> Card:
    return Card(suit=Suit(raw["suit"]), rank=rank_from_wire(str(raw["rank"])))


def serialize_bid_wire(call: BidCall) -> dict[str, Any]:
    if call.call_type == CallType.BID:
        strain = call.strain.value if isinstance(call.strain, Suit) else str(call.strain)
        return {"kind": "bid", "level": call.level, "strain": strain}
    if call.call_type == CallType.DOUBLE:
        return {"kind": "double"}
    if call.call_type == CallType.REDOUBLE:
        return {"kind": "redouble"}
    return {"kind": "pass"}


def deserialize_bid_wire(raw: dict[str, Any]) -> BidCall:
    kind = raw.get("kind")
    if kind == "bid":
        raw_strain = raw["strain"]
        strain: Suit | str = "NT" if raw_strain == "NT" else Suit(raw_strain)
        return BidCall(call_type=CallType.BID, level=int(raw["level"]), strain=strain)
    if kind == "pass":
        return BidCall(call_type=CallType.PASS)
    if kind == "double":
        return BidCall(call_type=CallType.DOUBLE)
    if kind == "redouble":
        return BidCall(call_type=CallType.REDOUBLE)
    raise ValueError(f"Unsupported bid kind: {kind}")


class WebSocketLike(Protocol):
    async def send_json(self, data: dict[str, Any]) -> None: ...


@dataclass
class RoomConnections:
    by_seat: dict[Seat, set[WebSocketLike]] = field(
        default_factory=lambda: {s: set() for s in Seat}
    )
    spectators: set[WebSocketLike] = field(default_factory=set)


class ConnectionManager:
    """管理房間 WebSocket 連線、在線狀態與每位玩家的 Snapshot 推播。"""

    def __init__(self) -> None:
        self._rooms: dict[str, RoomConnections] = defaultdict(RoomConnections)

    def connect(
        self,
        room_id: str,
        websocket: WebSocketLike,
        seat: Seat | None = None,
    ) -> None:
        room = self._rooms[room_id]
        if seat is None:
            room.spectators.add(websocket)
        else:
            room.by_seat[seat].add(websocket)

    def disconnect(
        self,
        room_id: str,
        websocket: WebSocketLike,
        seat: Seat | None = None,
    ) -> None:
        room = self._rooms.get(room_id)
        if room is None:
            return
        if seat is None:
            room.spectators.discard(websocket)
        else:
            room.by_seat[seat].discard(websocket)

    def online_map(self, room_id: str) -> dict[str, bool]:
        room = self._rooms.get(room_id)
        if room is None:
            return {s.value: False for s in Seat}
        return {s.value: len(room.by_seat[s]) > 0 for s in Seat}

    async def send_json(self, websocket: WebSocketLike, payload: dict[str, Any]) -> None:
        await websocket.send_json(payload)

    async def broadcast_snapshots(
        self,
        room_id: str,
        seat_views: dict[Seat, PlayerView],
        *,
        waiting_room: bool = False,
        dealer: Seat = Seat.NORTH,
        bids: list[dict[str, Any]] | None = None,
    ) -> None:
        room = self._rooms.get(room_id)
        if room is None:
            return

        online = self.online_map(room_id)
        for seat, sockets in room.by_seat.items():
            view = seat_views.get(seat)
            if view is None or not sockets:
                continue
            snap = build_snapshot_payload(
                view=view,
                online=online,
                waiting_room=waiting_room,
                dealer=dealer,
                bids=bids,
            )
            for ws in list(sockets):
                await ws.send_json({"type": "SNAPSHOT", "snapshot": snap})


def build_snapshot_payload(
    *,
    view: PlayerView,
    online: dict[str, bool],
    waiting_room: bool = False,
    dealer: Seat = Seat.NORTH,
    bids: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """將後端 PlayerView 轉為前端 Snapshot 結構。"""
    phase_str = "waiting" if waiting_room else view.phase.value.lower()
    turn_val: str | None = None if waiting_room or view.phase == Phase.FINISHED else view.turn_seat.value

    contract_payload: dict[str, Any] | None = None
    if view.contract is not None:
        strain = (
            view.contract.strain.value
            if isinstance(view.contract.strain, Suit)
            else str(view.contract.strain)
        )
        contract_payload = {
            "level": view.contract.level,
            "strain": strain,
            "doubled": view.contract.doubled,
            "declarer": view.contract.declarer.value,
        }

    result_str: str | None = None
    if view.score is not None and view.phase == Phase.FINISHED:
        result_str = (
            f"NS {view.score.ns_score} / EW {view.score.ew_score} "
            f"({'+' if view.score.tricks_delta > 0 else ''}{view.score.tricks_delta})"
        )

    payload: dict[str, Any] = {
        "seq": view.seq,
        "phase": phase_str,
        "mySeat": (view.viewer_seat or Seat.NORTH).value,
        "turn": turn_val,
        "dealer": (view.dealer or dealer).value,
        "hand": [serialize_card_wire(c) for c in view.my_hand],
        "dummy": view.dummy_seat.value if view.dummy_seat is not None else None,
        "dummyHand": (
            [serialize_card_wire(c) for c in view.dummy_hand]
            if view.dummy_hand is not None
            else None
        ),
        "bids": bids if bids is not None else [],
        "contract": contract_payload,
        "trick": [
            {"seat": tc.seat.value, "card": serialize_card_wire(tc.card)}
            for tc in view.current_trick
        ],
        "tricksWon": {
            "NS": int(view.tricks_won.get("NS", 0)),
            "EW": int(view.tricks_won.get("EW", 0)),
        },
        "online": online,
    }
    if result_str is not None:
        payload["result"] = result_str
    return payload