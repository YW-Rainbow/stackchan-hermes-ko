"""말한 사람 표시용 도구(서버 밖에서 실행).

  등록:  speaker_tool.py enroll <모델.onnx> <등록파일.json> <이름>[@마이크] <녹음.wav> [...]
         '@마이크'를 붙이면 그 사람의 마이크별 기준 하나로 넣는다(예: 소유자@로봇, 소유자@폰). 판정은 가장 높은 점수
  점검:  speaker_tool.py score  <모델.onnx> <등록파일.json> <녹음.wav> [...]
  교차:  speaker_tool.py loo    <모델.onnx> <이름> <그 사람 녹음 폴더 안 번호들: 01,03,...> <녹음 폴더>

등록 파일은 목소리 특징값(개인정보)이다. 공개 저장소에 넣지 않는다.
실행: uv run --no-project --with sherpa-onnx==1.13.8 --with numpy python tools/speaker_tool.py ...
"""
import glob
import json
import os
import sys
import wave

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "custom"))
from stackchan import speaker  # noqa: E402


def read_wave(path):
    with wave.open(path) as f:
        assert f.getnchannels() == 1 and f.getsampwidth() == 2, path
        data = np.frombuffer(f.readframes(f.getnframes()), dtype=np.int16)
        return data.astype(np.float32) / 32768, f.getframerate()


def centroid(embs):
    c = np.mean(np.stack(embs), axis=0)
    return c / np.linalg.norm(c)


def main(argv):
    mode, model = argv[0], argv[1]
    ext = speaker.make_extractor(model)
    if mode == "enroll":
        path, name, wavs = argv[2], argv[3], argv[4:]
        data = {"model": os.path.basename(model), "speakers": {}}
        if os.path.exists(path):
            data = json.load(open(path, encoding="utf-8"))
        vec = [round(float(x), 6) for x in centroid([speaker.embed(ext, *read_wave(w)) for w in wavs])]
        if "@" in name:
            name, mic = name.split("@", 1)
            cur = data["speakers"].get(name)
            if not isinstance(cur, dict):
                cur = {}   # 마이크 이름 없는 옛 기준은 버린다(마이크별로 다시 등록)
            cur[mic] = vec
            data["speakers"][name] = cur
        else:
            data["speakers"][name] = vec
        os.makedirs(os.path.dirname(path), exist_ok=True)
        json.dump(data, open(path, "w", encoding="utf-8"), ensure_ascii=False)
        os.chmod(path, 0o600)
        print(f"등록: {name} ← 녹음 {len(wavs)}개 → {path}")
    elif mode == "score":
        lab = speaker.SpeakerLabeler({"model": model, "enroll": argv[2]}, log=print)
        for w in argv[3:]:
            s, sr = read_wave(w)
            label, score = lab.label(s, sr)
            print(os.path.basename(w), f"{len(s) / sr:4.1f}초", label, "-" if score is None else f"{score:.2f}")
    elif mode == "loo":
        name, mine, folder = argv[2], set(argv[3].split(",")), argv[4]
        embs = {os.path.basename(w)[:2]: speaker.embed(ext, *read_wave(w)) for w in sorted(glob.glob(folder + "/*.wav"))}
        for k, e in embs.items():
            ref = centroid([embs[m] for m in mine if m != k])
            kind = f"{name}(자기 제외 등록)" if k in mine else "그 밖"
            print(k, f"{float(ref @ e):.2f}", kind)


if __name__ == "__main__":
    main(sys.argv[1:])
