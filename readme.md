運行server端測試指令
e:\anaconda3\envs\tf_gpu_312\python.exe -m uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

用瀏覽器開 http://localhost:5173/。
輸入暱稱，座位選「南」，按「入座」。
看右上狀態列：綠點「已連線」就表示前後端接通了，接著會出現你的 13 張牌和叫牌盒。

兩個終端機都要保持開著

一個跑 uvicorn（Server，8000 埠）
一個跑 npm run dev（前端，5173 埠）

測試時可以試試

叫牌：按「PASS」或點一個叫品，Bot 會自動跟著叫。
打牌：叫牌結束後，輪到你時點一張牌選取，再點一次或按「出牌」送出。
斷線重連：重新整理頁面，再用同樣的房間與座位入座，應該會接回原本的牌局。