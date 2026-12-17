"""두 판을 섞는다: python mix_sfx.py 주판 보조판 보조비율 출력폴더 (음 시작 시각이 같아 그대로 더한다)"""
import sys, wave
import numpy as np
SR = 24000
a, b, r, out = sys.argv[1], sys.argv[2], float(sys.argv[3]), sys.argv[4]
def rd(p):
    w = wave.open(p); return np.frombuffer(w.readframes(w.getnframes()), "<i2") / 32768
def wr(p, y):
    with wave.open(p, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes((np.clip(y, -1, 1) * 32767).astype("<i2").tobytes())
allp = []
for n in ["1-ready", "2-listen", "3-idle", "4-disconnect", "5-camera"]:
    x, y = rd(f"{a}/{n}.wav"), rd(f"{b}/{n}.wav")
    L = max(len(x), len(y)); x = np.pad(x, (0, L - len(x))); y = np.pad(y, (0, L - len(y)))
    m = (1 - r) * x + r * y
    m = m / np.max(np.abs(m)) * 10 ** (-6 / 20)
    wr(f"{out}/{n}.wav", m); allp += [m, np.zeros(SR)]
wr(f"{out}/0-all.wav", np.concatenate(allp))
print("ok", out)
