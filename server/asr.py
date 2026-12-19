"""Nhan dang giong noi tieng Viet: khanhld/chunkformer-rnnt-large-vie (113M, PyTorch, CC BY 4.0).

Model nhan WAV 16 kHz, tinh fbank 80 kenh (thang int16 nhu Kaldi), encoder ChunkFormer + RNN-T greedy.
"""
import io
import os
import threading
import wave

os.environ.setdefault("TQDM_DISABLE", "1")          # endless_decode in thanh tien do cho moi cau
os.environ.setdefault("HF_HUB_OFFLINE", "1")        # model da tai ve models/asr-chunkformer

import copy
import types

import numpy as np
import torch
import torchaudio.compliance.kaldi as kaldi
import chunkformer.chunkformer_model as cfm
from chunkformer import ChunkFormerModel
from chunkformer.transducer.search.greedy_search import optimized_search as _rnnt_search

cfm.tqdm = lambda it, *a, **k: it                    # bo thanh tien do moi cau

SR = 16000


def read_wav(data: bytes) -> tuple[np.ndarray, int]:
    """WAV PCM 16-bit -> (float32 mono [-1, 1], sample_rate)."""
    with wave.open(io.BytesIO(data), "rb") as w:
        if w.getsampwidth() != 2:
            raise ValueError("Chỉ nhận WAV PCM 16-bit")
        sr, ch = w.getframerate(), w.getnchannels()
        pcm = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2")
    if ch > 1:
        pcm = pcm.reshape(-1, ch).mean(axis=1)
    return (pcm.astype(np.float32) / 32768.0), sr


def resample(x: np.ndarray, sr: int) -> np.ndarray:
    if sr == SR:
        return x
    n = int(round(len(x) * SR / sr))
    return np.interp(np.linspace(0, len(x) - 1, n), np.arange(len(x)), x).astype(np.float32)


class Asr:
    def __init__(self, model_dir: str, threads: int = 4, device: str = "cuda"):
        if device.startswith("cuda") and not torch.cuda.is_available():
            device = "cpu"                                   # khong co GPU/CUDA: van chay duoc, cham hon
        self.device = torch.device(device)
        torch.set_num_threads(threads)   # do: 8 luong 67 ms/cau, 1 luong 102 ms/cau (GPU + tim chu tren CPU)
        self.model = ChunkFormerModel.from_pretrained(model_dir).to(self.device).eval()
        fb = getattr(self.model.config, "fbank_conf", {}) or {}
        self.fbank = dict(num_mel_bins=fb.get("num_mel_bins", 80), frame_length=fb.get("frame_length", 25),
                          frame_shift=fb.get("frame_shift", 10), dither=0.0, energy_floor=0.0,
                          sample_frequency=SR)
        # endless_decode chi nhan duong dan file: cho no nhan thang mang am thanh trong bo nho.
        self.model._load_audio_and_extract_features = self._features
        if self.device.type == "cuda":
            # Encoder chay GPU (~24 ms). Buoc tim chu RNN-T la vong lap Python tung buoc nho, moi buoc
            # dong bo GPU 1 lan (~52 ms) -> chay ban sao predictor/joint tren CPU thi nhanh hon nhieu.
            m = self.model.model
            dec = types.SimpleNamespace(predictor=copy.deepcopy(m.predictor).cpu().eval(),
                                        joint=copy.deepcopy(m.joint).cpu().eval(), blank=m.blank)
            cfm.optimized_search = lambda model, encoder_out, encoder_out_lens, **kw: _rnnt_search(
                dec, encoder_out.float().cpu(), encoder_out_lens.cpu(), **kw)
        self._lock = threading.Lock()
        self.transcribe(np.zeros(SR, dtype=np.float32), SR)   # lam nong (lan dau cham hon)

    def _features(self, samples: np.ndarray):
        wav = torch.from_numpy(samples * 32768.0).unsqueeze(0).to(self.device)   # thang int16 nhu Kaldi
        x = kaldi.fbank(wav, **self.fbank)
        return x, x.shape[0]

    def transcribe(self, samples: np.ndarray, sample_rate: int) -> str:
        samples = resample(samples.astype(np.float32), sample_rate)
        # Them 0,3 s im lang o cuoi de chu cuoi khong bi cat.
        samples = np.concatenate([samples, np.zeros(int(0.3 * SR), dtype=np.float32)])
        with self._lock, torch.inference_mode():
            text = self.model.endless_decode(samples, chunk_size=64, left_context_size=128,
                                             right_context_size=128, total_batch_duration=1800,
                                             return_timestamps=False)
        return " ".join(str(text).split()).lower()

    def transcribe_wav(self, data: bytes) -> str:
        samples, sr = read_wav(data)
        if len(samples) < sr * 0.2:
            return ""
        return self.transcribe(samples, sr)
