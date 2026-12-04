#!/usr/bin/env python3
import html
import json
import re
import urllib.request
from datetime import datetime, timezone, timedelta
from pathlib import Path

CHANNEL = "wwwvvma"
CHANNEL_URL = f"https://t.me/s/{CHANNEL}"
MAX_POSTS = 9

OUT_DIR = Path("news")
IMG_DIR = OUT_DIR / "img"
JSON_PATH = OUT_DIR / "posts.json"

MONTHS_RU = [
    "", "января", "февраля", "марта", "апреля", "мая", "июня",
    "июля", "августа", "сентября", "октября", "ноября", "декабря"
]

HEADERS = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36",
    "Accept-Language": "ru-RU,ru;q=0.9,en;q=0.8",
}


def fetch_bytes(url: str, timeout: int = 20) -> bytes:
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def format_date_ru(iso_str: str) -> str:
    try:
        dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
        msk = dt.astimezone(timezone(timedelta(hours=3)))
        return f"{msk.day} {MONTHS_RU[msk.month]} {msk.year}"
    except Exception:
        return iso_str[:10]


def clean_tg_html(raw_html: str) -> str:
    text = re.sub(r"<br\s*/?>", "\n", raw_html, flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", "", text)
    text = html.unescape(text)
    lines = [line.strip() for line in text.splitlines()]
    cleaned = "\n".join(lines).strip()
    return re.sub(r"\n{3,}", "\n\n", cleaned)


def parse_posts(page_html: str) -> list[dict]:
    blocks = re.split(r'(?=<div class="tgme_widget_message_wrap\b)', page_html)
    posts = []

    for block in blocks:
        post_match = re.search(rf'data-post="{re.escape(CHANNEL)}/(\d+)"', block)
        if not post_match or "service_message" in block:
            continue
        post_id = int(post_match.group(1))

        text_match = re.search(
            r'<div class="tgme_widget_message_text[^"]*"[^>]*>(.*?)</div>',
            block,
            flags=re.DOTALL,
        )
        text = clean_tg_html(text_match.group(1)) if text_match else ""

        date_match = re.search(r'<time[^>]+datetime="([^"]+)"', block)
        date_iso = date_match.group(1) if date_match else ""
        date_ru = format_date_ru(date_iso) if date_iso else ""

        img_url = None
        photo_match = re.search(
            r'tgme_widget_message_photo_wrap[^>]*style="[^"]*background-image:url\(\'([^\']+)\'\)',
            block,
        )
        if photo_match:
            img_url = html.unescape(photo_match.group(1))

        has_video = (
            "tgme_widget_message_video_player" in block
            or "tgme_widget_message_roundvideo_player" in block
        )
        if not img_url and has_video:
            vid_thumb = re.search(
                r'tgme_widget_message_(?:video|roundvideo)_thumb[^>]*style="[^"]*background-image:url\(\'([^\']+)\'\)',
                block,
            )
            if vid_thumb:
                img_url = html.unescape(vid_thumb.group(1))

        if not text and not img_url:
            continue

        posts.append({
            "id": post_id,
            "date_iso": date_iso,
            "date": date_ru,
            "text": text,
            "remote_image": img_url,
            "image": None,
            "has_video": has_video,
            "url": f"https://t.me/{CHANNEL}/{post_id}",
        })

    posts.sort(key=lambda p: p["id"], reverse=True)
    return posts[:MAX_POSTS]


def download_images(posts: list[dict]) -> None:
    IMG_DIR.mkdir(parents=True, exist_ok=True)
    active_files = set()

    for post in posts:
        remote_url = post.pop("remote_image", None)
        if not remote_url:
            continue
        filename = f"post_{post['id']}.jpg"
        local_path = IMG_DIR / filename
        active_files.add(filename)

        if not local_path.exists():
            try:
                local_path.write_bytes(fetch_bytes(remote_url))
            except Exception as exc:
                print(f"Не удалось скачать фото для поста {post['id']}: {exc}")
                continue

        post["image"] = f"news/img/{filename}"

    for existing in IMG_DIR.glob("post_*.jpg"):
        if existing.name not in active_files:
            try:
                existing.unlink()
            except OSError:
                pass


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    raw = fetch_bytes(CHANNEL_URL).decode("utf-8", errors="replace")
    posts = parse_posts(raw)
    download_images(posts)

    payload = {
        "channel": CHANNEL,
        "channel_url": f"https://t.me/{CHANNEL}",
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "posts": posts,
    }

    JSON_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Сохранено постов: {len(posts)} -> {JSON_PATH}")


if __name__ == "__main__":
    main()
