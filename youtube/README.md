# 유튜브 쇼츠 자동 생성·업로드

리포트를 만들 때마다(KST 08:00 / 17:00 / 21:30, 발송 구간 안) 같은 데이터로 세로 쇼츠
(1080x1920, 약 80~90초)를 만들어 YouTube에 올린다.

장면: 인트로 → 미국 지수(+선물) → 국내 지수 → 금리·달러·원자재 → 경제지표 발표(있는 날만)
→ 미국 주요종목 전체 → 국내 주요종목 전체 → 마무리(리포트 링크·면책 문구).
내레이션은 edge-tts 한국어 음성(ko-KR-SunHiNeural). 적정주가·매매 신호는 공개 영상이라 넣지 않는다.

## 구성

| 파일 | 역할 |
|---|---|
| `snapshot.py` | 리포트 데이터 → JSON (`src/main.py`가 `REPORT_SNAPSHOT_FILE`이 있을 때 저장) |
| `script.py` | 장면 구성·대본·제목·설명 |
| `render.py` | 장면 PNG (Pillow, 한글 폰트) |
| `tts.py` | 음성 합성 |
| `video.py` | ffmpeg로 mp4 조립 |
| `upload.py` | YouTube Data API 업로드 |
| `auth_setup.py` | refresh_token 최초 발급 (로컬 1회) |
| `make_short.py` | 진입점 |

## 로컬에서 미리보기

```bash
.venv/bin/pip install -r youtube/requirements.txt   # ffmpeg는 brew install ffmpeg
.venv/bin/python -m youtube.make_short --sample --no-upload       # 예시 데이터
open youtube/output/short_*.mp4
```

## 업로드 설정 (최초 1회)

1. https://console.cloud.google.com 에서 프로젝트를 새로 만든다.
2. **API 및 서비스 → 라이브러리**에서 **YouTube Data API v3**를 사용 설정한다.
3. **Google 인증 플랫폼(OAuth 동의 화면)**: 사용자 유형 *외부*, 앱 이름·지원 이메일 입력.
   **대상(Audience)에서 앱을 '프로덕션'으로 게시**한다. '테스트' 상태로 두면 refresh_token이
   7일 만에 만료돼 업로드가 멈춘다. 게시해도 본인 계정만 쓰므로 검증(verification)은 필요 없다
   (로그인 때 "확인되지 않은 앱" 경고 → 고급 → 계속).
4. **클라이언트 → 클라이언트 만들기 → 데스크톱 앱**. 클라이언트 ID·보안 비밀번호를 `.env`에:
   ```
   YOUTUBE_CLIENT_ID=...
   YOUTUBE_CLIENT_SECRET=...
   ```
5. `.venv/bin/python -m youtube.auth_setup` 실행 → 브라우저에서 **쇼츠를 올릴 채널의 Google 계정**으로
   로그인·허용. refresh_token이 `.youtube_token.json`(커밋 안 됨)에 저장된다.
6. GitHub Secrets 등록 (스크립트가 명령을 출력한다):
   `YOUTUBE_CLIENT_ID`, `YOUTUBE_CLIENT_SECRET`, `YOUTUBE_REFRESH_TOKEN`
7. 공개 범위: 저장소 **Settings → Variables**에 `YOUTUBE_PRIVACY` (`private`/`unlisted`/`public`,
   없으면 `private`).

시크릿이 없으면 워크플로는 영상만 만들어 실행 결과의 아티팩트(`youtube-short`, 3일 보관)로 남긴다.

## 알아둘 제약

- **검수 전에는 비공개 고정**: 2020-07-28 이후 만든 Google Cloud 프로젝트로 API 업로드한 영상은
  YouTube API Services 검수(audit)를 통과하기 전까지 `YOUTUBE_PRIVACY`와 관계없이 비공개로 잠긴다.
  공개하려면 YouTube Studio에서 직접 바꾸거나, 검수를 신청한다
  (https://support.google.com/youtube/contact/yt_api_form).
- **할당량**: 기본 하루 10,000 units, 업로드 1회가 그 큰 몫을 쓴다. 하루 3회는 범위 안이지만
  수동 재실행이 겹치면 다음 날까지 업로드가 거부될 수 있다.
- **edge-tts**는 비공식 무료 엔드포인트라 막힐 수 있다. 실패하면 그 회차 영상은 만들지 않고
  워크플로 경고만 남는다(리포트·카카오 발송에는 영향 없음).
- 쇼츠 단계는 `continue-on-error`라 실패해도 실패 이슈가 열리지 않는다. 실행 요약의 경고를 본다.
