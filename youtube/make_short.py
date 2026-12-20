"""리포트 스냅샷 -> 쇼츠 mp4 -> (인증 정보가 있으면) YouTube 업로드.

사용법:
  python -m youtube.make_short --snapshot <report_snapshot.json> [--out DIR] [--no-upload]
  python -m youtube.make_short --sample --no-upload   # 예시 데이터로 영상만 만들어 보기

업로드는 YOUTUBE_CLIENT_ID / YOUTUBE_CLIENT_SECRET / YOUTUBE_REFRESH_TOKEN이 모두 있을 때만 한다.
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

from dotenv import load_dotenv

from youtube.render import render_scene
from youtube.script import build_scenes, date_text, report_time, slot_name, video_description, video_title
from youtube.snapshot import load_snapshot
from youtube.tts import synthesize
from youtube.upload import credentials_from_env, upload_video
from youtube.video import assemble

logger = logging.getLogger(__name__)
SAMPLE_SNAPSHOT = Path(__file__).resolve().parent / "sample_snapshot.json"
TAGS = ["주식", "증시", "미국주식", "코스피", "나스닥", "S&P500", "Shorts"]


def make_video(snapshot: dict, out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    work = out_dir / "work"
    work.mkdir(exist_ok=True)
    scenes = build_scenes(snapshot)
    moment = report_time(snapshot)
    header = f"주식 브리핑 · {date_text(moment)} {moment:%H:%M}"
    parts = []
    for n, scene in enumerate(scenes):
        image, audio = work / f"scene{n:02d}.png", work / f"scene{n:02d}.mp3"
        render_scene(scene, header, n, len(scenes)).save(image)
        synthesize(scene.narration, audio)
        parts.append((image, audio))
        logger.info("장면 %d/%d %s: %s", n + 1, len(scenes), scene.key, scene.narration)
    video = out_dir / f"short_{moment:%Y%m%d_%H%M}.mp4"
    seconds = assemble(parts, video, work)
    (out_dir / "metadata.json").write_text(json.dumps({
        "title": video_title(snapshot),
        "description": video_description(snapshot, scenes),
    }, ensure_ascii=False, indent=1), encoding="utf-8")
    logger.info("영상 생성 완료: %s (%.1f초, %s %s)", video, seconds, date_text(moment), slot_name(moment))
    return video


def main(argv=None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    load_dotenv()
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--snapshot", type=Path)
    source.add_argument("--sample", action="store_true")
    parser.add_argument("--out", type=Path, default=Path("youtube/output"))
    parser.add_argument("--no-upload", action="store_true")
    args = parser.parse_args(argv)

    path = SAMPLE_SNAPSHOT if args.sample else args.snapshot
    if not path.exists():
        logger.warning("스냅샷 %s이 없어 쇼츠를 만들지 않습니다 (발송 구간 밖 등).", path)
        return 0
    snapshot = load_snapshot(path)
    video = make_video(snapshot, args.out)

    if args.no_upload:
        return 0
    credentials = credentials_from_env()
    if credentials is None:
        logger.warning("YOUTUBE_CLIENT_ID/SECRET/REFRESH_TOKEN이 없어 업로드를 건너뜁니다.")
        return 0
    meta = json.loads((args.out / "metadata.json").read_text(encoding="utf-8"))
    video_id = upload_video(video, meta["title"], meta["description"], TAGS, credentials)
    logger.info("업로드 완료: https://youtube.com/shorts/%s", video_id)
    return 0


if __name__ == "__main__":
    sys.exit(main())
