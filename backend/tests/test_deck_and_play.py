from __future__ import annotations

import random

import pytest

from app.domain.deck import (
    CARDS_PER_HAND,
    SEAT_ORDER,
    TOTAL_CARDS,
    build_standard_deck,
    create_shuffled_deck,
    deal_hands,
    validate_deck_integrity,
)
from app.domain.models import Card, PlayRecord, Rank, Seat, Suit


def test_standard_deck_has_52_unique_cards_and_rank_order() -> None:
    deck = build_standard_deck()
    assert len(deck) == TOTAL_CARDS
    assert len(set(deck)) == TOTAL_CARDS
    # 點數大小順序：2..10, J, Q, K, A
    assert Rank.R2 < Rank.R10 < Rank.J < Rank.Q < Rank.K < Rank.A


def test_shuffled_deck_no_duplicates_and_deterministic_with_rng() -> None:
    deck_a = create_shuffled_deck(rng=random.Random(20261130))
    deck_b = create_shuffled_deck(rng=random.Random(20261130))
    deck_c = create_shuffled_deck(rng=random.Random(999999))

    assert len(deck_a) == TOTAL_CARDS
    assert len(set(deck_a)) == TOTAL_CARDS
    assert deck_a == deck_b
    assert deck_a != deck_c


def test_deal_hands_preserves_order_and_integrity() -> None:
    deck = create_shuffled_deck(rng=random.Random(12345))
    hands = deal_hands(deck=deck, round_robin=False)

    assert validate_deck_integrity(hands) is True
    for idx, seat in enumerate(SEAT_ORDER):
        expected = deck[idx * CARDS_PER_HAND : (idx + 1) * CARDS_PER_HAND]
        assert hands[seat] == expected
        assert len(hands[seat]) == CARDS_PER_HAND


def test_deal_round_robin_preserves_order() -> None:
    deck = create_shuffled_deck(rng=random.Random(54321))
    hands = deal_hands(deck=deck, round_robin=True)

    assert validate_deck_integrity(hands) is True
    for idx, seat in enumerate(SEAT_ORDER):
        assert hands[seat] == deck[idx::4]


def test_play_updates_52_array_and_removes_from_13_hand_without_sorting() -> None:
    deck = create_shuffled_deck(rng=random.Random(777))
    hands = deal_hands(deck=deck, round_robin=False)
    play_array: list[PlayRecord | None] = [None] * TOTAL_CARDS

    north_hand = hands[Seat.NORTH]
    # 故意挑中間一張牌打出，驗證其餘手牌順序不被重新排序
    target_card = north_hand[5]
    expected_remaining = [c for idx, c in enumerate(north_hand) if idx != 5]

    north_hand.remove(target_card)
    record = PlayRecord(step=0, seat=Seat.NORTH, card=target_card)
    play_array[0] = record

    assert north_hand == expected_remaining
    assert len(north_hand) == 12
    assert play_array[0] == PlayRecord(step=0, seat=Seat.NORTH, card=target_card)
    assert sum(1 for item in play_array if item is not None) == 1
    assert play_array[1:] == [None] * (TOTAL_CARDS - 1)


def test_removing_card_not_in_hand_raises_value_error() -> None:
    deck = create_shuffled_deck(rng=random.Random(888))
    hands = deal_hands(deck=deck)
    north_hand = hands[Seat.NORTH]
    east_card = hands[Seat.EAST][0]
    assert east_card not in north_hand

    with pytest.raises(ValueError):
        north_hand.remove(east_card)