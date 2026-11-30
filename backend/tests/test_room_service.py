from __future__ import annotations

import random

import pytest

from app.application.room_service import RoomService, SeqMismatchError
from app.domain.models import (
    BidCall,
    CallType,
    Contract,
    Phase,
    Seat,
    Suit,
)


def test_join_room_seat_assignment_conflict_and_reconnect() -> None:
    svc = RoomService(rng=random.Random(20261130))
    svc.create_or_start_board(room_id="room_svc_01", board_no=1, dealer=Seat.NORTH)

    # u1 指定坐 SOUTH，u2 搶同座位應被擋下
    a1 = svc.join_room("room_svc_01", "u1", preferred_seat=Seat.SOUTH)
    assert a1.seat == Seat.SOUTH

    with pytest.raises(ValueError, match="SEAT_TAKEN"):
        svc.join_room("room_svc_01", "u2", preferred_seat=Seat.SOUTH)

    # u2 不指定座位，應依 Seat 順序自動分配第一個空位（NORTH）
    a2 = svc.join_room("room_svc_01", "u2")
    assert a2.seat == Seat.NORTH

    # u1 斷線重連，應取回原本的 SOUTH 座位
    reconnect_u1 = svc.join_room("room_svc_01", "u1")
    assert reconnect_u1.seat == Seat.SOUTH


def test_expected_seq_mismatch_raises_and_preserves_state() -> None:
    svc = RoomService(rng=random.Random(42))
    state = svc.create_or_start_board(room_id="room_seq_01", board_no=1, dealer=Seat.NORTH)
    assert state.seq == 0

    with pytest.raises(SeqMismatchError):
        svc.submit_bid(
            room_id="room_seq_01",
            actor_seat=Seat.NORTH,
            call=BidCall(CallType.PASS),
            expected_seq=99,
        )

    assert svc.get_state("room_seq_01").seq == 0


def test_bidding_lead_dummy_reveal_and_view_masking() -> None:
    svc = RoomService(rng=random.Random(20261130))
    svc.create_or_start_board(room_id="room_play_01", board_no=1, dealer=Seat.NORTH)

    # 叫牌定約：NORTH 叫 1C，其餘三家 PASS -> 定約 1C（莊家 NORTH，夢家 SOUTH，首攻 EAST）
    svc.submit_bid("room_play_01", Seat.NORTH, BidCall(CallType.BID, level=1, strain=Suit.CLUBS), expected_seq=0)
    svc.submit_bid("room_play_01", Seat.EAST, BidCall(CallType.PASS), expected_seq=1)
    svc.submit_bid("room_play_01", Seat.SOUTH, BidCall(CallType.PASS), expected_seq=2)
    bid_res = svc.submit_bid("room_play_01", Seat.WEST, BidCall(CallType.PASS), expected_seq=3)

    assert bid_res.bidding_finished is True
    assert bid_res.state.phase == Phase.PLAYING
    assert bid_res.state.contract == Contract(
        level=1,
        strain=Suit.CLUBS,
        doubled=0,
        declarer=Seat.NORTH,
        dummy=Seat.SOUTH,
    )
    assert bid_res.state.turn_seat == Seat.EAST

    # 首攻前：夢家 SOUTH 手牌尚未攤牌（dummy_hand 為 None）
    east_view_before = svc.get_player_view("room_play_01", viewer_seat=Seat.EAST)
    assert east_view_before.dummy_revealed is False
    assert east_view_before.dummy_hand is None

    # 東家打出第一張手牌，觸發夢家攤牌
    lead_card = east_view_before.my_hand[0]
    play_res = svc.submit_play_card(
        "room_play_01",
        actor_seat=Seat.EAST,
        card=lead_card,
        expected_seq=bid_res.state.seq,
    )
    assert play_res.state.dummy_revealed is True

    views = svc.get_all_player_views("room_play_01")
    assert views[Seat.WEST].dummy_hand == svc.get_state("room_play_01").hands[Seat.SOUTH]
    assert len(views[Seat.EAST].my_hand) == 12


def test_full_board_via_room_service_reaches_finished_and_scores() -> None:
    svc = RoomService(rng=random.Random(20261130))
    svc.create_or_start_board(room_id="room_full_01", board_no=1, dealer=Seat.NORTH)

    svc.submit_bid("room_full_01", Seat.NORTH, BidCall(CallType.BID, level=1, strain="NT"))
    svc.submit_bid("room_full_01", Seat.EAST, BidCall(CallType.PASS))
    svc.submit_bid("room_full_01", Seat.SOUTH, BidCall(CallType.PASS))
    svc.submit_bid("room_full_01", Seat.WEST, BidCall(CallType.PASS))

    last_res = None
    for _ in range(52):
        st = svc.get_state("room_full_01")
        assert st.contract is not None
        turn = st.turn_seat
        actor = st.contract.declarer if turn == st.contract.dummy else turn
        hand = st.hands[turn]

        chosen = hand[0]
        if st.current_trick:
            lead_suit = st.current_trick[0].card.suit
            for c in hand:
                if c.suit == lead_suit:
                    chosen = c
                    break

        last_res = svc.submit_play_card(
            room_id="room_full_01",
            actor_seat=actor,
            card=chosen,
            expected_seq=st.seq,
            vulnerable=False,
        )

    assert last_res is not None
    assert last_res.round_finished is True
    final_state = svc.get_state("room_full_01")
    assert final_state.phase == Phase.FINISHED
    assert final_state.score is not None
    assert final_state.score.ns_score + final_state.score.ew_score > 0