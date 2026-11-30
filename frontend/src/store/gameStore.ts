import { create } from 'zustand'
import type { Bid, Card, Seat, ServerMsg, Snapshot } from '../types'
import { WSClient, wsUrl, type ConnState } from '../ws/client'

interface JoinInfo { room: string; seat: Seat; name: string }
interface S {
  conn: ConnState
  join: JoinInfo | null
  snap: Snapshot | null
  selected: Card | null
  error: string | null
  enter: (j: JoinInfo) => void
  select: (c: Card | null) => void
  bid: (b: Bid) => void
  play: (seat: Seat, c: Card) => void
}

let client: WSClient | null = null
const sessionKey = ({ room, seat }: JoinInfo) =>
  `bridge.session:${encodeURIComponent(room)}:${seat}`

export const useGame = create<S>((set, get) => ({
  conn: 'closed', join: null, snap: null, selected: null, error: null,

  enter(join) {
    client?.close()
    set({ join, snap: null, error: null })
    const sk = sessionKey(join)
    client = new WSClient(wsUrl(), {
      onState: conn => set({ conn }),
      // 每次（重）連線：憑 session 重新認領座位，Server 會回最新快照
      onOpen: () => client?.send({ type: 'JOIN_ROOM', ...join, session: localStorage.getItem(sk) ?? undefined }),
      onMsg: (m: ServerMsg) => {
        if (m.type === 'JOINED') localStorage.setItem(sk, m.session)
        else if (m.type === 'ERROR') set({ error: m.message })
        else if (m.type === 'SNAPSHOT') {
          const cur = get().snap
          // seq 對齊：舊包丟棄；跳號代表漏包，直接以完整快照覆蓋
          if (cur && m.snapshot.seq < cur.seq) return
          set({ snap: m.snapshot, selected: null, error: null })
        }
      },
    })
    client.connect()
  },
  select: c => set({ selected: c }),
  bid: b => { const s = get().snap; if (s) client?.send({ type: 'MAKE_BID', seq: s.seq, bid: b }) },
  play: (seat, card) => { const s = get().snap; if (s) client?.send({ type: 'PLAY_CARD', seq: s.seq, seat, card }) },
}))
