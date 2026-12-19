"""So ASR voi nhan that: tests/asr_wavs/labels.tsv (+ cac WAV them tay neu co).

    .venv313\\Scripts\\python.exe tests\\eval_asr.py [cpu|cuda]
In ra tung cau, ti le loi tu (WER) va thoi gian moi cau.
"""
import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from asr import Asr  # noqa: E402


def wer(ref: str, hyp: str) -> tuple[int, int]:
    r, h = ref.split(), hyp.split()
    d = list(range(len(h) + 1))
    for i in range(1, len(r) + 1):
        prev, d[0] = d[0], i
        for j in range(1, len(h) + 1):
            cur = min(d[j] + 1, d[j - 1] + 1, prev + (r[i - 1] != h[j - 1]))
            prev, d[j] = d[j], cur
    return d[len(h)], len(r)


def main():
    cfg = json.loads((HERE.parent / "config.json").read_text(encoding="utf-8"))
    device = sys.argv[1] if len(sys.argv) > 1 else cfg.get("asr_device", "cuda")
    t = time.perf_counter()
    asr = Asr(str(HERE.parent / cfg["asr_dir"]), cfg.get("asr_threads", 4), device)
    print(f"nap model: {time.perf_counter() - t:.1f} s ({device})")
    errs = words = 0
    times = []
    for line in (HERE / "asr_wavs" / "labels.tsv").read_text(encoding="utf-8").splitlines():
        name, ref = line.split("\t")
        data = (HERE / "asr_wavs" / name).read_bytes()
        t = time.perf_counter()
        hyp = asr.transcribe_wav(data)
        ms = (time.perf_counter() - t) * 1000
        times.append(ms)
        e, n = wer(ref, hyp)
        errs, words = errs + e, words + n
        print(f"{'OK ' if e == 0 else 'SAI'} {ms:5.0f} ms | {ref:32} | {hyp}")
    times.sort()
    print(f"WER {100 * errs / words:.1f}% ({errs}/{words} tu), thoi gian TB {sum(times) / len(times):.0f} ms, "
          f"trung vi {times[len(times) // 2]:.0f} ms, cham nhat {times[-1]:.0f} ms")


if __name__ == "__main__":
    main()
