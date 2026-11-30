from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

from app.domain.models import (
    Card,
    CompletedTrick,
    Contract,
    DomainEvent,
    DummyRevealedEvent,
    GameState,
    Phase,
    PlayRecord,
    Seat,
    Suit,
    TrickCard,
    TrickCompletedEvent,
    CardPlayedEvent,
)

NEXT_SEAT: dict[Seat, Seat] = {
    Seat.NORTH: Seat.EAST,
    Seat.EAST: Seat.SOUTH,
    Seat.SOUTH: Seat.WEST,
    Seat.WEST: Seat.NORTH,
}

PARTNER_SEAT: dict[Seat, Seat] = {
    Seat.NORTH: Seat.SOUTH,
    Seat.SOUTH: Seat.NORTH,
    Seat.EAST: Seat.WEST,
    Seat.WEST: Seat.EAST,
}


def side_of(seat: Seat) -> Literal["NS", "EW"]:
    """回傳方位所屬搭檔陣營（南北方 NS / 東西方 EW）。"""
    return "NS" if seat in (Seat.NORTH, Seat.SOUTH) else "EW"


@dataclass(frozen=True)
class PlayValidationResult:
    valid: bool
    error_code: str | None = None
    error_message: str | None = None


@dataclass(frozen=True)
class PlayOutcome:
    record: PlayRecord
    dummy_revealed: bool = False
    completed_trick: CompletedTrick | None = None
    round_finished: bool = False
    events: list[DomainEvent] = field(default_factory=list)


def _effective_hand_owner(state: GameState) -> Seat | None:
    """回傳目前有權送出牌張的座位（若輪到夢家，由莊家代打）。"""
    if state.phase != Phase.PLAYING or state.contract is None:
        return None
    if state.turn_seat == state.contract.dummy:
        return state.contract.declarer
    return state.turn_seat


def has_suit(hand: list[Card], suit: Suit) -> bool:
    """檢查手牌中是否持有指定花色。"""
    return any(card.suit == suit for card in hand)


def is_valid_play(state: GameState, actor_seat: Seat, card: Card) -> PlayValidationResult:
    """驗證出牌是否合法（階段、出牌權限、持有手牌、跟花規則）。"""
    if state.phase != Phase.PLAYING:
        return PlayValidationResult(
            valid=False,
            error_code="INVALID_PHASE",
            error_message=f"Cannot play card in phase {state.phase}.",
        )
    if state.contract is None:
        return PlayValidationResult(
            valid=False,
            error_code="NO_CONTRACT",
            error_message="No active contract for playing phase.",
        )
    if state.play_count >= 52 or len(state.completed_tricks) >= 13:
        return PlayValidationResult(
            valid=False,
            error_code="BOARD_ALREADY_COMPLETED",
            error_message="All 13 tricks (52 cards) have already been played.",
        )

    expected_actor = _effective_hand_owner(state)
    if expected_actor != actor_seat:
        return PlayValidationResult(
            valid=False,
            error_code="NOT_YOUR_TURN",
            error_message=f"Expected action from {expected_actor}, got {actor_seat}.",
        )

    target_hand = state.hands.get(state.turn_seat, [])
    if card not in target_hand:
        return PlayValidationResult(
            valid=False,
            error_code="CARD_NOT_IN_HAND",
            error_message=f"Card {card.suit}{card.rank.value} is not in {state.turn_seat}'s hand.",
        )

    # 若本墩已有首攻牌，必須跟首攻花色（除非手中已無該花色）
    if state.current_trick:
        lead_suit = state.current_trick[0].card.suit
        if card.suit != lead_suit and has_suit(target_hand, lead_suit):
            return PlayValidationResult(
                valid=False,
                error_code="MUST_FOLLOW_SUIT",
                error_message=f"Must follow lead suit {lead_suit}.",
            )

    return PlayValidationResult(valid=True)


def determine_trick_winner(trick_cards: list[TrickCard], contract: Contract) -> Seat:
    """依王牌/無王、首攻花色與點數大小（2..10, J, Q, K, A）判定贏墩方位。"""
    if len(trick_cards) != 4:
        raise ValueError(f"Expected 4 cards in a trick, got {len(trick_cards)}.")

    lead_suit = trick_cards[0].card.suit
    trump_suit: Suit | None = None if contract.strain == "NT" else contract.strain

    trump_plays = [tc for tc in trick_cards if trump_suit is not None and tc.card.suit == trump_suit]
    if trump_plays:
        # Rank 為 IntEnum（2..14），可直接比大小
        winner = max(trump_plays, key=lambda tc: tc.card.rank.value)
        return winner.seat

    lead_suit_plays = [tc for tc in trick_cards if tc.card.suit == lead_suit]
    winner = max(lead_suit_plays, key=lambda tc: tc.card.rank.value)
    return winner.seat


def apply_card_play(state: GameState, actor_seat: Seat, card: Card) -> PlayOutcome:
    """在通過驗證後更新手牌、52 長度出牌陣列、墩次與序號（seq）。

    注意：此函式會直接更新傳入的 state（建議呼叫端在單房鎖內操作，或先深拷貝 state）。
    """
    validation = is_valid_play(state, actor_seat, card)
    if not validation.valid:
        raise ValueError(f"[{validation.error_code}] {validation.error_message}")

    assert state.contract is not None

    played_from_seat = state.turn_seat
    step = state.play_count

    # 1. 從出牌方手牌移除該張牌（維持其餘牌順序，不重新排序）
    state.hands[played_from_seat].remove(card)

    # 2. 寫入 Server 端長度 52 的出牌陣列
    record = PlayRecord(step=step, seat=played_from_seat, card=card)
    state.play_array[step] = record
    state.play_count += 1
    state.seq += 1

    events: list[DomainEvent] = [
        CardPlayedEvent(
            room_id=state.room_id,
            board_no=state.board_no,
            seq=state.seq,
            step=step,
            seat=played_from_seat,
            card=card,
        )
    ]

    # 3. 加入當前墩
    lead_seat = state.current_trick[0].seat if state.current_trick else played_from_seat
    state.current_trick.append(TrickCard(seat=played_from_seat, card=card))

    # 4. 首攻牌打出後，夢家攤牌
    dummy_revealed_now = False
    if step == 0 and not state.dummy_revealed:
        state.dummy_revealed = True
        dummy_revealed_now = True
        state.seq += 1
        events.append(
            DummyRevealedEvent(
                room_id=state.room_id,
                board_no=state.board_no,
                seq=state.seq,
                dummy_seat=state.contract.dummy,
            )
        )

    # 5. 檢查是否滿 4 張完成一墩
    completed_trick: CompletedTrick | None = None
    round_finished = False

    if len(state.current_trick) == 4:
        trick_no = len(state.completed_tricks) + 1
        winner = determine_trick_winner(state.current_trick, state.contract)
        completed_trick = CompletedTrick(
            trick_no=trick_no,
            lead_seat=lead_seat,
            cards=list(state.current_trick),
            winner_seat=winner,
        )
        state.completed_tricks.append(completed_trick)
        state.tricks_won[side_of(winner)] += 1
        state.current_trick.clear()

        state.seq += 1
        events.append(
            TrickCompletedEvent(
                room_id=state.room_id,
                board_no=state.board_no,
                seq=state.seq,
                trick_no=trick_no,
                winner_seat=winner,
            )
        )

        if trick_no == 13 or state.play_count == 52:
            round_finished = True
        else:
            # 下一墩由本墩贏家首攻
            state.turn_seat = winner
    else:
        # 同一墩內依順時針輪到下一家
        state.turn_seat = NEXT_SEAT[played_from_seat]

    return PlayOutcome(
        record=record,
        dummy_revealed=dummy_revealed_now,
        completed_trick=completed_trick,
        round_finished=round_finished,
        events=events,
    )