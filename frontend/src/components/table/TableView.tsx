import type { Seat } from '../../types'
import { useGame } from '../../store/gameStore'
import { CardFace } from '../common/CardFace'
import { Hand } from '../hand/Hand'
import { BiddingBox } from '../bidding/BiddingBox'
import { BidTable } from '../bidding/BidTable'

const NEXT: Seat[] = ['N', 'E', 'S', 'W']
/** 以「我」為下方，換算四家在畫面上的位置 */
function position(me: Seat, s: Seat): 'bottom' | 'left' | 'top' | 'right' {
  const d = (NEXT.indexOf(s) - NEXT.indexOf(me) + 4) % 4
  return (['bottom', 'left', 'top', 'right'] as const)[d]
}

export function TableView() {
  const snap = useGame(s => s.snap)
  if (!snap) return <p className="wait">等待牌桌資料…</p>
  const me = snap.mySeat
  const myTurn = snap.turn === me
  const iAmDeclarer = snap.contract?.declarer === me
  const dummyTurn = !!snap.dummy && snap.turn === snap.dummy
  // 夢家輪到出牌時，由莊家代出
  const acting: Seat | null = myTurn && me !== snap.dummy ? me : iAmDeclarer && dummyTurn ? snap.dummy : null
  return (
    <div className="table">
      {NEXT.map(s => (
        <div key={s} className={`seat ${position(me, s)} ${snap.turn === s ? 'turn' : ''} ${snap.online[s] ? '' : 'off'}`}>
          {s}{s === snap.dummy ? '（夢家）' : ''}{snap.online[s] ? '' : ' 離線'}
        </div>
      ))}
      <div className="center">
        {snap.phase === 'bidding' && <BidTable />}
        {snap.phase === 'playing' && (
          <div className="trick">
            {snap.trick.map(p => <div key={p.seat} className={`t ${position(me, p.seat)}`}><CardFace card={p.card} small /></div>)}
          </div>
        )}
        {snap.phase === 'finished' && <p className="result">{snap.result ?? '本局結束'}</p>}
        {snap.phase === 'waiting' && <p>等待四位玩家入座…</p>}
      </div>
      {snap.dummyHand && snap.dummy && snap.dummy !== me && (
        <div className="dummy"><Hand seat={snap.dummy} cards={snap.dummyHand} canPlay={acting === snap.dummy} /></div>
      )}
      <div className="mine">
        {snap.phase === 'bidding' && <BiddingBox enabled={myTurn} />}
        <Hand seat={me} cards={snap.hand} canPlay={snap.phase === 'playing' && acting === me} />
      </div>
    </div>
  )
}
