from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

from app.domain.models import (
    BidCall,
    BidMadeEvent,
    BiddingFinishedEvent,
    BidRecord,
    CallType,
    Contract,
    DomainEvent,
    GameState,
    Phase,
    Seat,
    Strain,
    Suit,
)
from app.domain.trick import NEXT_SEAT, PARTNER_SEAT, side_of

STRAIN_ORDER: dict[Strain, int] = {
    Suit.CLUBS: 1,
    Suit.DIAMONDS: 2,
    Suit.HEARTS: 3,
    Suit.SPADES: 4,
    "NT": 5,
}


@dataclass(frozen=True)
class BidValidationResult:
    valid: bool
    error_code: str | None = None
    error_message: str | None = None


@dataclass(frozen=True)
class BiddingOutcome:
    record: BidRecord
    bidding_finished: bool = False
    passed_out: bool = False
    contract: Contract | None = None
    events: list[DomainEvent] = field(default_factory=list)


def _bid_rank_value(level: int, strain: Strain) -> int:
    """將 1C..7NT 轉換為單調遞增整數以比較大小。"""
    return level * 10 + STRAIN_ORDER[strain]


def _find_last_contract_bid(auction: list[BidRecord]) -> BidRecord | None:
    """回傳目前叫牌序列中最後一個實質叫品（1C..7NT）。"""
    for rec in reversed(auction):
        if rec.call.call_type == CallType.BID:
            return rec
    return None


def _current_double_status(auction: list[BidRecord]) -> Literal[0, 1, 2]:
    """回傳最後一個實質叫品之後的加倍狀態（0: 無, 1: Double, 2: Redouble）。"""
    status: Literal[0, 1, 2] = 0
    for rec in auction:
        if rec.call.call_type == CallType.BID:
            status = 0
        elif rec.call.call_type == CallType.DOUBLE:
            status = 1
        elif rec.call.call_type == CallType.REDOUBLE:
            status = 2
    return status


def is_valid_bid(state: GameState, seat: Seat, call: BidCall) -> BidValidationResult:
    """驗證叫牌動作是否符合橋牌叫牌規則。"""
    if state.phase != Phase.BIDDING:
        return BidValidationResult(
            valid=False,
            error_code="INVALID_PHASE",
            error_message=f"Cannot make bid in phase {state.phase}.",
        )
    if state.turn_seat != seat:
        return BidValidationResult(
            valid=False,
            error_code="NOT_YOUR_TURN",
            error_message=f"Expected bid from {state.turn_seat}, got {seat}.",
        )

    if call.call_type == CallType.PASS:
        if call.level is not None or call.strain is not None:
            return BidValidationResult(
                valid=False,
                error_code="INVALID_CALL_PAYLOAD",
                error_message="PASS must not include level or strain.",
            )
        return BidValidationResult(valid=True)

    last_bid = _find_last_contract_bid(state.auction)
    double_status = _current_double_status(state.auction)

    if call.call_type == CallType.DOUBLE:
        if call.level is not None or call.strain is not None:
            return BidValidationResult(
                valid=False,
                error_code="INVALID_CALL_PAYLOAD",
                error_message="DBL must not include level or strain.",
            )
        if last_bid is None:
            return BidValidationResult(
                valid=False,
                error_code="NOTHING_TO_DOUBLE",
                error_message="Cannot double before any contract bid has been made.",
            )
        if side_of(last_bid.seat) == side_of(seat):
            return BidValidationResult(
                valid=False,
                error_code="CANNOT_DOUBLE_OWN_SIDE",
                error_message="Cannot double a contract bid made by your own partnership.",
            )
        if double_status != 0:
            return BidValidationResult(
                valid=False,
                error_code="ALREADY_DOUBLED",
                error_message="Last contract bid is already doubled or redoubled.",
            )
        return BidValidationResult(valid=True)

    if call.call_type == CallType.REDOUBLE:
        if call.level is not None or call.strain is not None:
            return BidValidationResult(
                valid=False,
                error_code="INVALID_CALL_PAYLOAD",
                error_message="RDBL must not include level or strain.",
            )
        if last_bid is None or double_status != 1:
            return BidValidationResult(
                valid=False,
                error_code="NOTHING_TO_REDOUBLE",
                error_message="Can only redouble an active double.",
            )
        if side_of(last_bid.seat) != side_of(seat):
            return BidValidationResult(
                valid=False,
                error_code="CANNOT_REDOUBLE_OPPONENT",
                error_message="Can only redouble when your partnership's bid was doubled.",
            )
        return BidValidationResult(valid=True)

    if call.call_type == CallType.BID:
        if call.level is None or call.strain is None:
            return BidValidationResult(
                valid=False,
                error_code="MISSING_BID_FIELDS",
                error_message="BID requires both level (1..7) and strain.",
            )
        if not (1 <= call.level <= 7) or call.strain not in STRAIN_ORDER:
            return BidValidationResult(
                valid=False,
                error_code="INVALID_BID_RANGE",
                error_message="Bid level must be 1..7 and strain must be C, D, H, S, or NT.",
            )
        if last_bid is not None:
            assert last_bid.call.level is not None and last_bid.call.strain is not None
            prev_val = _bid_rank_value(last_bid.call.level, last_bid.call.strain)
            curr_val = _bid_rank_value(call.level, call.strain)
            if curr_val <= prev_val:
                return BidValidationResult(
                    valid=False,
                    error_code="BID_TOO_LOW",
                    error_message="New bid must be higher than the previous contract bid.",
                )
        return BidValidationResult(valid=True)

    return BidValidationResult(
        valid=False,
        error_code="UNKNOWN_CALL_TYPE",
        error_message=f"Unsupported call type: {call.call_type}.",
    )


def resolve_contract(auction: list[BidRecord]) -> Contract | None:
    """從已結束的叫牌序列推導最終定約、莊家與夢家（四家皆 Pass 則回傳 None）。"""
    last_bid = _find_last_contract_bid(auction)
    if last_bid is None:
        return None

    assert last_bid.call.level is not None and last_bid.call.strain is not None
    winning_side = side_of(last_bid.seat)
    final_strain = last_bid.call.strain
    doubled = _current_double_status(auction)

    # 得標方中「第一個叫出最終定約花色/無王」的玩家即為莊家
    declarer = last_bid.seat
    for rec in auction:
        if (
            rec.call.call_type == CallType.BID
            and side_of(rec.seat) == winning_side
            and rec.call.strain == final_strain
        ):
            declarer = rec.seat
            break

    dummy = PARTNER_SEAT[declarer]
    return Contract(
        level=last_bid.call.level,
        strain=final_strain,
        doubled=doubled,
        declarer=declarer,
        dummy=dummy,
    )


def apply_bid(state: GameState, seat: Seat, call: BidCall) -> BiddingOutcome:
    """執行叫牌並更新狀態；若叫牌結束則確立定約並切換階段。"""
    validation = is_valid_bid(state, seat, call)
    if not validation.valid:
        raise ValueError(f"[{validation.error_code}] {validation.error_message}")

    record = BidRecord(seat=seat, call=call)
    state.auction.append(record)
    state.seq += 1

    events: list[DomainEvent] = [
        BidMadeEvent(
            room_id=state.room_id,
            board_no=state.board_no,
            seq=state.seq,
            seat=seat,
            call=call,
        )
    ]

    # 1. 首輪四家皆 Pass -> 流局
    if len(state.auction) == 4 and all(
        r.call.call_type == CallType.PASS for r in state.auction
    ):
        state.phase = Phase.FINISHED
        state.contract = None
        state.seq += 1
        events.append(
            BiddingFinishedEvent(
                room_id=state.room_id,
                board_no=state.board_no,
                seq=state.seq,
                contract=None,
            )
        )
        return BiddingOutcome(
            record=record,
            bidding_finished=True,
            passed_out=True,
            contract=None,
            events=events,
        )

    # 2. 已有實質叫品，且最後連續三家 Pass -> 叫牌結束，進入打牌階段
    has_contract_bid = _find_last_contract_bid(state.auction) is not None
    if has_contract_bid and len(state.auction) >= 4 and all(
        r.call.call_type == CallType.PASS for r in state.auction[-3:]
    ):
        contract = resolve_contract(state.auction)
        assert contract is not None
        state.contract = contract
        state.phase = Phase.PLAYING
        # 莊家左手邊（順時針下一家）負責首攻
        state.turn_seat = NEXT_SEAT[contract.declarer]
        state.seq += 1
        events.append(
            BiddingFinishedEvent(
                room_id=state.room_id,
                board_no=state.board_no,
                seq=state.seq,
                contract=contract,
            )
        )
        return BiddingOutcome(
            record=record,
            bidding_finished=True,
            passed_out=False,
            contract=contract,
            events=events,
        )

    # 3. 叫牌繼續，順時針輪到下一家
    state.turn_seat = NEXT_SEAT[seat]
    return BiddingOutcome(
        record=record,
        bidding_finished=False,
        passed_out=False,
        contract=None,
        events=events,
    )