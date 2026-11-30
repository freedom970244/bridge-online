from __future__ import annotations

from dataclasses import dataclass, field
from enum import IntEnum, StrEnum
from typing import Literal


class Suit(StrEnum):
    CLUBS = "C"
    DIAMONDS = "D"
    HEARTS = "H"
    SPADES = "S"


class Rank(IntEnum):
    """點數大小順序：2 到 10，接著 J, Q, K, A。"""

    R2 = 2
    R3 = 3
    R4 = 4
    R5 = 5
    R6 = 6
    R7 = 7
    R8 = 8
    R9 = 9
    R10 = 10
    J = 11
    Q = 12
    K = 13
    A = 14


class Seat(StrEnum):
    NORTH = "N"
    EAST = "E"
    SOUTH = "S"
    WEST = "W"


class Phase(StrEnum):
    WAITING = "WAITING"
    BIDDING = "BIDDING"
    PLAYING = "PLAYING"
    FINISHED = "FINISHED"


class CallType(StrEnum):
    PASS = "PASS"
    DOUBLE = "DBL"
    REDOUBLE = "RDBL"
    BID = "BID"


Strain = Suit | Literal["NT"]


@dataclass(frozen=True)
class Card:
    suit: Suit
    rank: Rank


@dataclass(frozen=True)
class BidCall:
    call_type: CallType
    level: int | None = None      # 1..7（僅 call_type == BID 時使用）
    strain: Strain | None = None  # C, D, H, S, NT（僅 call_type == BID 時使用）


@dataclass(frozen=True)
class BidRecord:
    seat: Seat
    call: BidCall


@dataclass(frozen=True)
class Contract:
    level: int
    strain: Strain
    doubled: int        # 0: 無加倍, 1: Double, 2: Redouble
    declarer: Seat
    dummy: Seat


@dataclass(frozen=True)
class PlayRecord:
    """Server 端長度 52 出牌陣列中的單筆出牌紀錄。"""

    step: int           # 0..51
    seat: Seat
    card: Card


@dataclass(frozen=True)
class TrickCard:
    seat: Seat
    card: Card


@dataclass(frozen=True)
class CompletedTrick:
    trick_no: int       # 1..13
    lead_seat: Seat
    cards: list[TrickCard]
    winner_seat: Seat


@dataclass(frozen=True)
class Vulnerability:
    ns: bool = False
    ew: bool = False


@dataclass(frozen=True)
class BoardScore:
    ns_score: int = 0
    ew_score: int = 0
    contract_made: bool | None = None
    tricks_diff: int = 0

@dataclass(frozen=True)
class ScoreResult:
    ns_score: int = 0
    ew_score: int = 0
    tricks_delta: int = 0
    made: bool = False
    
@dataclass
class GameState:
    """Server 端權威牌局狀態。"""

    room_id: str
    board_no: int = 1
    seq: int = 0
    phase: Phase = Phase.WAITING
    dealer: Seat = Seat.NORTH
    turn_seat: Seat = Seat.NORTH
    vulnerability: Vulnerability = field(default_factory=Vulnerability)

    # 各家手牌（依拿到順序排列，出牌直接移除、不另做排序）
    hands: dict[Seat, list[Card]] = field(default_factory=dict)

    # Server 端固定長度 52 的出牌陣列，記錄方位與實際出牌
    play_array: list[PlayRecord | None] = field(default_factory=lambda: [None] * 52)
    play_count: int = 0

    # 叫牌與定約
    auction: list[BidRecord] = field(default_factory=list)
    contract: Contract | None = None
    dummy_revealed: bool = False

    # 墩次與分數
    current_trick: list[TrickCard] = field(default_factory=list)
    completed_tricks: list[CompletedTrick] = field(default_factory=list)
    tricks_won: dict[Literal["NS", "EW"], int] = field(
        default_factory=lambda: {"NS": 0, "EW": 0}
    )
    score: BoardScore | None = None


# --- 領域指令（Domain Commands） ---


@dataclass(frozen=True)
class StartBoardCommand:
    room_id: str
    board_no: int
    dealer: Seat
    vulnerability: Vulnerability = field(default_factory=Vulnerability)
    hands: dict[Seat, list[Card]] = field(default_factory=dict)


@dataclass(frozen=True)
class MakeBidCommand:
    room_id: str
    actor_seat: Seat
    call: BidCall


@dataclass(frozen=True)
class PlayCardCommand:
    room_id: str
    actor_seat: Seat
    card: Card


DomainCommand = StartBoardCommand | MakeBidCommand | PlayCardCommand


# --- 領域事件（Domain Events） ---


@dataclass(frozen=True)
class BoardStartedEvent:
    room_id: str
    board_no: int
    seq: int
    dealer: Seat


@dataclass(frozen=True)
class BidMadeEvent:
    room_id: str
    board_no: int
    seq: int
    seat: Seat
    call: BidCall


@dataclass(frozen=True)
class BiddingFinishedEvent:
    room_id: str
    board_no: int
    seq: int
    contract: Contract | None  # None 表示四家皆 Pass 流局


@dataclass(frozen=True)
class CardPlayedEvent:
    room_id: str
    board_no: int
    seq: int
    step: int
    seat: Seat
    card: Card


@dataclass(frozen=True)
class DummyRevealedEvent:
    room_id: str
    board_no: int
    seq: int
    dummy_seat: Seat


@dataclass(frozen=True)
class TrickCompletedEvent:
    room_id: str
    board_no: int
    seq: int
    trick_no: int
    winner_seat: Seat


@dataclass(frozen=True)
class BoardFinishedEvent:
    room_id: str
    board_no: int
    seq: int
    score: BoardScore


DomainEvent = (
    BoardStartedEvent
    | BidMadeEvent
    | BiddingFinishedEvent
    | CardPlayedEvent
    | DummyRevealedEvent
    | TrickCompletedEvent
    | BoardFinishedEvent
)


@dataclass(frozen=True)
class StepResult:
    accepted: bool
    state: GameState
    events: list[DomainEvent] = field(default_factory=list)
    error_code: str | None = None
    error_message: str | None = None