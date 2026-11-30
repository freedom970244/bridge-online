from __future__ import annotations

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
from app.domain.projection import project_state_for_seat


def _sample_hands() -> dict[Seat, list[Card]]:
    return {
        Seat.NORTH: [Card(Suit.SPADES, Rank.K), Card(Suit.CLUBS, Rank.R2)],
        Seat.EAST: [Card(Suit.HEARTS, Rank.A), Card(Suit.DIAMONDS, Rank.R9)],
        Seat.SOUTH: [Card(Suit.DIAMONDS, Rank.Q), Card(Suit.SPADES, Rank.R3)],
        Seat.WEST: [Card(Suit.CLUBS, Rank.J), Card(Suit.HEARTS, Rank.R4)],
    }


def test_hides_other_hands_and_dummy_before_reveal() -> None:
    contract = Contract(
        level=3,
        strain="NT",
        doubled=0,
        declarer=Seat.SOUTH,
        dummy=Seat.NORTH,
    )
    state = GameState(
        room_id="room_proj_01",
        board_no=1,
        seq=5,
        phase=Phase.PLAYING,
        dealer=Seat.NORTH,
        turn_seat=Seat.WEST,
        hands=_sample_hands(),
        contract=contract,
        dummy_revealed=False,
        auction=[BidRecord(Seat.SOUTH, BidCall(CallType.BID, level=3, strain="NT"))],
    )

    west_view = project_state_for_seat(state, viewer_seat=Seat.WEST)
    assert west_view.viewer_seat == Seat.WEST
    assert west_view.my_hand == [Card(Suit.CLUBS, Rank.J), Card(Suit.HEARTS, Rank.R4)]
    assert west_view.dummy_seat == Seat.NORTH
    assert west_view.dummy_revealed is False
    assert west_view.dummy_hand is None
    assert west_view.revealed_hands is None
    assert west_view.hand_counts == {
        Seat.NORTH: 2,
        Seat.EAST: 2,
        Seat.SOUTH: 2,
        Seat.WEST: 2,
    }


def test_reveals_dummy_hand_after_lead_card_and_preserves_order() -> None:
    contract = Contract(
        level=2,
        strain=Suit.HEARTS,
        doubled=0,
        declarer=Seat.SOUTH,
        dummy=Seat.NORTH,
    )
    lead_record = PlayRecord(
        step=0,
        seat=Seat.WEST,
        card=Card(Suit.CLUBS, Rank.J),
    )
    play_array: list[PlayRecord | None] = [None] * 52
    play_array[0] = lead_record

    state = GameState(
        room_id="room_proj_01",
        board_no=1,
        seq=6,
        phase=Phase.PLAYING,
        dealer=Seat.NORTH,
        turn_seat=Seat.NORTH,
        hands=_sample_hands(),
        contract=contract,
        dummy_revealed=True,
        current_trick=[TrickCard(seat=Seat.WEST, card=Card(Suit.CLUBS, Rank.J))],
        play_array=play_array,
        play_count=1,
    )

    east_view = project_state_for_seat(state, viewer_seat=Seat.EAST)
    assert east_view.my_hand == [Card(Suit.HEARTS, Rank.A), Card(Suit.DIAMONDS, Rank.R9)]
    assert east_view.dummy_revealed is True
    # 夢家 NORTH 手牌順序維持原有順序，不排序
    assert east_view.dummy_hand == [Card(Suit.SPADES, Rank.K), Card(Suit.CLUBS, Rank.R2)]
    assert east_view.played_history == [lead_record]
    assert len(east_view.current_trick) == 1


def test_spectator_view_has_empty_my_hand() -> None:
    state = GameState(
        room_id="room_proj_01",
        board_no=1,
        seq=1,
        phase=Phase.BIDDING,
        dealer=Seat.EAST,
        turn_seat=Seat.EAST,
        hands=_sample_hands(),
    )

    spec_view = project_state_for_seat(state, viewer_seat=None)
    assert spec_view.viewer_seat is None
    assert spec_view.my_hand == []
    assert spec_view.dummy_hand is None
    assert spec_view.hand_counts[Seat.NORTH] == 2


def test_finished_phase_respects_reveal_flag_and_includes_score() -> None:
    score = ScoreResult(ns_score=420, ew_score=0, tricks_delta=0, made=True)
    state = GameState(
        room_id="room_proj_01",
        board_no=1,
        seq=62,
        phase=Phase.FINISHED,
        dealer=Seat.NORTH,
        turn_seat=Seat.NORTH,
        hands=_sample_hands(),
        contract=Contract(
            level=4,
            strain=Suit.SPADES,
            doubled=0,
            declarer=Seat.SOUTH,
            dummy=Seat.NORTH,
        ),
        score=score,
    )

    revealed_view = project_state_for_seat(
        state, viewer_seat=Seat.EAST, reveal_all_on_finished=True
    )
    assert revealed_view.score == score
    assert revealed_view.revealed_hands == _sample_hands()

    hidden_view = project_state_for_seat(
        state, viewer_seat=Seat.EAST, reveal_all_on_finished=False
    )
    assert hidden_view.revealed_hands is None