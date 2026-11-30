"""橋牌模擬 Server（僅供前端單獨測試）
啟動：pip install fastapi "uvicorn[standard]" && uvicorn mock_server:app --port 8000
- 未入座的方位由 Bot 代打（叫牌偶爾叫、出牌隨機合法牌），一個人即可完整測試
- 支援：叫牌驗證、跟花驗證、夢家攤牌與莊家代出、收墩判定、seq、session 斷線重連、自動換下一副
- 環境變數：BOT_DELAY（預設 0.7 秒）、TRICK_DELAY（1.2）、DEAL_DELAY（6）
"""
import asyncio, json, os, random, uuid
from fastapi import FastAPI, WebSocket, WebSocketDisconnect

SEATS, SUITS = "NESW", "SHDC"
RANKS = ["2","3","4","5","6","7","8","9","10","J","Q","K","A"]
STRAINS = ["C", "D", "H", "S", "NT"]
BOT_DELAY, TRICK_DELAY, DEAL_DELAY = (float(os.getenv(k, d)) for k, d in
    [("BOT_DELAY", .7), ("TRICK_DELAY", 1.2), ("DEAL_DELAY", 6)])

side = lambda s: "NS" if s in "NS" else "EW"
nxt = lambda s: SEATS[(SEATS.index(s) + 1) % 4]
brank = lambda b: b["level"] * 5 + STRAINS.index(b["strain"])


class Room:
    def __init__(self):
        self.humans: dict[str, dict] = {}   # seat -> {session, ws, name}
        self.dealer, self.seq, self.driving = "W", 0, False
        self.new_deal()

    # ---------- 牌局狀態 ----------
    def new_deal(self):
        deck = [{"suit": s, "rank": r} for s in SUITS for r in RANKS]
        random.shuffle(deck)
        key = lambda c: (SUITS.index(c["suit"]), -RANKS.index(c["rank"]))
        self.hands = {s: sorted(deck[i * 13:(i + 1) * 13], key=key) for i, s in enumerate(SEATS)}
        self.dealer = nxt(self.dealer)
        self.phase, self.turn = "bidding", self.dealer
        self.bids, self.contract, self.dummy, self.trump = [], None, None, None
        self.trick, self.won, self.revealed, self.result = [], {"NS": 0, "EW": 0}, False, None
        self.seq += 1

    def check_bid(self, seat, b):
        if self.phase != "bidding" or self.turn != seat: return "還沒輪到你叫牌"
        k, li = b.get("kind"), -1
        for i, e in enumerate(self.bids):
            if e["bid"]["kind"] == "bid": li = i
        last = self.bids[li] if li >= 0 else None
        after = [e["bid"]["kind"] for e in self.bids[li + 1:]]
        if k == "pass": return None
        if k == "bid":
            if not (isinstance(b.get("level"), int) and 1 <= b["level"] <= 7 and b.get("strain") in STRAINS):
                return "叫品格式錯誤"
            return "叫品必須高於前一個叫品" if last and brank(b) <= brank(last["bid"]) else None
        if not last: return "目前沒有叫品"
        opp = side(last["seat"]) != side(seat)
        if k == "double": return None if opp and "double" not in after else "現在不能 X"
        if k == "redouble": return None if (not opp and "double" in after and "redouble" not in after) else "現在不能 XX"
        return "未知叫品"

    def apply_bid(self, seat, b):
        self.bids.append({"seat": seat, "bid": b}); self.seq += 1
        kinds = [e["bid"]["kind"] for e in self.bids]
        has_bid = "bid" in kinds
        if len(kinds) >= 4 and not has_bid:
            self.phase, self.turn, self.result = "finished", None, "四家皆 PASS，流局"
        elif has_bid and kinds[-3:] == ["pass"] * 3:
            li = max(i for i, k in enumerate(kinds) if k == "bid")
            fb = self.bids[li]["bid"]; fs = side(self.bids[li]["seat"])
            decl = next(e["seat"] for e in self.bids if e["bid"]["kind"] == "bid"
                        and e["bid"]["strain"] == fb["strain"] and side(e["seat"]) == fs)
            dbl = 2 if "redouble" in kinds[li:] else 1 if "double" in kinds[li:] else 0
            self.contract = {"level": fb["level"], "strain": fb["strain"], "doubled": dbl, "declarer": decl}
            self.trump = None if fb["strain"] == "NT" else fb["strain"]
            self.dummy = SEATS[(SEATS.index(decl) + 2) % 4]
            self.phase, self.turn = "playing", nxt(decl)
        else:
            self.turn = nxt(seat)

    def check_play(self, actor, seat, card):
        if self.phase != "playing" or self.turn != seat: return "還沒輪到這一家"
        if seat == self.dummy:
            if actor != self.contract["declarer"]: return "夢家由莊家代出"
        elif actor != seat: return "不能代出別人的牌"
        hand = self.hands[seat]
        if card not in hand: return "你沒有這張牌"
        if self.trick:
            lead = self.trick[0]["card"]["suit"]
            if card["suit"] != lead and any(c["suit"] == lead for c in hand): return "必須跟出 %s 花色" % lead
        return None

    def apply_play(self, seat, card):
        self.hands[seat].remove(card)
        self.trick.append({"seat": seat, "card": card}); self.revealed = True; self.seq += 1
        self.turn = nxt(seat) if len(self.trick) < 4 else None

    def resolve_trick(self):
        lead = self.trick[0]["card"]["suit"]
        score = lambda p: (2 if p["card"]["suit"] == self.trump else 1 if p["card"]["suit"] == lead else 0,
                           RANKS.index(p["card"]["rank"]))
        w = max(self.trick, key=score)["seat"]
        self.won[side(w)] += 1; self.trick = []; self.turn = w; self.seq += 1
        if not any(self.hands.values()):
            c = self.contract; made = self.won[side(c["declarer"])]; need = c["level"] + 6
            self.phase, self.turn = "finished", None
            self.result = (f"莊家 {c['declarer']} 成局，贏 {made} 墩（超 {made - need} 墩）" if made >= need
                           else f"莊家 {c['declarer']} 宕 {need - made} 墩（贏 {made} 墩）")

    # ---------- 視角快照 ----------
    def snapshot(self, me):
        show_dummy = self.phase == "playing" and self.revealed and self.dummy and me != self.dummy
        return {
            "seq": self.seq, "phase": self.phase, "mySeat": me, "turn": self.turn, "dealer": self.dealer,
            "hand": self.hands[me], "dummy": self.dummy,
            "dummyHand": self.hands[self.dummy] if show_dummy else None,
            "bids": self.bids, "contract": self.contract, "trick": self.trick, "tricksWon": self.won,
            "online": {s: s not in self.humans or self.humans[s]["ws"] is not None for s in SEATS},
            "result": self.result,
        }

    async def send(self, seat):
        h = self.humans.get(seat)
        if h and h["ws"]:
            try: await h["ws"].send_text(json.dumps({"type": "SNAPSHOT", "snapshot": self.snapshot(seat)}))
            except Exception: pass

    async def broadcast(self):
        await asyncio.gather(*(self.send(s) for s in list(self.humans)))

    # ---------- Bot 與驅動迴圈 ----------
    def bot_turn(self):
        if not self.turn: return False
        actor = self.contract["declarer"] if (self.phase == "playing" and self.turn == self.dummy) else self.turn
        return actor not in self.humans

    def bot_move(self):
        seat = self.turn
        if self.phase == "bidding":
            opts = [{"kind": "bid", "level": l, "strain": s} for l in range(1, 8) for s in STRAINS]
            opts = [b for b in opts if not self.check_bid(seat, b)][:3]
            self.apply_bid(seat, random.choice(opts) if opts and random.random() < .2 else {"kind": "pass"})
        else:
            actor = self.contract["declarer"] if seat == self.dummy else seat
            legal = [c for c in self.hands[seat] if not self.check_play(actor, seat, c)]
            self.apply_play(seat, random.choice(legal))

    async def drive(self):
        if self.driving: return
        self.driving = True
        try:
            while True:
                await self.broadcast()
                if self.phase == "playing" and len(self.trick) == 4:
                    await asyncio.sleep(TRICK_DELAY); self.resolve_trick()
                elif self.phase == "finished":
                    await asyncio.sleep(DEAL_DELAY); self.new_deal()
                elif self.humans and self.bot_turn():
                    await asyncio.sleep(BOT_DELAY); self.bot_move()
                else:
                    break
        finally:
            self.driving = False

    # ---------- 連線管理 ----------
    async def join(self, ws, m):
        seat, sess = m.get("seat"), m.get("session")
        if seat not in SEATS: await ws.send_text(json.dumps({"type": "ERROR", "message": "座位錯誤"})); return None
        old = self.humans.get(seat)
        if old and old["ws"] and old["session"] != sess:
            await ws.send_text(json.dumps({"type": "ERROR", "message": f"{seat} 座位已有人"})); return None
        token = old["session"] if old and old["session"] == sess else uuid.uuid4().hex
        self.humans[seat] = {"session": token, "ws": ws, "name": m.get("name", "")}
        await ws.send_text(json.dumps({"type": "JOINED", "session": token}))
        return seat

    def handle(self, seat, m):
        if m.get("seq") != self.seq: return "畫面已過期，已同步最新狀態"
        if m["type"] == "MAKE_BID":
            err = self.check_bid(seat, m["bid"])
            if not err: self.apply_bid(seat, m["bid"])
        else:
            c = m["card"]; card = {"suit": c.get("suit"), "rank": c.get("rank")}
            err = self.check_play(seat, m.get("seat"), card)
            if not err: self.apply_play(m["seat"], card)
        return err


app = FastAPI()
rooms: dict[str, Room] = {}


@app.websocket("/ws/room")
async def ws_endpoint(ws: WebSocket):
    await ws.accept()
    room, me = None, None
    try:
        while True:
            m = json.loads(await ws.receive_text()); t = m.get("type")
            if t == "JOIN_ROOM":
                room_id = str(m.get("room", ""))
                if not room_id:
                    await ws.send_text(json.dumps({"type": "ERROR", "message": "房間代碼錯誤"}))
                    continue
                room = rooms.setdefault(room_id, Room())
                me = await room.join(ws, m) or me
                if me: asyncio.create_task(room.drive())
            elif not me or room is None:
                await ws.send_text(json.dumps({"type": "ERROR", "message": "請先 JOIN_ROOM"}))
            elif t == "SYNC_STATE":
                await room.send(me)
            elif t in ("MAKE_BID", "PLAY_CARD"):
                err = room.handle(me, m)
                if err:
                    await ws.send_text(json.dumps({"type": "ERROR", "message": err})); await room.send(me)
                else:
                    asyncio.create_task(room.drive())
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        h = room.humans.get(me) if room and me else None
        if h and h["ws"] is ws:
            h["ws"] = None; await room.broadcast()