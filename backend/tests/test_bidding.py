from __future__ import annotations

import pytest

from app.domain.bidding import apply_bid, is_valid_bid, resolve_contract
from app.domain.models import (
    BidCall,
    BidMadeEvent,
    BiddingFinishedEvent,
    BidRecord,
    CallType,
    Contract,
    GameState,
    Phase,
    Seat,
    Suit,
)


def _make_bidding_state(dealer: Seat = Seat.NORTH) -> GameState:
    return GameState(
        room_id="room_bid_01",
        board_no=1,
        seq=1,
        phase=Phase.BIDDING,
        dealer=dealer,
        turn_seat=dealer,
    )


def test_four_passes_passed_out_finishes_board() -> None:
    state = _make_bidding_state(dealer=Seat.NORTH)

    apply_bid(state, Seat.NORTH, BidCall(CallType.PASS))
    apply_bid(state, Seat.EAST, BidCall(CallType.PASS))
    apply_bid(state, Seat.SOUTH, BidCall(CallType.PASS))
    outcome = apply_bid(state, Seat.WEST, BidCall(CallType.PASS))

    assert outcome.bidding_finished is True
    assert outcome.passed_out is True
    assert outcome.contract is None
    assert state.phase == Phase.FINISHED
    assert state.contract is None
    assert any(
        isinstance(e, BiddingFinishedEvent) and e.contract is None
        for e in outcome.events
    )


def test_bid_level_and_strain_hierarchy_validation() -> None:
    state = _make_bidding_state(dealer=Seat.NORTH)

    # 北家叫 1H
    apply_bid(state, Seat.NORTH, BidCall(CallType.BID, level=1, strain=Suit.HEARTS))

    # 東家叫 1D（花色比 1H 低）應被拒絕
    low_strain = is_valid_bid(
        state, Seat.EAST, BidCall(CallType.BID, level=1, strain=Suit.DIAMONDS)
    )
    assert low_strain.valid is False
    assert low_strain.error_code == "BID_TOO_LOW"

    # 東家叫同階同花色 1H 應被拒絕
    same_bid = is_valid_bid(
        state, Seat.EAST, BidCall(CallType.BID, level=1, strain=Suit.HEARTS)
    )
    assert same_bid.valid is False
    assert same_bid.error_code == "BID_TOO_LOW"

    # 東家叫 1S 或 1NT 合法
    assert is_valid_bid(
        state, Seat.EAST, BidCall(CallType.BID, level=1, strain=Suit.SPADES)
    ).valid is True
    assert is_valid_bid(
        state, Seat.EAST, BidCall(CallType.BID, level=1, strain="NT")
    ).valid is True


def test_double_and_redouble_rules_and_reset_on_new_bid() -> None:
    state = _make_bidding_state(dealer=Seat.NORTH)

    # 尚無任何實質叫品時不能 Double
    no_bid_dbl = is_valid_bid(state, Seat.NORTH, BidCall(CallType.DOUBLE))
    assert no_bid_dbl.valid is False
    assert no_bid_dbl.error_code == "NOTHING_TO_DOUBLE"

    # 北家叫 2C，東家 Pass，南家不能 Double 搭檔北家的叫品
    apply_bid(state, Seat.NORTH, BidCall(CallType.BID, level=2, strain=Suit.CLUBS))
    apply_bid(state, Seat.EAST, BidCall(CallType.PASS))

    own_side_dbl = is_valid_bid(state, Seat.SOUTH, BidCall(CallType.DOUBLE))
    assert own_side_dbl.valid is False
    assert own_side_dbl.error_code == "CANNOT_DOUBLE_OWN_SIDE"

    # 南家 Pass 後，西家可以 Double
    apply_bid(state, Seat.SOUTH, BidCall(CallType.PASS))
    apply_bid(state, Seat.WEST, BidCall(CallType.DOUBLE))

    # 北家不能 Double 己方叫品，但可以 Redouble
    own_side_after_dbl = is_valid_bid(state, Seat.NORTH, BidCall(CallType.DOUBLE))
    assert own_side_after_dbl.valid is False
    assert own_side_after_dbl.error_code == "CANNOT_DOUBLE_OWN_SIDE"

    apply_bid(state, Seat.NORTH, BidCall(CallType.REDOUBLE))

    # 東家不能在已 Redouble 時再 Redouble
    opp_rdbl = is_valid_bid(state, Seat.EAST, BidCall(CallType.REDOUBLE))
    assert opp_rdbl.valid is False
    assert opp_rdbl.error_code == "NOTHING_TO_REDOUBLE"

    # 東家改叫 2D 後，加倍狀態重置（doubled=0）
    apply_bid(state, Seat.EAST, BidCall(CallType.BID, level=2, strain=Suit.DIAMONDS))
    apply_bid(state, Seat.SOUTH, BidCall(CallType.PASS))
    apply_bid(state, Seat.WEST, BidCall(CallType.PASS))
    outcome = apply_bid(state, Seat.NORTH, BidCall(CallType.PASS))

    assert outcome.bidding_finished is True
    assert outcome.contract == Contract(
        level=2,
        strain=Suit.DIAMONDS,
        doubled=0,
        declarer=Seat.EAST,
        dummy=Seat.WEST,
    )

    # 獨立情境：已由西家 Double 後，對手東家再次嘗試 Double 應回傳 ALREADY_DOUBLED
    dbl_state = _make_bidding_state(dealer=Seat.NORTH)
    apply_bid(dbl_state, Seat.NORTH, BidCall(CallType.BID, level=2, strain=Suit.CLUBS))
    apply_bid(dbl_state, Seat.EAST, BidCall(CallType.PASS))
    apply_bid(dbl_state, Seat.SOUTH, BidCall(CallType.PASS))
    apply_bid(dbl_state, Seat.WEST, BidCall(CallType.DOUBLE))
    apply_bid(dbl_state, Seat.NORTH, BidCall(CallType.PASS))

    already_dbl = is_valid_bid(dbl_state, Seat.EAST, BidCall(CallType.DOUBLE))
    assert already_dbl.valid is False
    assert already_dbl.error_code == "ALREADY_DOUBLED"


def test_declarer_is_first_player_in_partnership_to_bid_final_strain() -> None:
    state = _make_bidding_state(dealer=Seat.NORTH)

    # 北家先叫 1NT，東家 Pass，南家加叫到 3NT，三家 Pass 結束
    # 雖然最後是南家叫出 3NT，但北家先叫過 NT，故莊家應為北家（NORTH）、夢家為南家（SOUTH）
    apply_bid(state, Seat.NORTH, BidCall(CallType.BID, level=1, strain="NT"))
    apply_bid(state, Seat.EAST, BidCall(CallType.PASS))
    apply_bid(state, Seat.SOUTH, BidCall(CallType.BID, level=3, strain="NT"))
    apply_bid(state, Seat.WEST, BidCall(CallType.PASS))
    apply_bid(state, Seat.NORTH, BidCall(CallType.PASS))
    outcome = apply_bid(state, Seat.EAST, BidCall(CallType.PASS))

    assert outcome.bidding_finished is True
    assert outcome.passed_out is False
    assert outcome.contract == Contract(
        level=3,
        strain="NT",
        doubled=0,
        declarer=Seat.NORTH,
        dummy=Seat.SOUTH,
    )
    assert state.phase == Phase.PLAYING
    # 莊家在北家，首攻應輪到莊家左手邊的東家（EAST）
    assert state.turn_seat == Seat.EAST
    assert any(isinstance(e, BidMadeEvent) for e in outcome.events)


def test_wrong_turn_raises_value_error() -> None:
    state = _make_bidding_state(dealer=Seat.NORTH)
    with pytest.raises(ValueError, match="NOT_YOUR_TURN"):
        apply_bid(state, Seat.SOUTH, BidCall(CallType.PASS))


def test_resolve_contract_with_redouble() -> None:
    auction = [
        BidRecord(Seat.EAST, BidCall(CallType.BID, level=4, strain=Suit.SPADES)),
        BidRecord(Seat.SOUTH, BidCall(CallType.DOUBLE)),
        BidRecord(Seat.WEST, BidCall(CallType.REDOUBLE)),
        BidRecord(Seat.NORTH, BidCall(CallType.PASS)),
        BidRecord(Seat.EAST, BidCall(CallType.PASS)),
        BidRecord(Seat.SOUTH, BidCall(CallType.PASS)),
    ]
    contract = resolve_contract(auction)
    assert contract == Contract(
        level=4,
        strain=Suit.SPADES,
        doubled=2,
        declarer=Seat.EAST,
        dummy=Seat.WEST,
    )