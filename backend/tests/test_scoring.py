from __future__ import annotations

import pytest

from app.domain.models import (
    Contract,
    GameState,
    Phase,
    ScoreResult,
    Seat,
    Suit,
)
from app.domain.scoring import (
    ScoringContext,
    apply_round_score,
    score_contract,
)


def test_partscore_made_non_vulnerable_with_overtricks() -> None:
    # 2S 做出 9 墩（需要 8 墩，超 1 墩）：
    # 定約分 2 * 30 = 60（未滿 100，部分定約獎分 +50），超墩 1 * 30 = 30 -> 合計 110
    contract = Contract(
        level=2,
        strain=Suit.SPADES,
        doubled=0,
        declarer=Seat.SOUTH,
        dummy=Seat.NORTH,
    )
    res = score_contract(
        ScoringContext(contract=contract, declarer_tricks=9, vulnerable=False)
    )
    assert res == ScoreResult(ns_score=140, ew_score=0, tricks_delta=1, made=True)


def test_nt_game_made_vulnerable_exact() -> None:
    # 3NT 做出剛好 9 墩，有身價：
    # 定約分 40 + 2 * 30 = 100（成局，有身價獎分 +500）-> 合計 600
    contract = Contract(
        level=3,
        strain="NT",
        doubled=0,
        declarer=Seat.EAST,
        dummy=Seat.WEST,
    )
    res = score_contract(
        ScoringContext(contract=contract, declarer_tricks=9, vulnerable=True)
    )
    assert res == ScoreResult(ns_score=0, ew_score=600, tricks_delta=0, made=True)


def test_small_and_grand_slam_made() -> None:
    # 6H 小滿貫做出 12 墩，非身價：
    # 定約分 6 * 30 = 180（成局 +300）+ 小滿貫 +500 -> 合計 980
    small_slam = Contract(
        level=6,
        strain=Suit.HEARTS,
        doubled=0,
        declarer=Seat.NORTH,
        dummy=Seat.SOUTH,
    )
    res_small = score_contract(
        ScoringContext(contract=small_slam, declarer_tricks=12, vulnerable=False)
    )
    assert res_small == ScoreResult(
        ns_score=980, ew_score=0, tricks_delta=0, made=True
    )

    # 7NT 大滿貫做出 13 墩，有身價：
    # 定約分 40 + 6 * 30 = 220（成局 +500）+ 大滿貫 +1500 -> 合計 2220
    grand_slam = Contract(
        level=7,
        strain="NT",
        doubled=0,
        declarer=Seat.WEST,
        dummy=Seat.EAST,
    )
    res_grand = score_contract(
        ScoringContext(contract=grand_slam, declarer_tricks=13, vulnerable=True)
    )
    assert res_grand == ScoreResult(
        ns_score=0, ew_score=2220, tricks_delta=0, made=True
    )


def test_doubled_and_redoubled_contract_made_with_overtricks() -> None:
    # 1C 加倍做出 8 墩（超 1 墩），有身價：
    # 定約分 (1 * 20) * 2 = 40（未滿 100，部分定約 +50）+ 加倍獎分 +50 + 超墩 1 * 200 = 340
    dbl_contract = Contract(
        level=1,
        strain=Suit.CLUBS,
        doubled=1,
        declarer=Seat.SOUTH,
        dummy=Seat.NORTH,
    )
    res_dbl = score_contract(
        ScoringContext(contract=dbl_contract, declarer_tricks=8, vulnerable=True)
    )
    assert res_dbl == ScoreResult(
        ns_score=340, ew_score=0, tricks_delta=1, made=True
    )

    # 1C 再加倍做出 8 墩（超 1 墩），非身價：
    # 定約分 (1 * 20) * 4 = 80（未滿 100，部分定約 +50）+ 再加倍獎分 +100 + 超墩 1 * 200 = 430
    rdbl_contract = Contract(
        level=1,
        strain=Suit.CLUBS,
        doubled=2,
        declarer=Seat.SOUTH,
        dummy=Seat.NORTH,
    )
    res_rdbl = score_contract(
        ScoringContext(contract=rdbl_contract, declarer_tricks=8, vulnerable=False)
    )
    assert res_rdbl == ScoreResult(
        ns_score=430, ew_score=0, tricks_delta=1, made=True
    )


def test_undertricks_undoubled_doubled_and_redoubled() -> None:
    # 莊家在 NS，定約 4S（需 10 墩），只拿 8 墩（宕 2 墩）：
    contract = Contract(
        level=4,
        strain=Suit.SPADES,
        doubled=0,
        declarer=Seat.SOUTH,
        dummy=Seat.NORTH,
    )
    # 未加倍、有身價：宕 2 墩 * 100 = 200 分歸 EW
    res_vuln_down2 = score_contract(
        ScoringContext(contract=contract, declarer_tricks=8, vulnerable=True)
    )
    assert res_vuln_down2 == ScoreResult(
        ns_score=0, ew_score=200, tricks_delta=-2, made=False
    )

    # 加倍、非身價、宕 3 墩：第1墩 100 + 第2~3墩各 200 = 500 分歸 EW
    dbl_contract = Contract(
        level=4,
        strain=Suit.SPADES,
        doubled=1,
        declarer=Seat.SOUTH,
        dummy=Seat.NORTH,
    )
    res_dbl_down3 = score_contract(
        ScoringContext(contract=dbl_contract, declarer_tricks=7, vulnerable=False)
    )
    assert res_dbl_down3 == ScoreResult(
        ns_score=0, ew_score=500, tricks_delta=-3, made=False
    )

    # 再加倍、非身價、宕 3 墩：加倍 500 * 2 = 1000 分歸 EW
    rdbl_contract = Contract(
        level=4,
        strain=Suit.SPADES,
        doubled=2,
        declarer=Seat.SOUTH,
        dummy=Seat.NORTH,
    )
    res_rdbl_down3 = score_contract(
        ScoringContext(contract=rdbl_contract, declarer_tricks=7, vulnerable=False)
    )
    assert res_rdbl_down3 == ScoreResult(
        ns_score=0, ew_score=1000, tricks_delta=-3, made=False
    )


def test_apply_round_score_updates_gamestate_and_handles_passed_out() -> None:
    # 正常結算情境（EW 莊家 2H 拿 8 墩，非身價 -> 140 分歸 EW）
    state = GameState(
        room_id="room_score_01",
        board_no=2,
        seq=60,
        phase=Phase.FINISHED,
        dealer=Seat.EAST,
        turn_seat=Seat.EAST,
        contract=Contract(
            level=2,
            strain=Suit.HEARTS,
            doubled=0,
            declarer=Seat.EAST,
            dummy=Seat.WEST,
        ),
        tricks_won={"NS": 5, "EW": 8},
    )
    result = apply_round_score(state, vulnerable=False)
    assert result == ScoreResult(ns_score=0, ew_score=110, tricks_delta=0, made=True)
    assert state.score == result

    # 流局情境（contract 為 None）
    passed_out_state = GameState(
        room_id="room_score_01",
        board_no=3,
        seq=65,
        phase=Phase.FINISHED,
        dealer=Seat.SOUTH,
        turn_seat=Seat.SOUTH,
        contract=None,
    )
    passed_res = apply_round_score(passed_out_state, vulnerable=True)
    assert passed_res == ScoreResult(ns_score=0, ew_score=0, tricks_delta=0, made=False)
    assert passed_out_state.score == passed_res


def test_invalid_declarer_tricks_raises() -> None:
    contract = Contract(
        level=1,
        strain=Suit.CLUBS,
        doubled=0,
        declarer=Seat.NORTH,
        dummy=Seat.SOUTH,
    )
    with pytest.raises(ValueError, match="declarer_tricks"):
        score_contract(
            ScoringContext(contract=contract, declarer_tricks=14, vulnerable=False)
        )