from __future__ import annotations

import copy
import random
from dataclasses import dataclass, field
from typing import Any

from app.domain.bidding import apply_bid
from app.domain.deck import create_shuffled_deck, deal_hands
from app.domain.models import (
    BidCall,
    Card,
    DomainEvent,
    GameState,
    Phase,
    Seat,
)
from app.domain.projection import PlayerView, project_state_for_seat
from app.domain.scoring import apply_round_score
from app.domain.trick import apply_card_play


@dataclass(frozen=True)
class Command:
    """領域層統一指令封裝。

    支援的 action：
    - "BID": payload 需包含 call (BidCall)
    - "PLAY_CARD": payload 需包含 card (Card)
    """

    action: str
    actor_seat: Seat
    payload: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class StepResult:
    """單步狀態轉移後的輸出結果。"""

    state: GameState
    events: list[DomainEvent] = field(default_factory=list)
    bidding_finished: bool = False
    passed_out: bool = False
    round_finished: bool = False


def new_board(
    room_id: str,
    board_no: int,
    dealer: Seat,
    rng: random.Random | None = None,
    round_robin: bool = False,
) -> GameState:
    """建立新一副牌的初始 GameState，洗牌發牌並進入叫牌階段。"""
    deck = create_shuffled_deck(rng=rng)
    hands = deal_hands(deck=deck, round_robin=round_robin)
    return GameState(
        room_id=room_id,
        board_no=board_no,
        seq=0,
        phase=Phase.BIDDING,
        dealer=dealer,
        turn_seat=dealer,
        hands=hands,
    )


def step(
    state: GameState,
    command: Command,
    vulnerable: bool = False,
    in_place: bool = False,
) -> StepResult:
    """統一狀態機入口：驗證並執行單一指令，回傳新狀態與領域事件。

    預設 `in_place=False` 會先深拷貝 state，避免失敗時污染既有狀態或呼叫端未及時 rollback。
    """
    target_state = state if in_place else copy.deepcopy(state)
    action = command.action.upper()

    if action == "BID":
        raw_call = command.payload.get("call")
        if not isinstance(raw_call, BidCall):
            raise ValueError("[INVALID_PAYLOAD] BID command requires a BidCall 'call'.")

        bid_outcome = apply_bid(target_state, seat=command.actor_seat, call=raw_call)
        if bid_outcome.passed_out:
            apply_round_score(target_state, vulnerable=vulnerable)

        return StepResult(
            state=target_state,
            events=list(bid_outcome.events),
            bidding_finished=bid_outcome.bidding_finished,
            passed_out=bid_outcome.passed_out,
            round_finished=bid_outcome.passed_out,
        )

    if action == "PLAY_CARD":
        raw_card = command.payload.get("card")
        if not isinstance(raw_card, Card):
            raise ValueError("[INVALID_PAYLOAD] PLAY_CARD command requires a Card 'card'.")

        play_outcome = apply_card_play(
            target_state, actor_seat=command.actor_seat, card=raw_card
        )
        events: list[DomainEvent] = list(play_outcome.events)

        if play_outcome.round_finished:
            target_state.phase = Phase.FINISHED
            apply_round_score(target_state, vulnerable=vulnerable)

        return StepResult(
            state=target_state,
            events=events,
            bidding_finished=False,
            passed_out=False,
            round_finished=play_outcome.round_finished,
        )

    raise ValueError(f"[UNKNOWN_ACTION] Unsupported command action: {command.action}")


def build_player_views(
    state: GameState,
    reveal_all_on_finished: bool = True,
) -> dict[Seat, PlayerView]:
    """一次產出四個座位的遮罩視角，方便廣播推播。"""
    return {
        seat: project_state_for_seat(
            state,
            viewer_seat=seat,
            reveal_all_on_finished=reveal_all_on_finished,
        )
        for seat in Seat
    }