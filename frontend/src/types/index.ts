export type Suit = 'C' | 'D' | 'H' | 'S'
export type Rank = '2'|'3'|'4'|'5'|'6'|'7'|'8'|'9'|'10'|'J'|'Q'|'K'|'A'
export type Seat = 'N' | 'E' | 'S' | 'W'
export type Strain = 'C' | 'D' | 'H' | 'S' | 'NT'
export interface Card { suit: Suit; rank: Rank }
export type Bid =
  | { kind: 'bid'; level: number; strain: Strain }
  | { kind: 'pass' } | { kind: 'double' } | { kind: 'redouble' }
export interface BidEntry { seat: Seat; bid: Bid }
export interface Contract { level: number; strain: Strain; doubled: 0 | 1 | 2; declarer: Seat }
export interface TrickPlay { seat: Seat; card: Card }
export type Phase = 'waiting' | 'bidding' | 'playing' | 'finished'

/** Server 依視角過濾後的牌桌快照（只含該玩家可見的牌） */
export interface Snapshot {
  seq: number
  phase: Phase
  mySeat: Seat
  turn: Seat | null
  dealer: Seat
  hand: Card[]                 // 自己的牌（維持發牌順序）
  dummy: Seat | null
  dummyHand: Card[] | null     // 首攻後才有
  bids: BidEntry[]
  contract: Contract | null
  trick: TrickPlay[]           // 目前墩
  tricksWon: { NS: number; EW: number }
  online: Record<Seat, boolean>
  result?: string
}

export type ClientMsg =
  | { type: 'JOIN_ROOM'; room: string; seat: Seat; name: string; session?: string }
  | { type: 'MAKE_BID'; seq: number; bid: Bid }
  | { type: 'PLAY_CARD'; seq: number; seat: Seat; card: Card }   // 夢家由莊家代出：seat = 夢家
  | { type: 'SYNC_STATE'; seq: number }
export type ServerMsg =
  | { type: 'JOINED'; session: string }
  | { type: 'SNAPSHOT'; snapshot: Snapshot }
  | { type: 'ERROR'; message: string }
