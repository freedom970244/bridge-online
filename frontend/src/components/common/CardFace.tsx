import type { Card, Suit } from '../../types'
export const SUIT_SYMBOL: Record<Suit, string> = { S: '♠', H: '♥', D: '♦', C: '♣' }
export const isRed = (s: Suit) => s === 'H' || s === 'D'

export function CardFace({ card, selected, disabled, small, onClick }:
  { card: Card; selected?: boolean; disabled?: boolean; small?: boolean; onClick?: () => void }) {
  return (
    <button type="button" className={`card ${isRed(card.suit) ? 'red' : ''} ${selected ? 'sel' : ''} ${small ? 'sm' : ''}`}
      disabled={disabled} onClick={onClick} aria-label={`${SUIT_SYMBOL[card.suit]}${card.rank}`}>
      <span className="r">{card.rank}</span><span className="s">{SUIT_SYMBOL[card.suit]}</span>
    </button>
  )
}
