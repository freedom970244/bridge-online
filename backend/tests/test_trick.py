from __future__ import annotations

import random

import pytest

from app.domain.deck import create_shuffled_deck, deal_hands
from app.domain.models import (
    Card,
    Contract,
    DummyRevealedEvent,
    GameState,
    Phase,
    PlayRecord,
    Rank,
    Seat,
    Suit,
    TrickCard,
    TrickCompletedEvent,
    CardPlayedEvent,
)
from app.domain.trick import (
    apply_card_play,
    determine_trick_winner,
    is_valid_play,
)


def _make_playing_state(
    hands: dict[Seat, list[Card]],
    contract: Contract,
    turn_seat: Seat,
) -> GameState:
    return GameState(
        room_id="room_test_01",
        board_no=1,
        seq=10,
        phase=Phase.PLAYING,
        dealer=Seat.NORTH,
        turn_seat=turn_seat,
        hands={seat: list(cards) for seat, cards in hands.items()},
        contract=contract,
    )


def test_lead_card_reveals_dummy_and_updates_52_array_and_hand_order() -> None:
    hands = {
        Seat.NORTH: [Card(Suit.SPADES, Rank.R2), Card(Suit.HEARTS, Rank.A)],
        Seat.EAST: [Card(Suit.SPADES, Rank.R3), Card(Suit.HEARTS, Rank.K)],
        Seat.SOUTH: [Card(Suit.SPADES, Rank.R4), Card(Suit.HEARTS, Rank.Q)],
        Seat.WEST: [
            Card(Suit.SPADES, Rank.R5),
            Card(Suit.CLUBS, Rank.R9),
            Card(Suit.HEARTS, Rank.J),
        ],
    }
    contract = Contract(
        level=3,
        strain="NT",
        doubled=0,
        declarer=Seat.SOUTH,
        dummy=Seat.NORTH,
    )
    # 莊家在南家，首攻通常由莊家左方西家（WEST）開始
    state = _make_playing_state(hands=hands, contract=contract, turn_seat=Seat.WEST)

    lead_card = Card(Suit.CLUBS, Rank.R9)
    expected_remaining_west = [Card(Suit.SPADES, Rank.R5), Card(Suit.HEARTS, Rank.J)]

    outcome = apply_card_play(state, actor_seat=Seat.WEST, card=lead_card)

    assert outcome.record == PlayRecord(step=0, seat=Seat.WEST, card=lead_card)
    assert outcome.dummy_revealed is True
    assert state.dummy_revealed is True
    assert state.play_count == 1
    assert state.play_array[0] == PlayRecord(step=0, seat=Seat.WEST, card=lead_card)
    assert state.play_array[1:] == [None] * 51
    assert state.hands[Seat.WEST] == expected_remaining_west
    assert state.turn_seat == Seat.NORTH

    event_types = [type(e) for e in outcome.events]
    assert CardPlayedEvent in event_types
    assert DummyRevealedEvent in event_types


def test_must_follow_suit_when_holding_lead_suit() -> None:
    hands = {
        Seat.NORTH: [],
        Seat.EAST: [Card(Suit.HEARTS, Rank.R7), Card(Suit.SPADES, Rank.A)],
        Seat.SOUTH: [],
        Seat.WEST: [Card(Suit.HEARTS, Rank.R2)],
    }
    contract = Contract(
        level=2,
        strain=Suit.SPADES,
        doubled=0,
        declarer=Seat.SOUTH,
        dummy=Seat.NORTH,
    )
    state = _make_playing_state(hands=hands, contract=contract, turn_seat=Seat.EAST)
    state.current_trick = [TrickCard(seat=Seat.WEST, card=Card(Suit.HEARTS, Rank.R2))]

    # 東家手上有紅心，卻想出黑桃，應該被擋下
    invalid_res = is_valid_play(state, actor_seat=Seat.EAST, card=Card(Suit.SPADES, Rank.A))
    assert invalid_res.valid is False
    assert invalid_res.error_code == "MUST_FOLLOW_SUIT"

    with pytest.raises(ValueError, match="MUST_FOLLOW_SUIT"):
        apply_card_play(state, actor_seat=Seat.EAST, card=Card(Suit.SPADES, Rank.A))

    # 改出紅心則合法
    valid_res = is_valid_play(state, actor_seat=Seat.EAST, card=Card(Suit.HEARTS, Rank.R7))
    assert valid_res.valid is True


def test_declarer_can_play_for_dummy_but_opponent_cannot() -> None:
    hands = {
        Seat.NORTH: [Card(Suit.DIAMONDS, Rank.K), Card(Suit.CLUBS, Rank.R4)],
        Seat.EAST: [Card(Suit.DIAMONDS, Rank.R2)],
        Seat.SOUTH: [Card(Suit.DIAMONDS, Rank.A)],
        Seat.WEST: [Card(Suit.DIAMONDS, Rank.R3)],
    }
    contract = Contract(
        level=1,
        strain="NT",
        doubled=0,
        declarer=Seat.SOUTH,
        dummy=Seat.NORTH,
    )
    state = _make_playing_state(hands=hands, contract=contract, turn_seat=Seat.NORTH)

    # 防守方東家不能替夢家北家出牌
    opp_res = is_valid_play(state, actor_seat=Seat.EAST, card=Card(Suit.DIAMONDS, Rank.K))
    assert opp_res.valid is False
    assert opp_res.error_code == "NOT_YOUR_TURN"

    # 莊家南家可以替夢家北家出牌，且北家剩餘手牌維持原有順序
    card_to_play = Card(Suit.DIAMONDS, Rank.K)
    outcome = apply_card_play(state, actor_seat=Seat.SOUTH, card=card_to_play)
    assert outcome.record.seat == Seat.NORTH
    assert outcome.record.card == card_to_play
    assert state.hands[Seat.NORTH] == [Card(Suit.CLUBS, Rank.R4)]
    assert state.turn_seat == Seat.EAST


def test_determine_trick_winner_trump_and_rank_order_2_to_a() -> None:
    # 王牌為紅心：東家出王牌 2♥ 也能贏過首攻黑桃 A♠
    trump_contract = Contract(
        level=4,
        strain=Suit.HEARTS,
        doubled=0,
        declarer=Seat.SOUTH,
        dummy=Seat.NORTH,
    )
    trick_with_trump = [
        TrickCard(seat=Seat.WEST, card=Card(Suit.SPADES, Rank.A)),
        TrickCard(seat=Seat.NORTH, card=Card(Suit.SPADES, Rank.K)),
        TrickCard(seat=Seat.EAST, card=Card(Suit.HEARTS, Rank.R2)),
        TrickCard(seat=Seat.SOUTH, card=Card(Suit.SPADES, Rank.Q)),
    ]
    assert determine_trick_winner(trick_with_trump, trump_contract) == Seat.EAST

    # 無王定約：依首攻花色比點數（2..10, J, Q, K, A），非首攻花色不吃墩
    nt_contract = Contract(
        level=3,
        strain="NT",
        doubled=0,
        declarer=Seat.SOUTH,
        dummy=Seat.NORTH,
    )
    trick_nt = [
        TrickCard(seat=Seat.WEST, card=Card(Suit.CLUBS, Rank.R10)),
        TrickCard(seat=Seat.NORTH, card=Card(Suit.CLUBS, Rank.J)),
        TrickCard(seat=Seat.EAST, card=Card(Suit.SPADES, Rank.A)),
        TrickCard(seat=Seat.SOUTH, card=Card(Suit.CLUBS, Rank.K)),
    ]
    assert determine_trick_winner(trick_nt, nt_contract) == Seat.SOUTH


def test_complete_trick_updates_tricks_won_and_next_leader() -> None:
    hands = {
        Seat.NORTH: [Card(Suit.DIAMONDS, Rank.Q)],
        Seat.EAST: [Card(Suit.DIAMONDS, Rank.J)],
        Seat.SOUTH: [Card(Suit.DIAMONDS, Rank.A)],
        Seat.WEST: [Card(Suit.DIAMONDS, Rank.R9)],
    }
    contract = Contract(
        level=1,
        strain="NT",
        doubled=0,
        declarer=Seat.SOUTH,
        dummy=Seat.NORTH,
    )
    state = _make_playing_state(hands=hands, contract=contract, turn_seat=Seat.WEST)
    state.dummy_revealed = True

    apply_card_play(state, Seat.WEST, Card(Suit.DIAMONDS, Rank.R9))
    apply_card_play(state, Seat.SOUTH, Card(Suit.DIAMONDS, Rank.Q))
    apply_card_play(state, Seat.EAST, Card(Suit.DIAMONDS, Rank.J))
    final_outcome = apply_card_play(state, Seat.SOUTH, Card(Suit.DIAMONDS, Rank.A))

    assert final_outcome.completed_trick is not None
    assert final_outcome.completed_trick.winner_seat == Seat.SOUTH
    assert state.tricks_won["NS"] == 1
    assert state.tricks_won["EW"] == 0
    assert state.current_trick == []
    assert state.turn_seat == Seat.SOUTH
    assert any(isinstance(e, TrickCompletedEvent) for e in final_outcome.events)


def test_full_52_cards_13_tricks_finishes_round() -> None:
    deck = create_shuffled_deck(rng=random.Random(20261130))
    hands = deal_hands(deck=deck, round_robin=False)
    contract = Contract(
        level=1,
        strain=Suit.CLUBS,
        doubled=0,
        declarer=Seat.SOUTH,
        dummy=Seat.NORTH,
    )
    state = _make_playing_state(hands=hands, contract=contract, turn_seat=Seat.WEST)

    last_outcome = None
    for _ in range(52):
        current_turn = state.turn_seat
        actor = contract.declarer if current_turn == contract.dummy else current_turn
        hand = state.hands[current_turn]

        # 優先挑符合首攻花色的牌出，若無則出第一張
        chosen_card = hand[0]
        if state.current_trick:
            lead_suit = state.current_trick[0].card.suit
            for c in hand:
                if c.suit == lead_suit:
                    chosen_card = c
                    break

        last_outcome = apply_card_play(state, actor_seat=actor, card=chosen_card)

    assert last_outcome is not None
    assert last_outcome.round_finished is True
    assert state.play_count == 52
    assert len(state.completed_tricks) == 13
    assert state.tricks_won["NS"] + state.tricks_won["EW"] == 13
    assert all(rec is not None for rec in state.play_array)
    assert all(len(h) == 0 for h in state.hands.values())