"""효과음 합성(24kHz 모노 wav + 전체 이어 듣기 0-all.wav). 녹음이나 남의 소리 자료 없이 사인파와
고정 시드 잡음만으로 만든다. 음 높이를 정확히 맞추려고 직접 합성한다.

쓰는 법: python3 make_sfx.py <출력폴더> <음색> [CUT_DB] [FADE_S] [ROOM_S] [ROOM_DECAY]   (numpy 필요)
  음색: tongue(나무 텅드럼) wood(나무 마림바, 채 '톡') kalimba warm1/warm2(둥근 마림바) round bell(유리벨)
  CUT_DB(-50): 이 크기 아래로 내려가면 자른다 / FADE_S(0.25): 자르기 전 코사인으로 줄이는 길이
  ROOM_S(0.35)·ROOM_DECAY(14): 방 울림 길이·사라지는 빠르기
펌웨어에 넣은 판: tongue·wood를 각각 '-40 0.3 0.25 20'으로 만들고 mix_sfx.py로 7:3 섞는다.
여운 규칙: 음마다 2초로 길게 만들어 스스로 사라지게 한 뒤 잘라야 한다(고정 0.35~0.5초에서 자르면 15% 크기에서 '뚝').
전체 길이는 방 울림이 아니라 음 자체 감쇠(약 5.5/초)가 정한다.
"""
import sys, wave
import numpy as np

SR = 24000
NOTE = {"D5": 587.33, "Eb5": 622.25, "E5": 659.26, "G5": 783.99, "A5": 880.00, "C6": 1046.50}


STYLE = sys.argv[2] if len(sys.argv) > 2 else "round"
CUT_DB = float(sys.argv[3]) if len(sys.argv) > 3 else -50.0   # 이 크기 아래로 내려가면 자른다
FADE_S = float(sys.argv[4]) if len(sys.argv) > 4 else 0.25   # 자르기 전 부드럽게 줄이는 길이
ROOM_S = float(sys.argv[5]) if len(sys.argv) > 5 else 0.35      # 방 울림 길이
ROOM_DECAY = float(sys.argv[6]) if len(sys.argv) > 6 else 14.0  # 방 울림이 사라지는 빠르기(클수록 짧다)


def marimba(f, dur=0.45, vel=1.0):
    t = np.arange(int(SR * dur)) / SR
    knock = None   # (가운데 Hz, 길이 s, 크기): 나무를 두드리는 짧은 '톡'
    if STYLE == "wood":       # 나무 마림바: A-1 + 펠트 채가 나무 막대에 닿는 소리, 나무 막대 특유의 4배 배음을 조금 살림
        parts = [(1.0, 1.0, 5.5), (1.003, 0.35, 6.0), (0.5, 0.10, 8.0), (3.93, 0.10, 34.0)]
        attack, click, knock = 0.004, 0.0, (1100, 0.018, 0.10)
    elif STYLE == "kalimba":  # 칼림바: 나무 상자 위 금속 건반을 튕김. 6배 근처 맑은 배음이 짧게, 상자 울림
        parts = [(1.0, 1.0, 5.5), (1.002, 0.25, 6.0), (5.9, 0.10, 40.0), (0.5, 0.08, 9.0)]
        attack, click, knock = 0.003, 0.0, (450, 0.025, 0.08)
    elif STYLE == "tongue":   # 나무 텅드럼(슬릿 드럼): 속 빈 나무 상자, 배음이 거의 없고 '통' 하는 몸통
        parts = [(1.0, 1.0, 5.5), (0.5, 0.22, 7.0), (2.0, 0.05, 20.0)]
        attack, click, knock = 0.008, 0.0, (300, 0.03, 0.12)
    elif STYLE in ("warm1", "warm2"):   # A를 더 둥글고 따뜻하게: 기본음을 키우고 아래 옥타브로 몸통을, 시작은 더 느리게
        w = 1 if STYLE == "warm1" else 2
        parts = [(1.0, 1.0, 6.0 - 0.5 * w), (1.003, 0.35, 6.0), (0.5, 0.10 * w, 8.0), (3.93, 0.06 / w, 30.0)]
        attack, click = 0.006 + 0.004 * w, 0.0
    elif STYLE == "round":      # A: 둥근 마림바 — 높은 배음을 거의 빼고, 채 소리 없이 부드럽게 시작
        parts, attack, click = [(1.0, 1.0, 7.0), (3.93, 0.06, 28.0)], 0.006, 0.0
    else:                     # B: 아이폰풍 유리벨 — 기본음+옥타브, 맑지만 둥근 사인 위주
        parts, attack, click = [(1.0, 1.0, 6.0), (2.0, 0.22, 14.0), (3.0, 0.04, 25.0)], 0.004, 0.0
    y = np.zeros_like(t)
    for ratio, amp, decay in parts:
        if f * ratio < SR / 2 - 500:
            y += amp * np.exp(-decay * t) * np.sin(2 * np.pi * f * ratio * t)
    if knock:
        fc, kl, ka = knock
        n = int(SR * kl)
        z = np.random.default_rng(int(f)).standard_normal(n)
        k = np.exp(-np.arange(n) / n * 5)
        tt = np.arange(n) / SR
        # 잡음을 가운데 주파수 근처로 모으기(짧은 공명기): 감쇠 사인에 잡음을 곱하고 고역을 깎음
        knk = z * np.sin(2 * np.pi * fc * tt) * k
        knk = np.convolve(knk, np.ones(8) / 8, mode="same") * ka
        y[:n] += knk
    a = int(SR * attack)
    y[:a] *= np.sin(np.linspace(0, np.pi / 2, a)) ** 2   # 부드러운 시작
    return y * vel


def room(y):
    """아주 짧고 약한 울림(작은 방) — 소리를 둥글게 감싼다."""
    n = int(SR * ROOM_S)
    ir = np.random.default_rng(7).standard_normal(n) * np.exp(-np.arange(n) / SR * ROOM_DECAY)
    ir = np.convolve(ir, np.ones(24) / 24, mode="same")   # 울림의 고역을 깎는다
    wet = np.convolve(y, ir)
    wet = np.pad(wet, (0, max(0, len(y) + n - len(wet))))[: len(y) + n]
    wet = wet / (np.max(np.abs(wet)) + 1e-9) * np.max(np.abs(y))
    out = np.concatenate([y, np.zeros(n)]) + 0.18 * wet
    return out


def seq(notes, gap, tail=None, vels=None):
    """음마다 끝까지 자연스럽게 사라지게 길게 만들고(2초), 울림을 붙인 뒤
    소리가 -50dB 아래로 내려가는 지점에서 자르고 마지막 0.25초를 부드러운 코사인으로 줄인다.
    (음마다 0.35~0.5초에서 자르면 아직 15% 크기일 때 잘려 여운이 뚝 끊긴다)"""
    L = 2.0
    out = np.zeros(int(SR * (gap * (len(notes) - 1) + L)))
    for i, n in enumerate(notes):
        s = marimba(NOTE[n], L, (vels or [1.0] * len(notes))[i])
        k = int(SR * gap * i)
        out[k:k + len(s)] += s[: len(out) - k]
    out = room(out)
    env = np.maximum.accumulate(np.abs(out)[::-1])[::-1]          # 이 지점 뒤 최대 크기
    cut = int(np.argmax(env < np.max(np.abs(out)) * 10 ** (CUT_DB / 20))) or len(out)
    out = out[:cut]
    fade = min(int(SR * FADE_S), len(out) // 2)
    out[-fade:] *= 0.5 * (1 + np.cos(np.linspace(0, np.pi, fade)))
    return out


SOUNDS = {
    "1-ready":      seq(["E5", "G5", "C6"], 0.11, 0.5, [0.85, 0.9, 1.0]),   # 준비 완료 미솔도
    "2-listen":     seq(["E5", "G5"], 0.10, 0.35),                       # 듣기 시작 미솔
    "3-idle":       seq(["G5", "E5"], 0.10, 0.35),                       # 대기로 솔미
    "4-disconnect": seq(["E5", "Eb5", "D5"], 0.17, 0.5, [1.0, 0.9, 0.85]),  # 끊김 미 미b 레(느리게)
    "5-camera":     seq(["A5"], 0.0, 0.25),                              # 카메라 라
}

def norm(y, peak_db=-6.0):
    return y / np.max(np.abs(y)) * 10 ** (peak_db / 20)

def write(path, y):
    pcm = (np.clip(y, -1, 1) * 32767).astype("<i2")
    with wave.open(path, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR); w.writeframes(pcm.tobytes())

out = sys.argv[1]
allp = []
for name, y in SOUNDS.items():
    y = norm(y)
    write(f"{out}/{name}.wav", y)
    allp += [y, np.zeros(int(SR * 1.0))]
write(f"{out}/0-all.wav", np.concatenate(allp))
print("ok", {k: round(len(v) / SR, 2) for k, v in SOUNDS.items()})
