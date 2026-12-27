"""Metadata detection and template rendering for ANIFLIX auto captions/posts.

This module intentionally edits only Telegram message captions; it never renames
media files or downloads/re-uploads media.
"""
from __future__ import annotations

import re
from typing import Any, Iterable

from helper.anime_metadata import detect_auto_batch_metadata, get_auto_batch_qualities
from helper.auto_detect_settings import normalize_auto_detect_settings

DEFAULT_CAPTION_TEMPLATE = (
    "@ANIFLIXANIMETAMIL - {title} ({year}) {season_episode} {type} "
    "[{language}] {subtitle} [{quality}]"
)

DEFAULT_POST_TEMPLATE = (
    "Title : {title}\n\n"
    "Year : {year}\n\n"
    "Quality : {quality}\n\n"
    "Audio : {audio}\n\n"
    "Episode : {start_episode} : {end_episode}\n\n"
    "Season : {season_number}\n\n"
    "┏━♡━━━♡━━━━━♡━┓\n"
    "🌟 [Download]({batch_link}) {start_episode} ᴛᴏ {end_episode} {item_type}🌟\n"
    "┗━♡━━━♡━━━━━━♡━━┛\n\n"
    "┏━♡━━━♡━━━━♡━┓\n"
    "☞🌟How To Open & Download🌟\n"
    "┗━♡━━━♡━━━━━━♡━━┛"
)

LANGUAGES = (
    "Tamil", "Telugu", "Hindi", "English", "Japanese", "Korean",
    "Chinese", "Malayalam", "Kannada", "Arabic", "Spanish", "French",
)


def _values(message: Any) -> list[str]:
    if isinstance(message, str):
        return [message]
    values: list[str] = []
    for field in ("document", "video", "audio", "animation", "photo"):
        media = getattr(message, field, None)
        filename = getattr(media, "file_name", None) if media else None
        if filename:
            values.append(str(filename))
    for field in ("caption", "text"):
        value = getattr(message, field, None)
        if value:
            values.append(str(value))
    return list(dict.fromkeys(item.strip() for item in values if item and item.strip()))


def _clean_title(value: str) -> str:
    title = re.sub(r"\.[A-Za-z0-9]{2,5}$", "", str(value or ""))
    # Uploader/channel tags may appear at the end of a filename as well as
    # at the beginning (for example ``... @Toonworld4all_Tamil``). Remove
    # the tag and any trailing channel-label text so it never leaks into the
    # release title. The configured caption template supplies our own brand.
    title = re.sub(r"\s*@[_A-Za-z0-9][A-Za-z0-9_]{1,}.*$", "", title)
    title = re.sub(r"^\s*@[_A-Za-z0-9][A-Za-z0-9_]{1,}\s*(?:[-–—:]+\s*)?", "", title)
    title = re.sub(r"\bS\s*\d{1,2}\s*(?:EP?|E)\s*\d{1,4}\b", " ", title, flags=re.I)
    title = re.sub(r"\bSeason\s*\d{1,2}\s*Episode\s*\d{1,4}\b", " ", title, flags=re.I)
    title = re.sub(r"\b\d{1,2}x\d{1,4}\b", " ", title, flags=re.I)
    title = re.sub(r"\b(144|240|360|480|540|576|720|1080|1440|2160)\s*p\b", " ", title, flags=re.I)
    title = re.sub(r"\[[^]]*\]|\([^)]*\)|\{[^}]*\}", " ", title)
    title = re.sub(r"\b(?:Tamil|Telugu|Hindi|English|Japanese|Korean|Chinese|Malayalam|Kannada|ESub|E-Sub|Movie|WEB-DL|BluRay|HDRip)\b", " ", title, flags=re.I)
    title = re.sub(r"[_|]+", " ", title)
    title = re.sub(r"\s*[-–—:]+\s*$", "", title)
    return re.sub(r"\s+", " ", title).strip(" ._-–—:") or "ANIFLIX RELEASE"


def detect_release_metadata(messages: Iterable[Any], auto_settings: dict | None = None) -> dict[str, Any]:
    """Detect movie/series details from the upload filenames and captions."""
    messages = list(messages or [])
    settings = normalize_auto_detect_settings(auto_settings)
    detected_title, episodes = detect_auto_batch_metadata(messages, settings)
    qualities = get_auto_batch_qualities(messages)
    candidates = [value for msg in messages for value in _values(msg)]
    combined = "\n".join(candidates)

    years = re.findall(r"(?<!\d)(19\d{2}|20\d{2})(?!\d)", combined)
    year = years[0] if years else ""
    languages = []
    for language in LANGUAGES:
        if re.search(rf"(?<![A-Za-z]){re.escape(language)}(?![A-Za-z])", combined, re.I):
            languages.append(language)
    if not languages:
        languages = ["Unknown"]

    subtitle = "ESub" if re.search(r"\b(?:e[- ]?sub|eng(?:lish)?[- ]?sub|subtitles?)\b", combined, re.I) else ""
    seasons = sorted(int(item) for item in episodes)
    all_eps = sorted({int(ep) for values in episodes.values() for ep in values})
    is_series = bool(episodes)
    # If the files carry an episode marker but the configured detector did not
    # recognize it, avoid incorrectly classifying them as a movie.
    has_episode_marker = bool(re.search(r"\b(?:S\s*\d{1,2}\s*(?:EP?|E)\s*\d{1,4}|\d{1,2}x\d{1,4})\b", combined, re.I))
    item_type = "Episodes" if is_series or has_episode_marker else "Movie"

    title_source = ""
    for candidate in candidates:
        if re.search(r"\b(?:S\s*\d{1,2}\s*(?:EP?|E)\s*\d{1,4}|\d{1,2}x\d{1,4})\b", candidate, re.I):
            title_source = candidate
            break
    if not title_source:
        title_source = next((x for x in candidates if x), "")
    title = _clean_title(title_source) if title_source else (detected_title or "ANIFLIX RELEASE")
    if settings.get("manual_title"):
        title = str(settings["manual_title"]).strip()

    season_number = ", ".join(f"{season:02d}" for season in seasons) if seasons else ""
    start_episode = all_eps[0] if all_eps else ""
    end_episode = all_eps[-1] if all_eps else ""
    season_episode = ""
    if season_number != "":
        season_episode = f"S{int(seasons[0]):02d}"
        if start_episode != "":
            season_episode += f" E{int(start_episode):02d}"
            if end_episode != start_episode:
                season_episode += f"-E{int(end_episode):02d}"
    return {
        "title": title,
        "year": year,
        "type": item_type,
        "item_type": item_type,
        "season_number": season_number,
        "season_episode": season_episode,
        "start_episode": start_episode,
        "end_episode": end_episode,
        "quality": ", ".join(qualities) if qualities else "Unknown",
        "language": " + ".join(languages),
        "audio": " + ".join(languages),
        "subtitle": subtitle,
        "episodes": {int(k): sorted(int(v) for v in vals) for k, vals in episodes.items()},
        "file_count": len(messages),
    }


def _caption_values(metadata: dict[str, Any]) -> dict[str, str]:
    result = {key: str(value if value is not None else "") for key, value in metadata.items() if not isinstance(value, (dict, list))}
    result.setdefault("season_episode", "")
    result.setdefault("episode", result.get("start_episode", ""))
    if result.get("start_episode") and result.get("end_episode") and result.get("start_episode") != result.get("end_episode"):
        result["episode"] = str(result["start_episode"]) + "-" + str(result["end_episode"])
    result.setdefault("type", result.get("item_type", ""))
    result.setdefault("item_type", result.get("type", ""))
    result.setdefault("subtitle", "")
    result.setdefault("language", "Unknown")
    result.setdefault("quality", "Unknown")
    result.setdefault("year", "")
    result.setdefault("season_number", "")
    return result


def render_caption(template: str, metadata: dict[str, Any]) -> str:
    values = _caption_values(metadata)
    rendered = str(template or DEFAULT_CAPTION_TEMPLATE)
    for key, value in values.items():
        rendered = rendered.replace("{" + key + "}", value)
    rendered = re.sub(r"\[\s*\]", "", rendered)
    rendered = re.sub(r"\(\s*\)", "", rendered)
    rendered = re.sub(r"\s{2,}", " ", rendered).strip()
    return rendered[:1024]


def render_post(template: str, metadata: dict[str, Any], batch_url: str) -> str:
    """Render a post, removing episode-only lines for movies and keeping
    fixed bracketed text (such as ``[480p, 720p, 1080p]``) unchanged."""
    values = _caption_values(metadata)
    values.update({
        "batch_link": str(batch_url),
        "download_link": str(batch_url),
        "action_text": "Download",
        "how_to_open_download": "How To Open & Download",
        "start_episode": str(metadata.get("start_episode", "") or ""),
        "end_episode": str(metadata.get("end_episode", "") or ""),
    })
    rendered = str(template or DEFAULT_POST_TEMPLATE)

    # Curly placeholders are the unambiguous, recommended form.
    for key, value in values.items():
        rendered = rendered.replace("{" + key + "}", value)

    # Square-bracket aliases used by the Admin Panel template editor.
    aliases = {
        "Title": "title", "Year": "year", "Quality": "quality", "Audio": "audio",
        "Start Episode": "start_episode", "End Episode": "end_episode",
        "Season Number": "season_number", "Action Text": "action_text",
        "Item Type": "item_type", "How To Open & Download": "how_to_open_download",
        "Batch Link": "batch_link", "Download Link": "download_link",
    }

    is_movie = str(metadata.get("item_type") or metadata.get("type") or "").lower() == "movie"
    if is_movie:
        # Remove complete episode/season metadata lines when they do not apply.
        rendered = re.sub(
            r"(?im)^\s*(?:Episode|Season)\s*:\s*.*(?:\[(?:Start Episode|End Episode|Season Number)\]|\{(?:start_episode|end_episode|season_number)\}).*\n?",
            "", rendered,
        )
        # The common action phrase should read ``Download Movie``, not
        # ``Download ᴛᴏ Movie`` when no episode range exists.
        rendered = re.sub(
            r"\[(?:Start Episode)\]\s*ᴛᴏ\s*\[(?:End Episode)\]\s*", "", rendered,
        )
        rendered = re.sub(
            r"\{start_episode\}\s*(?:ᴛᴏ|to)\s*\{end_episode\}\s*", "", rendered,
            flags=re.I,
        )

    for label, key in aliases.items():
        rendered = rendered.replace("[" + label + "]", values.get(key, ""))

    # A standalone [Download] token is an explicit clickable batch-link label.
    rendered = re.sub(r"\[Download\](?!\()", f"[Download]({batch_url})", rendered)

    # Do not leave empty metadata rows such as ``Episode : :`` or ``Season :``.
    # Also omit a Year row when no year was detected; other fixed template text
    # and unknown bracketed literals are intentionally preserved.
    for label, key in (("Episode", "start_episode"), ("Season", "season_number"), ("Year", "year")):
        if not values.get(key):
            rendered = re.sub(rf"(?im)^\s*{label}\s*:\s*.*(?:\n|$)", "", rendered)

    # Tidy spacing created by omitted placeholders without flattening the art.
    rendered = re.sub(r"[ \t]{2,}", " ", rendered)
    rendered = re.sub(r"[ \t]+\n", "\n", rendered)
    rendered = re.sub(r"\n{3,}", "\n\n", rendered)
    return rendered.strip()


def telegram_entities_to_markdown(message: Any) -> str:
    """Preserve common Telegram text entities when an admin saves a template."""
    text = str(getattr(message, "text", None) or getattr(message, "caption", None) or "")
    entities = list(getattr(message, "entities", None) or getattr(message, "caption_entities", None) or [])
    if not text or not entities:
        return text
    # Telegram offsets are UTF-16 code units. Build a code-unit to Python-index map.
    offsets = {0: 0}
    units = 0
    for index, char in enumerate(text, 1):
        units += len(char.encode("utf-16-le")) // 2
        offsets[units] = index
    replacements = []
    for entity in entities:
        start_u = int(getattr(entity, "offset", 0))
        end_u = start_u + int(getattr(entity, "length", 0))
        if start_u not in offsets or end_u not in offsets:
            continue
        start, end = offsets[start_u], offsets[end_u]
        kind = str(getattr(entity, "type", "")).lower()
        url = getattr(entity, "url", None)
        if "text_link" in kind and url:
            replacements.append((start, end, f"[{text[start:end]}]({url})"))
        elif kind.endswith(".bold") or kind == "bold":
            replacements.append((start, end, f"**{text[start:end]}**"))
        elif kind.endswith(".italic") or kind == "italic":
            replacements.append((start, end, f"_{text[start:end]}_"))
        elif kind.endswith(".code") or kind == "code":
            replacements.append((start, end, f"`{text[start:end]}`"))
    # Apply from right to left so earlier offsets remain valid.
    for start, end, replacement in sorted(replacements, reverse=True):
        text = text[:start] + replacement + text[end:]
    return text
