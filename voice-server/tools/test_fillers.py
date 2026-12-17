"""맞장구 고르기(custom/stackchan/fillers.py) 시험. 설정은 data/config.example.yaml 을 읽는다.

실행: uv run -q --no-project --with pyyaml python voice-server/tools/test_fillers.py
예문이 기대한 규칙으로 가는지 본다. 예문은 모두 지어낸 문장이다.
"""
import os
import sys

import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "custom", "stackchan"))
import fillers  # noqa: E402
import names  # noqa: E402

cfg = yaml.safe_load(open(os.path.join(HERE, "..", "data", "config.example.yaml"), encoding="utf-8"))
llm = cfg["LLM"][cfg["selected_module"]["LLM"]]
names.configure(cfg)   # 부르는 말은 설정 맨 위 assistant 칸에서
CALL = names.call_words()[0]
TO_ROBOT = next(r["name"] for r in llm["filler_rules"] if r["match"].startswith("^너"))   # 로봇에게 묻는 말('너는…') 규칙
print("규칙", fillers.configure(llm["filler_rules"], log=print), "개")

bad = 0
for said, want in [
    (f"{CALL} 안녕.", "인사만"), (f"안녕 {CALL} 잘 있었니.", "인사만"), ("안녕하세요 반가워요 오늘 처음 뵙네요.", "인사"),
    ("그래.", "짧은대답"), (f"그래 {CALL} 수고했다.", "끝인사"),
    ("오늘 날씨는 어때?", "조회"), ("지금 몇 시야?", "조회"), ("내일 날씨 알려 줘.", "조회"),
    ("사진 한번 찍어보자.", "보기"), ("왜 카메라가 안 켜지지?", "왜·의견"),
    (f"{CALL} 다리가 아픈데 어떡하지?", "속상"), ("혹시 걱정이 되니?", "왜·의견"),
    ("나 어제 공원에 갔었어.", "이야기"), ("친구가 감기에 걸렸어.", "속상"), ("오늘 안 아파서 기분이 좋아.", "좋은일"),
    ("오늘 점심 엄청 맛있었어.", "좋은일"), ("너 굉장히 똑똑하구나.", "칭찬"), ("아니 그거 말고 다른 거.", "정정"),
    (f"{CALL} 우리 끝말잇기 하자 내가 먼저 할게 기차.", "놀이"), ("우리 동네에 공원이 있어.", "이야기"),
    (f"{CALL} 너는 오늘 뭐 했어?", TO_ROBOT), ("다시 시도해 봐.", "부탁"), ("내일 아침에 뭐 먹을까?", "왜·의견"),
    ("신나게 춤춘다면서 그냥.", "몸동작"), ("고개 도리도리 해봐.", "몸동작"), ("춤 한번 쳐볼래.", "몸동작"),
    ("오늘 진짜 신났다면서 그냥.", "정정"), ("Robot, can you speak in English.", "영어"), ("Yeah.", None),
    ("이 문장 영어로 어떻게 말해?", "왜·의견"), (f"안녕 {CALL}.", "인사만"),
    ("이 더하기 3은 몇이야?", "물음"), ("그거 얼마야?", "물음"), ("거기 어디야?", "물음"),
    ("나 어제 뭐 먹었어.", "이야기"), ("아이고 알겠어.", "받았음"),
]:
    got, _ = fillers.classify(said)
    ok = got == want
    bad += not ok
    print("OK " if ok else "BAD", said, "->", got, "" if ok else f"(기대 {want})")

print("실패", bad)
sys.exit(1 if bad else 0)
