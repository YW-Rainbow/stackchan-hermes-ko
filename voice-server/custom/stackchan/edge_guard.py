"""서버를 인터넷에 열 때의 문단속. 서버 원본 파일은 고치지 않고 함수 몇 개만 감싼다.

리버스 프록시나 터널을 거쳐 들어온 요청(OTA 공개 주소, 대화 공개 주소(wss) → localhost:8000)을 인터넷 요청으로 본다.

1. OTA: 원본은 아무 기기 번호로 요청해도 접속 토큰을 내준다. 등록한 기기(기기 번호 + 클라이언트 번호 한 쌍)에만
   토큰을 주고 나머지는 403으로 거절한다. 클라이언트 번호는 로봇이 처음 켤 때 만든 무작위 UUID라 짐작하기 어렵다.
   로봇을 초기화하면 클라이언트 번호가 바뀌므로, 거절 기록에 나온 새 번호로 설정을 고친다.
2. WebSocket: 허용 목록(allowed_devices, 서버 시험 도구)은 토큰 없이 들어오는데, 인터넷(리버스 프록시·터널을
   거친 요청)에서는 이 예외를 쓰지 못하게 한다. 내부망에서 하는 시험은 그대로 된다.

app.py 순서상 WebSocketServer 가 모듈(두뇌 연결)을 먼저 만들고 그 뒤에 OTA 경로를 등록하므로,
두뇌 연결(hermes.py)을 만들 때 여기서 감싸면 OTA 경로에도 적용된다.
"""

_state = {"installed": False, "devices": set(), "log": None, "public_ws": ""}


def _say(text):
    if _state["log"]:
        _state["log"](text)


def _from_internet(headers):
    """터널(cf-* 머리글) 또는 리버스 프록시(x-real-ip·x-forwarded-for)를 거쳐 온 요청.
    내부망에서 :8000·:8003 으로 바로 붙은 요청에는 이 머리글이 없다. 밖에서 온 요청은 프록시가 머리글을 붙이므로 숨길 수 없다."""
    try:
        return bool(headers.get("cf-connecting-ip") or headers.get("cf-ray")
                    or headers.get("x-real-ip") or headers.get("x-forwarded-for"))
    except Exception:
        return False


def install(devices, log=None, public_websocket=""):
    """devices: [{device_id, client_id}, ...]. 비어 있으면 감싸지 않는다(원본 그대로).
    public_websocket: 인터넷으로 들어온 OTA 요청에 알려 줄 대화 주소(wss://…). 내부망 요청에는 원래 주소를 그대로 준다."""
    pairs = set()
    for d in devices or []:
        if isinstance(d, dict) and d.get("device_id") and d.get("client_id"):
            pairs.add((str(d["device_id"]).lower(), str(d["client_id"]).lower()))
    _state["devices"] = pairs
    _state["log"] = log
    _state["public_ws"] = public_websocket or ""
    if not pairs:
        return False
    if _state["installed"]:
        return True
    try:
        from aiohttp import web
        from core.api.ota_handler import OTAHandler
        from core.websocket_server import WebSocketServer
        from core.auth import AuthenticationError
    except ImportError:
        return False

    original_post = OTAHandler.handle_post

    async def guarded_post(self, request):
        dev = (request.headers.get("device-id") or "").lower()
        cid = (request.headers.get("client-id") or "").lower()
        if (dev, cid) not in _state["devices"]:
            where = "인터넷" if _from_internet(request.headers) else "내부망"
            _say(f"OTA 거절: 등록 안 된 기기({where}) 기기 {dev or '-'} 클라이언트 {cid[:8] or '-'}…")
            return web.json_response({"error": "device not registered"}, status=403)
        res = await original_post(self, request)
        if _state["public_ws"] and _from_internet(request.headers):
            try:   # 인터넷으로 온 로봇에는 공개 대화 주소를 알려 준다
                import json
                body = json.loads(res.text)
                if isinstance(body.get("websocket"), dict):
                    body["websocket"]["url"] = _state["public_ws"]
                    out = web.json_response(body, status=res.status)
                    for k, v in res.headers.items():   # 원본이 붙인 CORS 머리글을 살린다(폰 브라우저 화면이 읽을 수 있게)
                        if k.lower().startswith("access-control-"):
                            out.headers[k] = v
                    return out
            except Exception as e:
                _say(f"공개 대화 주소로 바꾸기 실패: {type(e).__name__}")
        return res

    original_auth = WebSocketServer._handle_auth

    async def guarded_auth(self, websocket):
        headers = websocket.request.headers
        dev = headers.get("device-id")
        if _from_internet(headers) and self.allowed_devices and dev in self.allowed_devices:
            _say(f"접속 거절: 시험 도구 번호는 인터넷에서 쓸 수 없음({dev})")
            raise AuthenticationError("allowed_devices is LAN only")
        return await original_auth(self, websocket)

    def _closed(original, what):
        async def handler(self, request):
            if _from_internet(request.headers):   # 로봇이 쓰지 않는 길(안내 GET·펌웨어 내려받기)은 인터넷에서 닫는다
                _say(f"{what} 거절: 인터넷에서는 닫힌 길")
                return web.Response(status=404)
            return await original(self, request)
        return handler

    OTAHandler.handle_get = _closed(OTAHandler.handle_get, "OTA 안내")
    OTAHandler.handle_download = _closed(OTAHandler.handle_download, "펌웨어 내려받기")
    try:
        from core.api.vision_handler import VisionHandler
    except ImportError:
        VisionHandler = None
    if VisionHandler is not None:
        original_vision = VisionHandler.handle_post

        async def guarded_vision(self, request):
            # 3. 사진(사진 설명): 인터넷에서 온 요청은 등록한 기기 쌍만 받고 시험용 예외(Client-Id: web_test_client)는 막는다.
            #    그 뒤 원본이 서버 비밀 키로 만든 토큰(Authorization)과 기기 번호가 맞는지 다시 본다.
            if _from_internet(request.headers):
                dev = (request.headers.get("device-id") or "").lower()
                cid = (request.headers.get("client-id") or "").lower()
                if (dev, cid) not in _state["devices"]:
                    _say(f"사진 거절: 등록 안 된 기기(인터넷) 기기 {dev or '-'} 클라이언트 {cid[:8] or '-'}…")
                    return web.json_response({"success": False, "message": "device not registered"}, status=403)
            return await original_vision(self, request)

        VisionHandler.handle_post = guarded_vision
        VisionHandler.handle_get = _closed(VisionHandler.handle_get, "사진 안내")
    OTAHandler.handle_post = guarded_post
    WebSocketServer._handle_auth = guarded_auth
    _state["installed"] = True
    return True
