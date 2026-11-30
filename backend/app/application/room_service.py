from __future__ import annotations

import copy
import random
from dataclasses import dataclass, field
from typing import Protocol

from app.domain.engine import Command, StepResult, build_player_views, new_board, step
from app.domain.models import BidCall, Card, GameState, Seat
from app.domain.projection import PlayerView, project_state_for_seat


class RoomStateRepository(Protocol):
    """房間狀態儲存介面（可由記憶體實作，日後替換為 Redis 實作）。"""

    def get(self, room_id: str) -> GameState | None: ...

    def save(self, state: GameState) -> None: ...


class InMemoryRoomRepository:
    """開發與測試階段使用的記憶體房間狀態庫。"""

    def __init__(self) -> None:
        self._states: dict[str, GameState] = {}

    def get(self, room_id: str) -> GameState | None:
        state = self._states.get(room_id)
        return copy.deepcopy(state) if state is not None else None

    def save(self, state: GameState) -> None:
        self._states[state.room_id] = copy.deepcopy(state)


@dataclass
class RoomSeatAssignment:
    user_id: str
    seat: Seat | None = None


@dataclass
class RoomSession:
    room_id: str
    players: dict[str, RoomSeatAssignment] = field(default_factory=dict)


class SeqMismatchError(ValueError):
    """傳入的 expected_seq 與目前房間狀態的 seq 不一致。"""


class RoomService:
    """應用層房間服務：協調開局、狀態轉移、座位綁定與玩家視角投影。"""

    def __init__(
        self,
        repo: RoomStateRepository | None = None,
        rng: random.Random | None = None,
    ) -> None:
        self._repo: RoomStateRepository = repo or InMemoryRoomRepository()
        self._rng = rng
        self._sessions: dict[str, RoomSession] = {}

    def create_or_start_board(
        self,
        room_id: str,
        board_no: int = 1,
        dealer: Seat = Seat.NORTH,
        round_robin: bool = False,
    ) -> GameState:
        """建立房間會話並發牌開局（進入 BIDDING）。"""
        if room_id not in self._sessions:
            self._sessions[room_id] = RoomSession(room_id=room_id)

        state = new_board(
            room_id=room_id,
            board_no=board_no,
            dealer=dealer,
            rng=self._rng,
            round_robin=round_robin,
        )
        self._repo.save(state)
        return state

    def join_room(
        self,
        room_id: str,
        user_id: str,
        preferred_seat: Seat | None = None,
    ) -> RoomSeatAssignment:
        """加入房間或重連取回座位；若指定座位已被他人占用則拋出 ValueError。"""
        session = self._sessions.setdefault(room_id, RoomSession(room_id=room_id))

        if user_id in session.players:
            existing = session.players[user_id]
            if preferred_seat is not None and preferred_seat != existing.seat:
                self._ensure_seat_available(session, preferred_seat, exclude_user=user_id)
                existing.seat = preferred_seat
            return existing

        seat_to_assign = preferred_seat
        if seat_to_assign is not None:
            self._ensure_seat_available(session, seat_to_assign)
        else:
            taken = {
                p.seat for p in session.players.values() if p.seat is not None
            }
            for s in Seat:
                if s not in taken:
                    seat_to_assign = s
                    break

        assignment = RoomSeatAssignment(user_id=user_id, seat=seat_to_assign)
        session.players[user_id] = assignment
        return assignment

    @staticmethod
    def _ensure_seat_available(
        session: RoomSession,
        seat: Seat,
        exclude_user: str | None = None,
    ) -> None:
        for uid, info in session.players.items():
            if uid != exclude_user and info.seat == seat:
                raise ValueError(f"[SEAT_TAKEN] Seat {seat.value} is already taken.")

    def get_state(self, room_id: str) -> GameState:
        state = self._repo.get(room_id)
        if state is None:
            raise KeyError(f"Room '{room_id}' does not exist.")
        return state

    def get_player_view(
        self,
        room_id: str,
        viewer_seat: Seat | None,
        reveal_all_on_finished: bool = True,
    ) -> PlayerView:
        state = self.get_state(room_id)
        return project_state_for_seat(
            state,
            viewer_seat=viewer_seat,
            reveal_all_on_finished=reveal_all_on_finished,
        )

    def get_all_player_views(
        self,
        room_id: str,
        reveal_all_on_finished: bool = True,
    ) -> dict[Seat, PlayerView]:
        state = self.get_state(room_id)
        return build_player_views(state, reveal_all_on_finished=reveal_all_on_finished)

    def submit_bid(
        self,
        room_id: str,
        actor_seat: Seat,
        call: BidCall,
        expected_seq: int | None = None,
        vulnerable: bool = False,
    ) -> StepResult:
        cmd = Command(action="BID", actor_seat=actor_seat, payload={"call": call})
        return self._execute_command(
            room_id=room_id,
            command=cmd,
            expected_seq=expected_seq,
            vulnerable=vulnerable,
        )

    def submit_play_card(
        self,
        room_id: str,
        actor_seat: Seat,
        card: Card,
        expected_seq: int | None = None,
        vulnerable: bool = False,
    ) -> StepResult:
        cmd = Command(action="PLAY_CARD", actor_seat=actor_seat, payload={"card": card})
        return self._execute_command(
            room_id=room_id,
            command=cmd,
            expected_seq=expected_seq,
            vulnerable=vulnerable,
        )

    def _execute_command(
        self,
        room_id: str,
        command: Command,
        expected_seq: int | None,
        vulnerable: bool,
    ) -> StepResult:
        state = self.get_state(room_id)
        if expected_seq is not None and state.seq != expected_seq:
            raise SeqMismatchError(
                f"Expected seq {expected_seq}, but current room seq is {state.seq}."
            )

        result = step(state, command, vulnerable=vulnerable, in_place=True)
        self._repo.save(result.state)
        return result