"""Publish the next certiPass carousel once per Chișinău date."""

import argparse
import json
import os
import sys
import time
import base64
import hashlib
from datetime import date, datetime
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo
from cryptography.fernet import Fernet, InvalidToken


ROOT = Path(__file__).resolve().parent
MANIFEST = ROOT / "data" / "posts.json"
STATE = ROOT / "data" / "state.json"
TOKEN_FILE = ROOT / "data" / "token.enc"
TZ = ZoneInfo("Europe/Chisinau")
GRAPH_VERSION = os.environ.get("META_GRAPH_VERSION", "v26.0")
GRAPH = f"https://graph.instagram.com/{GRAPH_VERSION}"
TOKEN = os.environ.get("META_ACCESS_TOKEN", "")
IG_USER_ID = os.environ.get("IG_USER_ID", "")
MEDIA_BASE_URL = os.environ.get("MEDIA_BASE_URL", "").rstrip("/")


def announce(message):
    print(message, flush=True)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as stream:
            stream.write(message + "\n\n")


def cipher():
    key = base64.urlsafe_b64encode(hashlib.sha256(TOKEN.encode("utf-8")).digest())
    return Fernet(key)


def load_current_token():
    if not TOKEN_FILE.exists():
        return TOKEN
    try:
        return cipher().decrypt(TOKEN_FILE.read_bytes().strip()).decode("utf-8")
    except (InvalidToken, UnicodeError) as exc:
        raise RuntimeError(
            "Saved token cannot be decrypted with META_ACCESS_TOKEN. "
            "If the GitHub secret was replaced, run the replace-token action."
        ) from exc


def refresh_token(current_token):
    url = "https://graph.instagram.com/refresh_access_token?" + urlencode({
        "grant_type": "ig_refresh_token",
        "access_token": current_token,
    })
    try:
        with urlopen(Request(url, headers={"User-Agent": "certiPass-instagram-publisher/1.0"}), timeout=35) as response:
            result = json.load(response)
            if not result.get("access_token"):
                raise RuntimeError("Meta returned no refreshed token")
            return result["access_token"]
    except HTTPError as exc:
        try:
            error = json.loads(exc.read()).get("error", {})
            code = error.get("code")
            subcode = error.get("error_subcode")
        except (ValueError, UnicodeError, AttributeError):
            code = subcode = None
        detail = f"HTTP {exc.code}"
        if isinstance(code, int):
            detail += f", Meta code {code}"
        if isinstance(subcode, int):
            detail += f", subcode {subcode}"
        hint = (
            " If the token is invalid or expired, obtain a fresh long-lived token, "
            "update META_ACCESS_TOKEN and run the replace-token action."
            if exc.code in (400, 401, 403) else ""
        )
        raise RuntimeError(f"Meta token refresh failed ({detail}).{hint}") from exc
    except URLError as exc:
        raise RuntimeError("Could not connect to Meta to refresh the token; retry later.") from exc


def request(path, params=None, method="GET"):
    url = f"{GRAPH}/{path.lstrip('/')}"
    body = None
    if method == "POST":
        body = urlencode(params or {}).encode("utf-8")
    elif params:
        url += "?" + urlencode(params)
    req = Request(url, data=body, method=method,
                  headers={"Authorization": f"Bearer {TOKEN}",
                           "User-Agent": "certiPass-instagram-publisher/1.0"})
    try:
        with urlopen(req, timeout=35) as response:
            return json.load(response)
    except HTTPError as exc:
        try:
            error = json.loads(exc.read()).get("error", {})
            detail = f"{error.get('message', 'Meta request failed')} (code {error.get('code', exc.code)})"
        except (ValueError, UnicodeError):
            detail = f"HTTP {exc.code}"
        raise RuntimeError(detail) from exc
    except URLError as exc:
        raise RuntimeError(f"Meta connection failed: {exc.reason}") from exc


def image_url(day, number):
    return f"{MEDIA_BASE_URL}/day-{day:03}-{number:02}.jpg"


def check_public_image(url):
    req = Request(url, headers={"User-Agent": "certiPass-instagram-publisher/1.0"})
    try:
        with urlopen(req, timeout=35) as response:
            content_type = response.headers.get("Content-Type", "").split(";")[0]
            if content_type not in ("image/jpeg", "image/jpg"):
                raise RuntimeError(f"Image URL returned {content_type or 'no content type'}: {url}")
            if not response.read(16).startswith(b"\xff\xd8\xff"):
                raise RuntimeError(f"Image URL did not return a JPEG: {url}")
    except HTTPError as exc:
        raise RuntimeError(f"Image URL returned HTTP {exc.code}: {url}") from exc


def recent_captions():
    # Fail closed if the read fails; publishing without this check could duplicate a post.
    result = request(f"{IG_USER_ID}/media", {"fields": "id,caption", "limit": 100})
    return {item.get("caption", "") for item in result.get("data", [])}


def wait_until_ready(container_id):
    for attempt in range(18):
        result = request(container_id, {"fields": "status_code,status"})
        status = result.get("status_code")
        if status == "FINISHED":
            return
        if status in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"Meta media container status: {status}")
        time.sleep(5 if attempt < 5 else 10)
    raise RuntimeError("Meta media container was not ready in time")


def publish_carousel(day, caption):
    urls = [image_url(day, number) for number in (1, 2)]
    for url in urls:
        check_public_image(url)
    children = []
    for url in urls:
        result = request(f"{IG_USER_ID}/media", {
            "image_url": url,
            "is_carousel_item": "true",
        }, method="POST")
        children.append(result["id"])
    parent = request(f"{IG_USER_ID}/media", {
        "media_type": "CAROUSEL",
        "children": ",".join(children),
        "caption": caption,
    }, method="POST")
    wait_until_ready(parent["id"])
    try:
        result = request(f"{IG_USER_ID}/media_publish", {
            "creation_id": parent["id"]
        }, method="POST")
    except RuntimeError as exc:
        # An interrupted response may follow a successful publish. Never retry blindly.
        raise RuntimeError(f"Publish result uncertain; check Instagram before retrying. {exc}") from exc
    return result["id"]


def save_state(state):
    STATE.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

def store_token(token, seed):
    key = base64.urlsafe_b64encode(hashlib.sha256(seed.encode("utf-8")).digest())
    TOKEN_FILE.write_bytes(Fernet(key).encrypt(token.encode("utf-8")) + b"\n")


def main(mode="publish"):
    global TOKEN
    if not TOKEN or not IG_USER_ID:
        raise RuntimeError("Set META_ACCESS_TOKEN and IG_USER_ID in GitHub settings.")
    today = datetime.now(TZ).date().isoformat()
    state = json.loads(STATE.read_text(encoding="utf-8"))
    original_token = TOKEN

    if mode == "replace-token":
        # Validate the new GitHub secret directly, not the old encrypted token.
        # This is a read-only Instagram request. Do not mention or log the secret.
        recent_captions()
        store_token(original_token, original_token)
        state["token_refreshed_at"] = today
        save_state(state)
        announce("Replacement token validated and saved securely. Nothing was published.")
        return

    TOKEN = load_current_token()
    if mode == "check":
        recent_captions()
        day = int(state["next_day"])
        posts = json.loads(MANIFEST.read_text(encoding="utf-8"))
        if day <= len(posts):
            if not MEDIA_BASE_URL:
                raise RuntimeError("Set MEDIA_BASE_URL in GitHub settings.")
            for number in (1, 2):
                check_public_image(image_url(day, number))
            announce(f"Instagram access and day {day:02} images checked. Nothing was published.")
        else:
            announce("Instagram access checked. All carousels are complete. Nothing was published.")
        return

    if not MEDIA_BASE_URL:
        raise RuntimeError("Set MEDIA_BASE_URL in GitHub settings.")
    posts = json.loads(MANIFEST.read_text(encoding="utf-8"))
    if state.get("last_published_date") == today:
        announce(f"Carousel already posted on {today} (Chișinău). Nothing to do.")
        return
    if int(state["next_day"]) > len(posts):
        announce("All carousels have been posted. Nothing to do.")
        return
    if state.get("token_refreshed_at"):
        token_age = (date.fromisoformat(today) - date.fromisoformat(state["token_refreshed_at"])).days
        if token_age >= 30:
            TOKEN = refresh_token(TOKEN)
            store_token(TOKEN, original_token)
            state["token_refreshed_at"] = today
            save_state(state)
            announce("Instagram access token refreshed securely.")
    else:
        state["token_refreshed_at"] = today
        save_state(state)
    day = int(state["next_day"])
    post = posts[day - 1]
    if post["day"] != day:
        raise RuntimeError("Post manifest is out of order")
    caption = post["caption"]
    if caption in recent_captions():
        announce(f"Day {day:02} is already visible on Instagram; recording it without reposting.")
        media_id = "already-present"
    else:
        media_id = publish_carousel(day, caption)
        announce(f"Published day {day:02} on Instagram: media ID {media_id}")
    state["next_day"] = day + 1
    state["last_published_date"] = today
    entry = {"day": day, "date": today, "media_id": media_id}
    state.setdefault("history", []).append(entry)
    save_state(state)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("check", "replace-token", "publish"), default="publish")
    args = parser.parse_args()
    try:
        main(args.mode)
    except (RuntimeError, KeyError, ValueError) as exc:
        announce(f"Publishing stopped: {exc}")
        sys.exit(1)
