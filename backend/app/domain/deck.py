from __future__ import annotations

import random
import secrets

from app.domain.models import Card, Rank, Seat, Suit

SEAT_ORDER: tuple[Seat, Seat, Seat, Seat] = (
    Seat.NORTH,
    Seat.EAST,
    Seat.SOUTH,
    Seat.WEST,
)

CARDS_PER_HAND: int = 13
TOTAL_CARDS: int = 52


class DeckError(Exception):
    """牌組洗牌或發牌異常。"""


def build_standard_deck() -> list[Card]:
    """建立標準 52 張撲克牌清單（每種花色各 13 張，點數 2..10, J, Q, K, A）。"""
    return [Card(suit=suit, rank=rank) for suit in Suit for rank in Rank]


def create_shuffled_deck(rng: random.Random | None = None) -> list[Card]:
    """以不重複隨機洗牌產生 52 張牌；預設使用加密安全亂數來源。"""
    deck = build_standard_deck()
    generator = rng if rng is not None else secrets.SystemRandom()
    generator.shuffle(deck)
    return deck


def deal_hands(
    deck: list[Card],
    seats: tuple[Seat, Seat, Seat, Seat] = SEAT_ORDER,
    round_robin: bool = False,
) -> dict[Seat, list[Card]]:
    """將 52 張牌分配給四家各 13 張，拿到即為該陣列順序（不額外排序）。

    Args:
        deck: 已洗牌且長度為 52 的牌組。
        seats: 四家方位順序。
        round_robin: False 為依序切分（每家連續 13 張）；True 為輪流發牌（每輪各發 1 張）。
    """
    if len(deck) != TOTAL_CARDS:
        raise DeckError(f"Expected {TOTAL_CARDS} cards in deck, got {len(deck)}.")
    if len(set(deck)) != TOTAL_CARDS:
        raise DeckError("Duplicate or missing cards detected in deck.")
    if len(set(seats)) != len(SEAT_ORDER):
        raise DeckError("Seats must contain 4 distinct directions.")

    hands: dict[Seat, list[Card]] = {}
    for idx, seat in enumerate(seats):
        if round_robin:
            # 輪流發牌：第 idx、idx+4、idx+8... 張，維持抽取先後順序
            hand = list(deck[idx::4])
        else:
            # 連續切分：每家各拿 13 張，維持洗牌後該區段的順序
            start = idx * CARDS_PER_HAND
            end = start + CARDS_PER_HAND
            hand = list(deck[start:end])
        hands[seat] = hand

    return hands

def validate_deck_integrity(hands: dict[Seat, list[Card]]) -> bool:
    """驗證四家手牌是否恰好涵蓋不重複的 52 張牌。"""
    if set(hands.keys()) != set(SEAT_ORDER):
        return False

    all_cards: list[Card] = []
    for seat in SEAT_ORDER:
        hand = hands.get(seat, [])
        if len(hand) != CARDS_PER_HAND:
            return False
        all_cards.extend(hand)

    return len(all_cards) == TOTAL_CARDS and len(set(all_cards)) == TOTAL_CARDS