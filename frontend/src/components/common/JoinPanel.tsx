import { useState } from 'react'
import type { Seat } from '../../types'
import { useGame } from '../../store/gameStore'

const SEATS: [Seat, string][] = [['N', '北'], ['E', '東'], ['S', '南'], ['W', '西']]
export function JoinPanel() {
  const enter = useGame(s => s.enter)
  const [room, setRoom] = useState('table1')
  const [name, setName] = useState('')
  const [seat, setSeat] = useState<Seat>('S')
  return (
    <div className="join">
      <h1>橋牌</h1>
      <label>房間代碼<input value={room} onChange={e => setRoom(e.target.value)} /></label>
      <label>暱稱<input value={name} onChange={e => setName(e.target.value)} placeholder="你的名字" /></label>
      <div className="seats" role="radiogroup" aria-label="座位">
        {SEATS.map(([s, t]) => (
          <button key={s} className={seat === s ? 'on' : ''} onClick={() => setSeat(s)}>{t}</button>
        ))}
      </div>
      <button className="primary" disabled={!room || !name} onClick={() => enter({ room, seat, name })}>入座</button>
    </div>
  )
}
