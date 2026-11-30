from __future__ import annotations

import random

import pytest

from app.domain.engine import Command, build_player_views, new_board, step
from app.domain.models import (
    BidCall,
    CallType,
    Card,
    Contract,
    Phase,
    Seat,
    Suit,
)


def test_new_board_deals_52_unique_cards_and_sets_bidding_phase() -> None:
    state = new_board(
        room_id="room_eng_01",
        board_no=1,
        dealer=Seat.NORTH,
        rng=random.Random(20261130),
        round_robin=False,
    )

    assert state.room_id == "room_eng_01"
    assert state.board_no == 1
    assert state.phase == Phase.BIDDING
    assert state.dealer == Seat.NORTH
    assert state.turn_seat == Seat.NORTH

    all_cards: list[Card] = []
    for seat in Seat:
        hand = state.hands[seat]
        assert len(hand) == 13
        all_cards.extend(hand)

    assert len(all_cards) == 52
    assert len(set(all_cards)) == 52


def test_invalid_command_does_not_mutate_original_state_when_not_in_place() -> None:
    state = new_board(
        room_id="room_eng_01",
        board_no=1,
        dealer=Seat.NORTH,
        rng=random.Random(42),
    )
    seq_before = state.seq
    turn_before = state.turn_seat

    with pytest.raises(ValueError, match="NOT_YOUR_TURN"):
        step(
            state,
            Command(
                action="BID",
                actor_seat=Seat.SOUTH,
                payload={"call": BidCall(CallType.PASS)},
            ),
        )

    assert state.seq == seq_before
    assert state.turn_seat == turn_before


def test_passed_out_board_finishes_with_zero_score() -> None:
    state = new_board(
        room_id="room_eng_01",
        board_no=1,
        dealer=Seat.EAST,
        rng=random.Random(7),
    )

    for seat in [Seat.EAST, Seat.SOUTH, Seat.WEST, Seat.NORTH]:
        res = step(
            state,
            Command(
                action="BID",
                actor_seat=seat,
                payload={"call": BidCall(CallType.PASS)},
            ),
            in_place=True,
        )

    assert res.bidding_finished is True
    assert res.passed_out is True
    assert res.round_finished is True
    assert state.phase == Phase.FINISHED
    assert state.contract is None
    assert state.score is not None
    assert state.score.ns_score == 0
    assert state.score.ew_score == 0


def test_full_board_from_bidding_to_playing_and_scoring() -> None:
    state = new_board(
        room_id="room_eng_01",
        board_no=2,
        dealer=Seat.NORTH,
        rng=random.Random(20261130),
        round_robin=False,
    )

    # 叫牌：北家 1C，東家 Pass，南家 Pass，西家 Pass -> 定約 1C（莊家 NORTH，夢家 SOUTH）
    step(
        state,
        Command(
            action="BID",
            actor_seat=Seat.NORTH,
            payload={"call": BidCall(CallType.BID, level=1, strain=Suit.CLUBS)},
        ),
        in_place=True,
    )
    step(state, Command(action="BID", actor_seat=Seat.EAST, payload={"call": BidCall(CallType.PASS)}), in_place=True)
    step(state, Command(action="BID", actor_seat=Seat.SOUTH, payload={"call": BidCall(CallType.PASS)}), in_place=True)
    bid_end = step(
        state,
        Command(action="BID", actor_seat=Seat.WEST, payload={"call": BidCall(CallType.PASS)}),
        in_place=True,
    )

    assert bid_end.bidding_finished is True
    assert state.phase == Phase.PLAYING
    assert state.contract == Contract(
        level=1,
        strain=Suit.CLUBS,
        doubled=0,
        declarer=Seat.NORTH,
        dummy=Seat.SOUTH,
    )
    # 莊家在北家，首攻應由東家開始
    assert state.turn_seat == Seat.EAST

    # 依合法出牌規則走完 52 張牌（13 墩）
    last_step = None
    for _ in range(52):
        assert state.contract is not None
        current_turn = state.turn_seat
        actor = (
            state.contract.declarer
            if current_turn == state.contract.dummy
            else current_turn
        )
        hand = state.hands[current_turn]
        chosen_card = hand[0]
        if state.current_trick:
            lead_suit = state.current_trick[0].card.suit
            for c in hand:
                if c.suit == lead_suit:
                    chosen_card = c
                    break

        last_step = step(
            state,
            Command(
                action="PLAY_CARD",
                actor_seat=actor,
                payload={"card": chosen_card},
            ),
            vulnerable=False,
            in_place=True,
        )

    assert last_step is not None
    assert last_step.round_finished is True
    assert state.phase == Phase.FINISHED
    assert state.play_count == 52
    assert len(state.completed_tricks) == 13
    assert state.score is not None
    assert state.score.ns_score + state.score.ew_score > 0

    views = build_player_views(state, reveal_all_on_finished=True)
    assert set(views.keys()) == set(Seat)
    assert views[Seat.NORTH].score == state.score
    assert views[Seat.WEST].revealed_hands is not None