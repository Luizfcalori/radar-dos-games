#!/usr/bin/env python3
"""Update only existing Silver Palace Short descriptions; preserve schedule and video IDs."""
import json
import os
import re
import sys
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build

SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
]
EXPECTED_CHANNEL_ID = "UCSZJZE-E10SVdx42wrDeWhw"
EXPECTED_CHANNEL_TITLE = "Radar dos Games"

def make_service():
    required = ["YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN"]
    missing = [key for key in required if not os.getenv(key)]
    if missing:
        raise RuntimeError("Missing OAuth secrets: " + ", ".join(missing))
    credentials = Credentials(
        None,
        refresh_token=os.environ["YT_REFRESH_TOKEN"],
        token_uri="https://oauth2.googleapis.com/token",
        client_id=os.environ["YT_CLIENT_ID"],
        client_secret=os.environ["YT_CLIENT_SECRET"],
        scopes=SCOPES,
    )
    return build("youtube", "v3", credentials=credentials)

def hashtag_list(description):
    return re.findall(r"#[\wÀ-ÿ]+", description, flags=re.UNICODE)

def main(path):
    config = json.loads(open(path, encoding="utf-8").read())
    yt = make_service()
    channel = yt.channels().list(part="id,snippet", mine=True).execute().get("items", [])
    if len(channel) != 1:
        raise RuntimeError("OAuth must resolve to exactly one YouTube channel.")
    actual = channel[0]
    if actual.get("id") != EXPECTED_CHANNEL_ID or actual.get("snippet", {}).get("title", "").strip() != EXPECTED_CHANNEL_TITLE:
        raise RuntimeError(f"Wrong channel: {actual.get('snippet', {}).get('title')} ({actual.get('id')})")

    results = []
    for item in config["videos"]:
        video_id = item["id"]
        expected_publish_at = item["publishAt"]
        description = item["description"]
        tags = hashtag_list(description)
        if len(tags) != 5:
            raise RuntimeError(f"{video_id}: expected exactly 5 hashtags, got {len(tags)}: {tags}")
        if any(tag.casefold() in {"#shorts", "#radardosgames"} for tag in tags):
            raise RuntimeError(f"{video_id}: forbidden hashtag found: {tags}")

        before_items = yt.videos().list(part="snippet,status", id=video_id).execute().get("items", [])
        if len(before_items) != 1:
            raise RuntimeError(f"{video_id}: video not found or not accessible.")
        before = before_items[0]
        before_status = before.get("status", {})
        if before_status.get("privacyStatus") != "private":
            raise RuntimeError(f"{video_id}: expected private before metadata update; got {before_status.get('privacyStatus')}")
        if before_status.get("publishAt") != expected_publish_at:
            raise RuntimeError(f"{video_id}: publishAt mismatch before update: {before_status.get('publishAt')}")

        old_snippet = before["snippet"]
        new_snippet = {
            "title": old_snippet["title"],
            "description": description,
            "categoryId": old_snippet.get("categoryId", "20"),
        }
        for key in ("tags", "defaultLanguage", "defaultAudioLanguage"):
            if key in old_snippet:
                new_snippet[key] = old_snippet[key]

        yt.videos().update(
            part="snippet",
            body={"id": video_id, "snippet": new_snippet},
        ).execute()

        after_items = yt.videos().list(part="snippet,status", id=video_id).execute().get("items", [])
        if len(after_items) != 1:
            raise RuntimeError(f"{video_id}: video disappeared after update.")
        after = after_items[0]
        after_status = after.get("status", {})
        after_description = after.get("snippet", {}).get("description", "")
        if after_description != description:
            raise RuntimeError(f"{video_id}: description verification failed.")
        if after_status.get("privacyStatus") != "private" or after_status.get("publishAt") != expected_publish_at:
            raise RuntimeError(f"{video_id}: schedule/privacy changed unexpectedly: {after_status}")

        results.append({
            "id": video_id,
            "title": after["snippet"]["title"],
            "hashtags": tags,
            "privacyStatus": after_status.get("privacyStatus"),
            "publishAt": after_status.get("publishAt"),
            "metadata_only": True,
            "reuploaded": False,
        })
        print(json.dumps(results[-1], ensure_ascii=False))
    print(json.dumps({"status": "SUCCESS", "updated": len(results), "results": results}, ensure_ascii=False, indent=2))

if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Usage: youtube_metadata_update.py <config.json>")
    main(sys.argv[1])
