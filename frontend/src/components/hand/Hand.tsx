import type { Card, Seat } from '../../types'
import { useGame } from '../../store/gameStore'
import { CardFace } from '../common/CardFace'

/** 手牌列：維持發牌順序；第一次點選＝選取，再點同一張或按「出牌」＝送出（防誤觸） */
export function Hand({ seat, cards, canPlay }: { seat: Seat; cards: Card[]; canPlay: boolean }) {
  const { selected, select, play, snap } = useGame()
  const lead = snap?.trick[0]?.card.suit
  const hasLead = lead ? cards.some(c => c.suit === lead) : false
  const legal = (c: Card) => !lead || !hasLead || c.suit === lead
  const same = (a: Card | null, b: Card) => !!a && a.suit === b.suit && a.rank === b.rank
  const submit = (c: Card) => { play(seat, c); select(null) }
  return (
    <div className="hand">
      <div className="cards">
        {cards.map(c => (
          <CardFace key={c.suit + c.rank} card={c} selected={same(selected, c)} disabled={!canPlay || !legal(c)}
            onClick={() => (same(selected, c) ? submit(c) : select(c))} />
        ))}
      </div>
      {canPlay && <button className="primary" disabled={!selected} onClick={() => selected && submit(selected)}>出牌</button>}
    </div>
  )
}
