import type { Bid, BidEntry, Strain } from '../../types'
import { useGame } from '../../store/gameStore'

const STRAINS: Strain[] = ['C', 'D', 'H', 'S', 'NT']
const SYM: Record<Strain, string> = { C: '♣', D: '♦', H: '♥', S: '♠', NT: 'NT' }
const rank = (l: number, s: Strain) => l * 5 + STRAINS.indexOf(s)
const ns = (s: string) => s === 'N' || s === 'S'

/** 前端只做 UI 層的按鈕啟用判斷，合法性以 Server 為準 */
export function BiddingBox({ enabled }: { enabled: boolean }) {
  const { snap, bid } = useGame()
  if (!snap) return null
  const bids: BidEntry[] = snap.bids
  let li = -1
  bids.forEach((e, i) => { if (e.bid.kind === 'bid') li = i })
  const last = li >= 0 ? bids[li] : null
  const lastBid = last?.bid.kind === 'bid' ? last.bid : null
  const after = bids.slice(li + 1).map(e => e.bid.kind)
  const opp = !!last && ns(last.seat) !== ns(snap.mySeat)
  const canX = enabled && opp && after.length > 0 ? after.every(k => k === 'pass') : enabled && opp
  const canXX = enabled && !!last && !opp && after.includes('double') && !after.includes('redouble')
  return (
    <div className="bidbox">
      <div className="grid">
        {[1, 2, 3, 4, 5, 6, 7].map(l => STRAINS.map(s => (
          <button key={l + s} className={s === 'H' || s === 'D' ? 'red' : ''}
            disabled={!enabled || (!!lastBid && rank(l, s) <= rank(lastBid.level, lastBid.strain))}
            onClick={() => bid({ kind: 'bid', level: l, strain: s } as Bid)}>{l}{SYM[s]}</button>
        )))}
      </div>
      <div className="row">
        <button disabled={!enabled} onClick={() => bid({ kind: 'pass' })}>PASS</button>
        <button disabled={!canX || after.includes('double')} onClick={() => bid({ kind: 'double' })}>X</button>
        <button disabled={!canXX} onClick={() => bid({ kind: 'redouble' })}>XX</button>
      </div>
    </div>
  )
}
