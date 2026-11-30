import type { ClientMsg, ServerMsg } from '../types'

export type ConnState = 'connecting' | 'open' | 'closed'
type Handlers = { onMsg: (m: ServerMsg) => void; onState: (s: ConnState) => void; onOpen: () => void }

/** WebSocket 客戶端：指數退避自動重連；重連成功後由 onOpen 重新 JOIN／SYNC */
export class WSClient {
  private ws?: WebSocket
  private retry = 0
  private stopped = false
  constructor(private url: string, private h: Handlers) {}

  connect() {
    this.stopped = false
    this.h.onState('connecting')
    const ws = (this.ws = new WebSocket(this.url))
    ws.onopen = () => { this.retry = 0; this.h.onState('open'); this.h.onOpen() }
    ws.onmessage = e => { try { this.h.onMsg(JSON.parse(e.data)) } catch { /* ignore */ } }
    ws.onclose = () => {
      this.h.onState('closed')
      if (this.stopped) return
      const delay = Math.min(1000 * 2 ** this.retry++, 10000)
      setTimeout(() => this.connect(), delay)
    }
  }
  send(m: ClientMsg) { if (this.ws?.readyState === WebSocket.OPEN) this.ws.send(JSON.stringify(m)) }
  close() { this.stopped = true; this.ws?.close() }
}

export const wsUrl = (room: string) =>
  `${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws/${encodeURIComponent(room)}`
