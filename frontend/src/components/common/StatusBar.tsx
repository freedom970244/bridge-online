import { useEffect, useState } from 'react'
import { useGame } from '../../store/gameStore'

export function StatusBar() {
  const { conn, error, snap } = useGame()
  const [dark, setDark] = useState(true)
  useEffect(() => { document.documentElement.dataset.theme = dark ? 'dark' : 'light' }, [dark])
  const c = snap?.contract
  return (
    <header className="status">
      <span className={`dot ${conn}`} />
      <span>{conn === 'open' ? '已連線' : conn === 'connecting' ? '連線中…' : '已斷線，自動重連中'}</span>
      {c && <span>定約 {c.level}{c.strain === 'NT' ? 'NT' : { S: '♠', H: '♥', D: '♦', C: '♣' }[c.strain]}{'X'.repeat(c.doubled)}，莊家 {c.declarer}</span>}
      {snap && <span>南北 {snap.tricksWon.NS}｜東西 {snap.tricksWon.EW}</span>}
      {error && <span className="err">{error}</span>}
      <button className="ghost" onClick={() => setDark(d => !d)}>{dark ? '淺色' : '深色'}</button>
    </header>
  )
}
