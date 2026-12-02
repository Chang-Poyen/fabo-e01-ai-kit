#!/bin/bash
# 用 dania 音色合成一句
curl -s -m 120 -X POST http://127.0.0.1:9880/tts -H "Content-Type: application/json" -d '{
  "text": "你好，我是你的机器人助手，很高兴认识你。",
  "text_lang": "zh",
  "ref_audio_path": "/home/poyen/voice/models/dania/output.wav_0009342720_0009558400.wav",
  "prompt_text": "怎么啊？如果有你在也不放心，那就干脆给我也装个限制器或者炸弹喽。",
  "prompt_lang": "zh",
  "text_split_method": "cut5",
  "media_type": "wav"
}' -o /tmp/dania.wav
ls -l /tmp/dania.wav && head -c 4 /tmp/dania.wav; echo
