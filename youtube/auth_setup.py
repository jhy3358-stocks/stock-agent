"""YouTube 업로드 refresh_token 최초 발급 (로컬에서 1회 실행).

사전 준비 (youtube/README.md 참고):
  Google Cloud 콘솔에서 YouTube Data API v3 사용 설정, OAuth 동의 화면 '프로덕션'으로 게시,
  OAuth 클라이언트 ID(유형: 데스크톱 앱) 생성 후 .env에 YOUTUBE_CLIENT_ID / YOUTUBE_CLIENT_SECRET.

사용법:
  .venv/bin/python -m youtube.auth_setup
  -> 브라우저가 열리면 업로드할 채널의 Google 계정으로 로그인·허용
  -> 받은 refresh_token을 .youtube_token.json에 저장하고 GitHub Secrets 등록 명령을 안내한다.

데스크톱 앱 클라이언트의 루프백(127.0.0.1) 리디렉트를 쓰므로 별도 서버가 필요 없다.
"""
from __future__ import annotations

import http.server
import json
import os
import secrets
import sys
import urllib.parse
import webbrowser
from pathlib import Path

import requests
from dotenv import load_dotenv

from youtube.upload import SCOPE, TOKEN_URL

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_FILE = Path(__file__).resolve().parent.parent / ".youtube_token.json"


def _callback_server(state: str):
    """루프백 리디렉트를 받을 로컬 서버, 리디렉트 URI, 결과 dict."""
    result: dict = {}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            if query.get("state", [""])[0] == state:
                result.update({k: v[0] for k, v in query.items()})
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            message = "인증 완료. 터미널로 돌아가세요." if "code" in result else "인증 실패. 터미널을 확인하세요."
            self.wfile.write(message.encode("utf-8"))

        def log_message(self, *args):
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    redirect_uri = f"http://127.0.0.1:{server.server_port}"
    return server, redirect_uri, result


def main() -> None:
    load_dotenv()
    client_id = os.environ.get("YOUTUBE_CLIENT_ID")
    client_secret = os.environ.get("YOUTUBE_CLIENT_SECRET")
    if not client_id or not client_secret:
        sys.exit(".env에 YOUTUBE_CLIENT_ID, YOUTUBE_CLIENT_SECRET을 먼저 채워주세요.")

    state = secrets.token_urlsafe(16)
    server, redirect_uri, result = _callback_server(state)
    url = AUTH_URL + "?" + urllib.parse.urlencode({
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": SCOPE,
        "access_type": "offline",
        "prompt": "consent",  # 매번 refresh_token을 새로 받도록
        "state": state,
    })
    print("브라우저에서 다음 주소를 열어 업로드할 채널의 계정으로 로그인하세요:\n" + url)
    webbrowser.open(url)
    while "code" not in result and "error" not in result:
        server.handle_request()
    server.server_close()
    if "error" in result:
        sys.exit(f"인증 거부/실패: {result['error']}")

    response = requests.post(TOKEN_URL, data={
        "code": result["code"],
        "client_id": client_id,
        "client_secret": client_secret,
        "redirect_uri": redirect_uri,
        "grant_type": "authorization_code",
    }, timeout=20)
    if response.status_code != 200:
        sys.exit(f"토큰 교환 실패 (status={response.status_code}): {response.text}")
    refresh_token = response.json().get("refresh_token")
    if not refresh_token:
        sys.exit("refresh_token이 응답에 없습니다. 계정의 앱 액세스를 해제한 뒤 다시 실행하세요.")

    TOKEN_FILE.write_text(json.dumps({"refresh_token": refresh_token}), encoding="utf-8")
    os.chmod(TOKEN_FILE, 0o600)
    print(f"\nrefresh_token을 {TOKEN_FILE}에 저장했습니다 (커밋 금지, .gitignore 등록됨).")
    print("GitHub Secrets 등록 (저장소 루트에서, 앞의 둘은 값을 물어보면 붙여넣기):")
    print("  gh secret set YOUTUBE_CLIENT_ID")
    print("  gh secret set YOUTUBE_CLIENT_SECRET")
    print("  python -c \"import json;print(json.load(open('.youtube_token.json'))['refresh_token'])\""
          " | gh secret set YOUTUBE_REFRESH_TOKEN")

if __name__ == "__main__":
    main()
