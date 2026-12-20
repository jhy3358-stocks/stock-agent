"""YouTube Data API v3 영상 업로드 (requests로 직접 호출, google 클라이언트 라이브러리 미사용).

인증: youtube/auth_setup.py로 한 번 받은 refresh_token으로 매번 access_token을 새로 받는다.
  YOUTUBE_CLIENT_ID, YOUTUBE_CLIENT_SECRET, YOUTUBE_REFRESH_TOKEN (GitHub Secrets)
공개 범위: YOUTUBE_PRIVACY (private / unlisted / public, 기본 private).
  주의: 검수(audit)를 받지 않은 Google Cloud 프로젝트로 올린 영상은 요청 값과 관계없이 YouTube가
  비공개로 잠근다. 공개로 올리려면 YouTube API Services 검수를 신청해야 한다.
할당량: videos.insert 1회가 일일 기본 할당량(10,000 units)의 큰 몫을 쓴다. 하루 3회 업로드는 범위 안.
업로드는 재개 가능(resumable) 방식: 세션 URL을 받은 뒤 파일을 한 번에 PUT한다.
"""
from __future__ import annotations

import json
import logging
import os
import time
from pathlib import Path
from typing import List, Optional

import requests

logger = logging.getLogger(__name__)

TOKEN_URL = "https://oauth2.googleapis.com/token"
UPLOAD_URL = "https://www.googleapis.com/upload/youtube/v3/videos"
SCOPE = "https://www.googleapis.com/auth/youtube.upload"
CATEGORY_NEWS = "25"  # News & Politics
PRIVACY_VALUES = {"private", "unlisted", "public"}
RETRY_DELAYS = (5, 20)


class YouTubeUploadError(RuntimeError):
    pass


def credentials_from_env() -> Optional[tuple]:
    values = tuple(os.environ.get(k) for k in
                   ("YOUTUBE_CLIENT_ID", "YOUTUBE_CLIENT_SECRET", "YOUTUBE_REFRESH_TOKEN"))
    return values if all(values) else None


def access_token(client_id: str, client_secret: str, refresh_token: str) -> str:
    response = requests.post(TOKEN_URL, data={
        "client_id": client_id,
        "client_secret": client_secret,
        "refresh_token": refresh_token,
        "grant_type": "refresh_token",
    }, timeout=20)
    if response.status_code != 200:
        # invalid_grant: 토큰 만료·취소. OAuth 동의 화면이 '테스트' 상태면 7일 만에 만료된다
        raise YouTubeUploadError(f"access_token 발급 실패 (status={response.status_code}): {response.text}")
    return response.json()["access_token"]


def privacy_status() -> str:
    value = os.environ.get("YOUTUBE_PRIVACY", "private").strip().lower() or "private"
    if value not in PRIVACY_VALUES:
        raise YouTubeUploadError(f"YOUTUBE_PRIVACY 값이 잘못됐습니다: {value}")
    return value


def video_metadata(title: str, description: str, tags: List[str], privacy: str) -> dict:
    return {
        "snippet": {
            "title": title,
            "description": description,
            "tags": tags,
            "categoryId": CATEGORY_NEWS,
            "defaultLanguage": "ko",
            "defaultAudioLanguage": "ko",
        },
        "status": {
            "privacyStatus": privacy,
            "selfDeclaredMadeForKids": False,
            "embeddable": True,
        },
    }


def _start_session(token: str, metadata: dict, size: int) -> str:
    response = requests.post(
        UPLOAD_URL,
        params={"uploadType": "resumable", "part": "snippet,status"},
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json; charset=UTF-8",
            "X-Upload-Content-Type": "video/mp4",
            "X-Upload-Content-Length": str(size),
        },
        data=json.dumps(metadata, ensure_ascii=False).encode("utf-8"),
        timeout=30,
    )
    if response.status_code != 200 or "Location" not in response.headers:
        raise YouTubeUploadError(f"업로드 세션 생성 실패 (status={response.status_code}): {response.text}")
    return response.headers["Location"]


def upload_video(path: Path, title: str, description: str, tags: List[str],
                 credentials: tuple, privacy: Optional[str] = None) -> str:
    """업로드한 영상 ID를 돌려준다."""
    token = access_token(*credentials)
    metadata = video_metadata(title, description, tags, privacy or privacy_status())
    size = path.stat().st_size
    session_url = _start_session(token, metadata, size)
    for delay in (*RETRY_DELAYS, None):
        try:
            with path.open("rb") as fh:
                response = requests.put(session_url, data=fh, timeout=600, headers={
                    "Authorization": f"Bearer {token}",
                    "Content-Type": "video/mp4",
                    "Content-Length": str(size),
                })
            if response.status_code in (200, 201):
                return response.json()["id"]
            if response.status_code < 500 or delay is None:
                raise YouTubeUploadError(f"업로드 실패 (status={response.status_code}): {response.text}")
            logger.warning("업로드 서버 오류 %s, %s초 후 재시도", response.status_code, delay)
        except (requests.ConnectionError, requests.Timeout) as exc:
            if delay is None:
                raise YouTubeUploadError(f"업로드 연결 실패: {exc}") from exc
            logger.warning("업로드 연결 오류, %s초 후 재시도: %s", delay, exc)
        # 세션 URL로 처음부터 다시 보낸다(부분 이어 보내기는 생략: 쇼츠는 수 MB)
        time.sleep(delay)
    raise AssertionError("unreachable")
