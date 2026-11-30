from __future__ import annotations

from dataclasses import dataclass, field

from app.domain.models import (
    BidRecord,
    Card,
    Contract,
    GameState,
    Phase,
    PlayRecord,
    ScoreResult,
    Seat,
    TrickCard,
)


@dataclass(frozen=True)
class CompletedTrickView:
    """公開的已完成墩次摘要。"""

    trick_no: int
    leader: Seat
    winner: Seat
    cards: list[TrickCard]


@dataclass(frozen=True)
class PlayerView:
    """依特定座位（或旁觀視角 viewer_seat=None）遮罩後的牌局狀態。"""

    room_id: str
    board_no: int
    seq: int
    phase: Phase
    dealer: Seat
    turn_seat: Seat
    viewer_seat: Seat | None

    # 自己的手牌（保留原有順序；旁觀者為空串列）
    my_hand: list[Card] = field(default_factory=list)

    # 夢家手牌：僅在 dummy_revealed 為 True 時揭露；未揭露前為 None
    dummy_seat: Seat | None = None
    dummy_revealed: bool = False
    dummy_hand: list[Card] | None = None

    # 牌局結束後（Phase.FINISHED）若需攤牌回顧，可由呼叫端決定是否揭露所有手牌
    revealed_hands: dict[Seat, list[Card]] | None = None

    # 各家剩餘手牌張數（不洩漏牌面）
    hand_counts: dict[Seat, int] = field(default_factory=dict)

    # 公開叫牌、定約、出牌與計分資訊
    auction: list[BidRecord] = field(default_factory=list)
    contract: Contract | None = None
    current_trick: list[TrickCard] = field(default_factory=list)
    completed_tricks: list[CompletedTrickView] = field(default_factory=list)
    tricks_won: dict[str, int] = field(default_factory=dict)
    play_count: int = 0
    played_history: list[PlayRecord] = field(default_factory=list)
    score: ScoreResult | None = None


def _build_completed_tricks_view(state: GameState) -> list[CompletedTrickView]:
    """將 completed_tricks 轉為不可變的公開視角結構。"""
    result: list[CompletedTrickView] = []
    for idx, trick in enumerate(state.completed_tricks, start=1):
        cards = list(getattr(trick, "cards", trick)) if not hasattr(trick, "plays") else list(trick.plays)
        leader = getattr(trick, "leader_seat", None) or getattr(trick, "leader", None)
        if leader is None and cards:
            leader = cards[0].seat
        winner = getattr(trick, "winner_seat", None) or getattr(trick, "winner", None)
        if leader is not None and winner is not None:
            result.append(
                CompletedTrickView(
                    trick_no=idx,
                    leader=leader,
                    winner=winner,
                    cards=cards,
                )
            )
    return result


def project_state_for_seat(
    state: GameState,
    viewer_seat: Seat | None = None,
    reveal_all_on_finished: bool = True,
) -> PlayerView:
    """依 viewer_seat 產生安全遮罩後的 PlayerView，避免未公開手牌外洩。"""
    hand_counts: dict[Seat, int] = {
        seat: len(state.hands.get(seat, [])) for seat in Seat
    }

    my_hand: list[Card] = (
        list(state.hands.get(viewer_seat, [])) if viewer_seat is not None else []
    )

    dummy_seat: Seat | None = state.contract.dummy if state.contract is not None else None
    dummy_hand: list[Card] | None = None
    if dummy_seat is not None and state.dummy_revealed:
        dummy_hand = list(state.hands.get(dummy_seat, []))

    revealed_hands: dict[Seat, list[Card]] | None = None
    if state.phase == Phase.FINISHED and reveal_all_on_finished:
        revealed_hands = {seat: list(state.hands.get(seat, [])) for seat in Seat}

    played_history: list[PlayRecord] = [
        rec for rec in state.play_array[: state.play_count] if rec is not None
    ]

    return PlayerView(
        room_id=state.room_id,
        board_no=state.board_no,
        seq=state.seq,
        phase=state.phase,
        dealer=state.dealer,
        turn_seat=state.turn_seat,
        viewer_seat=viewer_seat,
        my_hand=my_hand,
        dummy_seat=dummy_seat,
        dummy_revealed=state.dummy_revealed,
        dummy_hand=dummy_hand,
        revealed_hands=revealed_hands,
        hand_counts=hand_counts,
        auction=list(state.auction),
        contract=state.contract,
        current_trick=list(state.current_trick),
        completed_tricks=_build_completed_tricks_view(state),
        tricks_won=dict(state.tricks_won),
        play_count=state.play_count,
        played_history=played_history,
        score=state.score,
    )