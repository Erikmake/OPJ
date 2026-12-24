"""Genera un audio con Qwen3-TTS. Lo llama `app.services.voice_clone` con el Python de models/voz-env.

Recibe un JSON por la entrada estándar: {model, ref_audio, ref_text, text, seed, out}.
"""
import json
import sys

import soundfile as sf
import torch
from qwen_tts import Qwen3TTSModel

job = json.load(sys.stdin)
gpu = torch.cuda.is_available()
model = Qwen3TTSModel.from_pretrained(job["model"], device_map="cuda:0" if gpu else "cpu",
                                      dtype=torch.bfloat16 if gpu else torch.float32)
torch.manual_seed(job["seed"])
# 12,5 bloques por segundo de audio: el tope evita que un error lo deje hablando sin parar
wavs, rate = model.generate_voice_clone(text=job["text"], language="Spanish", ref_audio=job["ref_audio"],
                                        ref_text=job["ref_text"], max_new_tokens=60 + int(len(job["text"]) * 1.6))
sf.write(job["out"], wavs[0], rate)
