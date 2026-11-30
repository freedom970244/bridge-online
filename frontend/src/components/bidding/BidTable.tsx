import type { Bid, Seat } from '../../types'
import { useGame } from '../../store/gameStore'
const ORDER: Seat[] = ['W', 'N', 'E', 'S']
const SYM = { C: '♣', D: '♦', H: '♥', S: '♠', NT: 'NT' } as const
const txt = (b: Bid) => b.kind === 'bid' ? `${b.level}${SYM[b.strain]}` : b.kind === 'pass' ? '—' : b.kind === 'double' ? 'X' : 'XX'

export function BidTable() {
  const snap = useGame(s => s.snap)
  if (!snap) return null
  const pad = ORDER.indexOf(snap.dealer)
  const cells: (string | null)[] = [...Array(pad).fill(null), ...snap.bids.map(e => txt(e.bid))]
  return (
    <table className="bidtable">
      <thead><tr>{ORDER.map(s => <th key={s}>{s}</th>)}</tr></thead>
      <tbody>
        {Array.from({ length: Math.ceil(cells.length / 4) || 1 }, (_, r) => (
          <tr key={r}>{[0, 1, 2, 3].map(c => <td key={c} className={/[♥♦]/.test(cells[r * 4 + c] ?? '') ? 'red' : ''}>{cells[r * 4 + c] ?? ''}</td>)}</tr>
        ))}
      </tbody>
    </table>
  )
}
