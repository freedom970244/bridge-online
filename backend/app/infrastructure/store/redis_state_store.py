from __future__ import annotations

import json
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any, Protocol

from app.domain.models import (
    BidCall,
    BidRecord,
    CallType,
    Card,
    Contract,
    GameState,
    Phase,
    PlayRecord,
    Rank,
    ScoreResult,
    Seat,
    Suit,
    TrickCard,
)


class AsyncRedisLike(Protocol):
    """相容 redis.asyncio 或自訂 Upstash async client 的最小介面。"""

    async def get(self, key: str) -> str | bytes | None: ...

    async def set(
        self,
        key: str,
        value: str,
        *,
        ex: int | None = None,
        nx: bool = False,
    ) -> Any: ...

    async def delete(self, *keys: str) -> Any: ...

    async def eval(self, script: str, numkeys: int, *keys_and_args: Any) -> Any: ...


@dataclass(frozen=True)
class CacheConfig:
    key_prefix: str = "bridge"
    state_ttl_seconds: int = 86400       # 房間熱狀態保留 24 小時
    lock_ttl_seconds: int = 5           # 單房操作鎖短 TTL，避免死鎖
    session_ttl_seconds: int = 86400    # 斷線重連索引保留 24 小時


@dataclass(frozen=True)
class UserSession:
    room_id: str
    seat: Seat | None = None


class SeqConflictError(Exception):
    """前端帶入的 expected_seq 與目前狀態的 seq 不一致。"""

    def __init__(self, expected_seq: int, current_seq: int) -> None:
        self.expected_seq = expected_seq
        self.current_seq = current_seq
        super().__init__(
            f"Sequence conflict: expected {expected_seq}, current is {current_seq}."
        )


def room_state_key(room_id: str, prefix: str = "bridge") -> str:
    return f"{prefix}:room:{room_id}:state"


def room_lock_key(room_id: str, prefix: str = "bridge") -> str:
    return f"{prefix}:room:{room_id}:lock"


def user_session_key(user_id: str, prefix: str = "bridge") -> str:
    return f"{prefix}:user:{user_id}:session"


# ---------------------------------------------------------------------------
# GameState JSON 序列化 / 反序列化
# ---------------------------------------------------------------------------

def _serialize_card(card: Card) -> dict[str, Any]:
    return {"suit": card.suit.value, "rank": int(card.rank)}


def _deserialize_card(data: dict[str, Any]) -> Card:
    return Card(suit=Suit(data["suit"]), rank=Rank(int(data["rank"])))


def _serialize_contract(contract: Contract) -> dict[str, Any]:
    strain_val = (
        contract.strain.value
        if isinstance(contract.strain, Suit)
        else str(contract.strain)
    )
    return {
        "level": contract.level,
        "strain": strain_val,
        "doubled": contract.doubled,
        "declarer": contract.declarer.value,
        "dummy": contract.dummy.value,
    }


def _deserialize_contract(data: dict[str, Any]) -> Contract:
    raw_strain = data["strain"]
    strain: Suit | str = "NT" if raw_strain == "NT" else Suit(raw_strain)
    return Contract(
        level=int(data["level"]),
        strain=strain,
        doubled=int(data.get("doubled", 0)),
        declarer=Seat(data["declarer"]),
        dummy=Seat(data["dummy"]),
    )


def _serialize_play_record(rec: PlayRecord) -> dict[str, Any]:
    return {
        "step": rec.step,
        "seat": rec.seat.value,
        "card": _serialize_card(rec.card),
    }


def _deserialize_play_record(data: dict[str, Any]) -> PlayRecord:
    return PlayRecord(
        step=int(data["step"]),
        seat=Seat(data["seat"]),
        card=_deserialize_card(data["card"]),
    )


def _serialize_bid_record(rec: BidRecord) -> dict[str, Any]:
    strain_val = None
    if rec.call.strain is not None:
        strain_val = (
            rec.call.strain.value
            if isinstance(rec.call.strain, Suit)
            else str(rec.call.strain)
        )
    return {
        "seat": rec.seat.value,
        "call": {
            "call_type": rec.call.call_type.value,
            "level": rec.call.level,
            "strain": strain_val,
        },
    }


def _deserialize_bid_record(data: dict[str, Any]) -> BidRecord:
    call_data = data["call"]
    raw_strain = call_data.get("strain")
    strain: Suit | str | None = None
    if raw_strain is not None:
        strain = "NT" if raw_strain == "NT" else Suit(raw_strain)
    return BidRecord(
        seat=Seat(data["seat"]),
        call=BidCall(
            call_type=CallType(call_data["call_type"]),
            level=call_data.get("level"),
            strain=strain,
        ),
    )


def serialize_game_state(state: GameState) -> str:
    """將 GameState 轉為 JSON 字串存入 Redis。"""
    hands_payload: dict[str, list[dict[str, Any]]] = {
        seat.value: [_serialize_card(c) for c in state.hands.get(seat, [])]
        for seat in Seat
    }

    play_array_payload: list[dict[str, Any] | None] = [
        _serialize_play_record(rec) if rec is not None else None
        for rec in state.play_array
    ]
    if len(play_array_payload) < 52:
        play_array_payload.extend([None] * (52 - len(play_array_payload)))
    else:
        play_array_payload = play_array_payload[:52]

    current_trick_payload: list[dict[str, Any]] = [
        {"seat": tc.seat.value, "card": _serialize_card(tc.card)}
        for tc in state.current_trick
    ]

    # completed_tricks 保留原始結構若為可序列化 dict/dataclass
    completed_tricks_payload: list[Any] = []
    for item in state.completed_tricks:
        if isinstance(item, dict):
            completed_tricks_payload.append(item)
        elif hasattr(item, "__dataclass_fields__"):
            completed_tricks_payload.append(
                {
                    "leader": getattr(item, "leader", None).value
                    if hasattr(getattr(item, "leader", None), "value")
                    else getattr(item, "leader", None),
                    "winner": getattr(item, "winner", None).value
                    if hasattr(getattr(item, "winner", None), "value")
                    else getattr(item, "winner", None),
                    "cards": [
                        {"seat": tc.seat.value, "card": _serialize_card(tc.card)}
                        for tc in getattr(item, "cards", [])
                    ],
                }
            )

    score_payload: dict[str, Any] | None = None
    if state.score is not None:
        score_payload = {
            "ns_score": state.score.ns_score,
            "ew_score": state.score.ew_score,
            "tricks_delta": state.score.tricks_delta,
            "made": state.score.made,
        }

    vuln_payload: Any = getattr(state, "vulnerability", None)
    if hasattr(vuln_payload, "__dataclass_fields__"):
        vuln_payload = {
            k: getattr(vuln_payload, k) for k in vuln_payload.__dataclass_fields__
        }

    payload: dict[str, Any] = {
        "room_id": state.room_id,
        "board_no": state.board_no,
        "seq": state.seq,
        "phase": state.phase.value,
        "dealer": state.dealer.value,
        "turn_seat": state.turn_seat.value,
        "vulnerability": vuln_payload,
        "hands": hands_payload,
        "play_array": play_array_payload,
        "play_count": state.play_count,
        "auction": [_serialize_bid_record(r) for r in state.auction],
        "contract": _serialize_contract(state.contract) if state.contract else None,
        "dummy_revealed": state.dummy_revealed,
        "current_trick": current_trick_payload,
        "completed_tricks": completed_tricks_payload,
        "tricks_won": dict(state.tricks_won),
        "score": score_payload,
    }
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


def deserialize_game_state(raw: str | bytes) -> GameState:
    """從 Redis JSON 字串還原 GameState。"""
    text = raw.decode("utf-8") if isinstance(raw, bytes) else raw
    data: dict[str, Any] = json.loads(text)

    hands: dict[Seat, list[Card]] = {seat: [] for seat in Seat}
    raw_hands: dict[str, Any] = data.get("hands", {})
    for seat_key, cards_list in raw_hands.items():
        hands[Seat(seat_key)] = [_deserialize_card(c) for c in cards_list]

    raw_play_array: list[Any] = data.get("play_array", [])
    play_array: list[PlayRecord | None] = [
        _deserialize_play_record(item) if item is not None else None
        for item in raw_play_array[:52]
    ]
    if len(play_array) < 52:
        play_array.extend([None] * (52 - len(play_array)))

    current_trick: list[TrickCard] = [
        TrickCard(seat=Seat(tc["seat"]), card=_deserialize_card(tc["card"]))
        for tc in data.get("current_trick", [])
    ]

    score: ScoreResult | None = None
    if data.get("score") is not None:
        sc = data["score"]
        score = ScoreResult(
            ns_score=int(sc["ns_score"]),
            ew_score=int(sc["ew_score"]),
            tricks_delta=int(sc.get("tricks_delta", 0)),
            made=bool(sc.get("made", False)),
        )

    contract: Contract | None = (
        _deserialize_contract(data["contract"])
        if data.get("contract") is not None
        else None
    )

    state = GameState(
        room_id=str(data["room_id"]),
        board_no=int(data["board_no"]),
        seq=int(data.get("seq", 0)),
        phase=Phase(data["phase"]),
        dealer=Seat(data["dealer"]),
        turn_seat=Seat(data["turn_seat"]),
        hands=hands,
        play_array=play_array,
        play_count=int(data.get("play_count", 0)),
        auction=[_deserialize_bid_record(r) for r in data.get("auction", [])],
        contract=contract,
        dummy_revealed=bool(data.get("dummy_revealed", False)),
        current_trick=current_trick,
        completed_tricks=list(data.get("completed_tricks", [])),
        tricks_won={
            str(k): int(v) for k, v in data.get("tricks_won", {"NS": 0, "EW": 0}).items()
        },
        score=score,
    )

    if hasattr(state, "vulnerability") and data.get("vulnerability") is not None:
        vuln_data = data["vulnerability"]
        if isinstance(vuln_data, dict) and hasattr(state.vulnerability, "__dataclass_fields__"):
            for k, v in vuln_data.items():
                if k in state.vulnerability.__dataclass_fields__:
                    setattr(state.vulnerability, k, v)

    return state


# ---------------------------------------------------------------------------
# Redis 即時狀態快取與單房鎖
# ---------------------------------------------------------------------------

_RELEASE_LOCK_LUA = """
if redis.call("get", KEYS[1]) == ARGV[1] then
    return redis.call("del", KEYS[1])
else
    return 0
end
"""


class RedisGameStateStore:
    """封裝單房 GameState 熱快取、單房鎖與斷線重連索引。"""

    def __init__(
        self,
        redis_client: AsyncRedisLike,
        config: CacheConfig | None = None,
    ) -> None:
        self._redis = redis_client
        self._cfg = config or CacheConfig()

    async def get_state(self, room_id: str) -> GameState | None:
        key = room_state_key(room_id, self._cfg.key_prefix)
        raw = await self._redis.get(key)
        if raw is None:
            return None
        return deserialize_game_state(raw)

    async def save_state(self, state: GameState, ttl_seconds: int | None = None) -> None:
        key = room_state_key(state.room_id, self._cfg.key_prefix)
        ttl = ttl_seconds if ttl_seconds is not None else self._cfg.state_ttl_seconds
        encoded = serialize_game_state(state)
        await self._redis.set(key, encoded, ex=ttl)

    async def delete_state(self, room_id: str) -> None:
        key = room_state_key(room_id, self._cfg.key_prefix)
        await self._redis.delete(key)

    async def set_user_session(
        self,
        user_id: str,
        session: UserSession,
        ttl_seconds: int | None = None,
    ) -> None:
        key = user_session_key(user_id, self._cfg.key_prefix)
        ttl = ttl_seconds if ttl_seconds is not None else self._cfg.session_ttl_seconds
        payload = json.dumps(
            {
                "room_id": session.room_id,
                "seat": session.seat.value if session.seat is not None else None,
            },
            ensure_ascii=False,
            separators=(",", ":"),
        )
        await self._redis.set(key, payload, ex=ttl)

    async def get_user_session(self, user_id: str) -> UserSession | None:
        key = user_session_key(user_id, self._cfg.key_prefix)
        raw = await self._redis.get(key)
        if raw is None:
            return None
        text = raw.decode("utf-8") if isinstance(raw, bytes) else raw
        data = json.loads(text)
        raw_seat = data.get("seat")
        return UserSession(
            room_id=str(data["room_id"]),
            seat=Seat(raw_seat) if raw_seat is not None else None,
        )

    @asynccontextmanager
    async def acquire_room_lock(
        self,
        room_id: str,
        ttl_seconds: int | None = None,
    ) -> AsyncIterator[bool]:
        """取得單房互斥鎖；回傳 True 表示成功取得鎖，False 表示目前正被其他操作占用。"""
        lock_key = room_lock_key(room_id, self._cfg.key_prefix)
        token = str(uuid.uuid4())
        ttl = ttl_seconds if ttl_seconds is not None else self._cfg.lock_ttl_seconds

        acquired = await self._redis.set(lock_key, token, ex=ttl, nx=True)
        is_locked = bool(acquired)
        try:
            yield is_locked
        finally:
            if is_locked:
                await self._redis.eval(_RELEASE_LOCK_LUA, 1, lock_key, token)