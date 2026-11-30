#環境設定
$env:PYTHONPATH="."

#測試用指令
e:\anaconda3\envs\tf_gpu_312\python.exe -m pytest tests/test_deck_and_play.py -v
e:\anaconda3\envs\tf_gpu_312\python.exe -m pytest tests/test_trick.py -v
e:\anaconda3\envs\tf_gpu_312\python.exe -m pytest tests/test_bidding.py -v