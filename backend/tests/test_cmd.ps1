#環境設定
$env:PYTHONPATH="."
cd bridge-online/backend

#測試用指令
e:\anaconda3\envs\tf_gpu_312\python.exe -m pytest tests/test_deck_and_play.py -v
e:\anaconda3\envs\tf_gpu_312\python.exe -m pytest tests/test_trick.py -v
e:\anaconda3\envs\tf_gpu_312\python.exe -m pytest tests/test_bidding.py -v
e:\anaconda3\envs\tf_gpu_312\python.exe -m pytest tests/test_scoring.py -v
e:\anaconda3\envs\tf_gpu_312\python.exe -m pytest tests/test_projection.py -v
e:\anaconda3\envs\tf_gpu_312\python.exe -m pytest tests/test_engine.py -v
e:\anaconda3\envs\tf_gpu_312\python.exe -m pytest tests/test_room_service.py -v