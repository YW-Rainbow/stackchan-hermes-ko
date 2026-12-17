# 말로 볼륨 바꾸기 시험(서버 없이, 로봇 도구는 가짜). 실행: uv run -q --no-project --with loguru python voice-server/tools/test_volume.py

import os, sys, types, asyncio, json, threading
os.chdir(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
sys.path.insert(0, 'custom/stackchan')
for n in ['config','config.logger','core','core.utils','core.utils.util','core.providers','core.providers.tools',
          'core.providers.tools.device_mcp','core.providers.tools.device_mcp.mcp_handler','core.stackchan']:
    sys.modules.setdefault(n, types.ModuleType(n))
from loguru import logger
sys.modules['config.logger'].setup_logging = lambda: logger
sys.modules['core.utils.util'].sanitize_tool_name = lambda s: s.replace('.', '_')
import volume; sys.modules['core.stackchan.volume'] = volume; sys.modules['core.stackchan'].volume = volume
state = {'v': 75}; calls = []
async def call_mcp_tool(conn, client, name, args, timeout=5):
    calls.append((name, args))
    if name == 'self_get_device_status':
        return json.dumps({"audio_speaker": {"volume": state['v']}})
    if name == 'self_audio_speaker_set_volume':
        state['v'] = json.loads(args)['volume']; return 'true'
sys.modules['core.providers.tools.device_mcp.mcp_handler'].call_mcp_tool = call_mcp_tool
import body
class C:
    def has_tool(self, n): return True
class Conn: pass
loop = asyncio.new_event_loop(); threading.Thread(target=loop.run_forever, daemon=True).start()
c = Conn(); c.loop = loop; c.mcp_client = C(); body._conns['s'] = c
for said in ['볼륨 3', '볼륨 좀 키워', '지금 볼륨 몇이야?', '볼륨 1', '소리 좀 줄여', '볼륨 최대로', '볼륨 키워', '볼륨 35', '볼륨 영으로', '볼륨 7', '볼륨 몇이야', '볼륨 8로', '볼륨 몇', '볼륨 2']:
    op = volume.parse(said); b, a = body.set_volume('s', *op)
    print(f"{said:12} -> {op} {b}->{a}  '{volume.reply(op[0], b, a, asked=op[1] if op[0]=='set' else None)}'")

import sys; sys.path.insert(0,'custom/stackchan'); import volume as v
cases={'스택찬 볼륨십.':('set',100),'볼륨 십.':('set',100),'볼륨 삼십.':('set',30),'볼륨 삼십오 퍼센트로':('set',35),'볼륨 3.':('set',30),
'볼륨 삼.':('set',30),'볼륨 칠로 해 줘.':('set',70),'볼륨 백.':('set',100),'볼륨이 너무 커.':('add',-10),'볼륨 이로':('set',20),
'소리 좀 줄여 줘.':('add',-10),'무슨 소리야?':None,'지금 볼륨 몇이야?':('get',None),'볼륨 세 단계':('set',30),'볼륨 오십 퍼센트':('set',50),
'오늘 회의에서 볼륨 이야기 나왔는데 그거 어떻게 생각해':None,'볼륨 다섯':('set',50),'볼륨운팔.':('set',80),'스택찬 볼륨을 팔로 맞추라고.':('set',80),'스택찬 볼륨6.':('set',60),'볼륨 몇야?':('get',None),'볼륨은 오.':('set',50),'맞추라고.':None}
bad=0
for s,exp in cases.items():
    got=v.parse(s); ok=got==exp; bad+=not ok
    print('OK ' if ok else 'BAD', s,'->',got, '' if ok else f'(기대 {exp})')
print('실패', bad)

# 볼륨을 방금 바꾼 뒤의 이어지는 말(받아쓰기가 띄어 적은 모양 포함)
import time as _t
v._last.clear()
ctx_before={'2단 낮춰.':None,'조금 더 크게 해 줘.':None}
ctx_after={'2단 낮춰.':('add',-20),'조 금만 더 크 게 해 봤요.':('add',10),'두 단계 올려':('add',20),'한 칸 내려':('add',-10),
           '지금 몇 시야?':None,'오늘 날씨 어때?':None}
no_ctx={'지금 볼륨 며칠야?':('get',None),'소리 조금 더 크 게 해.':('add',10),'볼륨 두 단계 낮춰':('add',-20),'볼륨 세 단계':('set',30)}
bad2=0
for s,exp in ctx_before.items():
    got=v.parse(s,'x'); bad2+=got!=exp; print('OK ' if got==exp else 'BAD','(이전 없음)',s,'->',got)
v.mark('x')
for s,exp in ctx_after.items():
    got=v.parse(s,'x'); bad2+=got!=exp; print('OK ' if got==exp else 'BAD','(방금 바꿈)',s,'->',got)
for s,exp in no_ctx.items():
    got=v.parse(s); bad2+=got!=exp; print('OK ' if got==exp else 'BAD',s,'->',got)
print('이어지는 말 실패', bad2)

# 단계로 올리고 내리기, 숫자를 한 글자로 적은 모양
cases3={'볼륨 2 단계 낮춰 봐.':('add',-20),'볼륨 3 단계 크 게 해.':('add',30),'볼륨 구.':('set',90),'볼륨치.':('set',70),
        '스택찬 지금 볼륨이 몇이니?':('get',None),'볼륨9.':('set',90),'볼륨 세 단계':('set',30),'볼륨 2단계':('set',20),'아니.':None}
v._last.clear(); bad3=0
for s,exp in cases3.items():
    got=v.parse(s); bad3+=got!=exp; print('OK ' if got==exp else 'BAD',s,'->',got)
print('단계·숫자 실패', bad3)
sys.exit(1 if bad or bad2 or bad3 else 0)
