from __future__ import annotations

from dataclasses import dataclass

from app.domain.models import Contract, GameState, ScoreResult, Seat, Suit
from app.domain.trick import side_of


@dataclass(frozen=True)
class ScoringContext:
    """單一副牌的計分輸入資訊。"""

    contract: Contract
    declarer_tricks: int
    vulnerable: bool


def _base_trick_value(strain: Suit | str) -> int:
    if strain in (Suit.CLUBS, Suit.DIAMONDS):
        return 20
    if strain in (Suit.HEARTS, Suit.SPADES):
        return 30
    if strain == "NT":
        return 30
    raise ValueError(f"Unsupported strain: {strain}")


def _contract_trick_points(contract: Contract) -> int:
    """計算定約本身（不含超墩）的基礎分數。"""
    if contract.strain == "NT":
        base = 40 + (contract.level - 1) * 30
    else:
        base = contract.level * _base_trick_value(contract.strain)

    if contract.doubled == 1:
        return base * 2
    if contract.doubled == 2:
        return base * 4
    return base


def _overtrick_points(contract: Contract, overtricks: int, vulnerable: bool) -> int:
    if overtricks <= 0:
        return 0

    if contract.doubled == 0:
        per_trick = _base_trick_value(contract.strain)
        return overtricks * per_trick

    per_trick_dbl = 200 if vulnerable else 100
    multiplier = 2 if contract.doubled == 2 else 1
    return overtricks * per_trick_dbl * multiplier


def _undertrick_penalty(undertricks: int, doubled: int, vulnerable: bool) -> int:
    """回傳莊家方因宕墩而扣的負分（例如 -100）。"""
    if undertricks <= 0:
        return 0

    if doubled == 0:
        per_trick = 100 if vulnerable else 50
        return -(undertricks * per_trick)

    # 加倍宕墩標準階梯：
    # 非身價：第1墩 100，第2~3墩各 200，第4墩起各 300
    # 有身價：第1墩 200，第2~3墩各 300，第4墩起各 300
    penalty = 0
    for idx in range(1, undertricks + 1):
        if not vulnerable:
            if idx == 1:
                step_pts = 100
            elif idx in (2, 3):
                step_pts = 200
            else:
                step_pts = 300
        else:
            if idx == 1:
                step_pts = 200
            else:
                step_pts = 300
        penalty += step_pts

    if doubled == 2:
        penalty *= 2

    return -penalty


def score_contract(ctx: ScoringContext) -> ScoreResult:
    """計算單一完成定約的南北/東西得分。"""
    if not (0 <= ctx.declarer_tricks <= 13):
        raise ValueError(f"declarer_tricks must be in 0..13, got {ctx.declarer_tricks}")

    required = 6 + ctx.contract.level
    declarer_side = side_of(ctx.contract.declarer)
    defender_side = "EW" if declarer_side == "NS" else "NS"

    if ctx.declarer_tricks >= required:
        overtricks = ctx.declarer_tricks - required
        trick_pts = _contract_trick_points(ctx.contract)

        # 成局 / 部分定約獎分
        if trick_pts >= 100:
            partscore_or_game_bonus = 500 if ctx.vulnerable else 300
        else:
            partscore_or_game_bonus = 50

        # 滿貫獎分（6階小滿貫、7階大滿貫）
        slam_bonus = 0
        if ctx.contract.level == 6:
            slam_bonus = 750 if ctx.vulnerable else 500
        elif ctx.contract.level == 7:
            slam_bonus = 1500 if ctx.vulnerable else 1000

        # 加倍/再加倍額外獎分
        insult_bonus = 0
        if ctx.contract.doubled == 1:
            insult_bonus = 50
        elif ctx.contract.doubled == 2:
            insult_bonus = 100

        over_pts = _overtrick_points(ctx.contract, overtricks, ctx.vulnerable)
        total_declarer_side = (
            trick_pts + partscore_or_game_bonus + slam_bonus + insult_bonus + over_pts
        )

        ns_score = total_declarer_side if declarer_side == "NS" else 0
        ew_score = total_declarer_side if declarer_side == "EW" else 0
        return ScoreResult(
            ns_score=ns_score,
            ew_score=ew_score,
            tricks_delta=overtricks,
            made=True,
        )

    # 宕墩情況
    undertricks = required - ctx.declarer_tricks
    penalty = _undertrick_penalty(
        undertricks=undertricks,
        doubled=ctx.contract.doubled,
        vulnerable=ctx.vulnerable,
    )
    defender_gain = abs(penalty)
    ns_score = defender_gain if defender_side == "NS" else 0
    ew_score = defender_gain if defender_side == "EW" else 0
    return ScoreResult(
        ns_score=ns_score,
        ew_score=ew_score,
        tricks_delta=-undertricks,
        made=False,
    )


def apply_round_score(state: GameState, vulnerable: bool = False) -> ScoreResult:
    """依目前 GameState 的定約與吃墩數計算並寫入 state.score。"""
    if state.contract is None:
        result = ScoreResult(ns_score=0, ew_score=0, tricks_delta=0, made=False)
        state.score = result
        return result

    declarer_side = side_of(state.contract.declarer)
    declarer_tricks = state.tricks_won.get(declarer_side, 0)
    result = score_contract(
        ScoringContext(
            contract=state.contract,
            declarer_tricks=declarer_tricks,
            vulnerable=vulnerable,
        )
    )
    state.score = result
    return result