# 並未連接後端
# 測試用Server 啟動, 前端 npm run dev 會自動代理 /ws/*
e:\anaconda3\envs\tf_gpu_312\python.exe -m uvicorn mock_server:app --port 8000 --app-dir frontend\tests

# 啟用 fnm 暫時需要在Anaconda Prompt環境使用
FOR /f "tokens=*" %i IN ('fnm env --use-on-cd --shell cmd') DO CALL %i
fnm use 26

#運行前端 暫時需要在Anaconda Prompt環境使用
cd E:\code\bridge-online\frontend
npm run dev
#運行前端 可以區域網路連線
npm run dev -- --host