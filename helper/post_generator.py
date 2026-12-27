"""Filename-aware caption and Telegram post generation for ANIFLIX.

Captions are prefix-only: the original filename text is retained, uploader
@usernames are removed wherever they occur, and the media file itself is never
renamed. Release metadata is detected separately for post text generation.
"""
from __future__ import annotations

import html
import os
import re
from typing import Any, Iterable

from helper.anime_metadata import get_auto_batch_qualities
from helper.auto_detect_settings import normalize_auto_detect_settings

BRAND_PREFIX = "@ANIFLIXANIMETAMIL - "
DEFAULT_CAPTION_TEMPLATE = BRAND_PREFIX + "{original_name}"

# Keep the quality list as literal template text, as requested. Only [Title]
# and [Audio] are placeholders here; [480p, 720p, 1080p] is intentionally static.
DEFAULT_POST_TEMPLATE = (
    "Title : [Title]\n\n"
    "Quality : [480p, 720p, 1080p]\n\n"
    "Audio : [Audio]\n\n"
    "┏━♡━━━♡━━━━━♡━┓\n"
    "🌟 [Action Text] [Item Type] [Episode Range] 🌟\n"
    "┗━♡━━━♡━━━━━━♡━━\n"
    "┏━♡━━━♡━━━━♡━┓\n"
    "☞🌟How To Open & Download🌟\n"
    "┗━♡━━━♡━━━━━━♡━━\n\n"
    "📥 Download Link : [Generated Batch Link]"
)

LANGUAGES = (
    "Tamil", "Telugu", "Hindi", "English", "Japanese", "Korean",
    "Chinese", "Malayalam", "Kannada", "Arabic", "Spanish", "French",
)

# Telegram usernames are 5-32 characters and begin with a letter. The regex is
# intentionally applied globally so tags at the beginning, middle, or end are
# all removed without deleting the text that follows them.
USERNAME_RE = re.compile(r"@[A-Za-z][A-Za-z0-9_]{4,31}(?![A-Za-z0-9_])")
EXTENSION_RE = re.compile(r"\.[A-Za-z0-9]{1,8}$")


def _get_filename(message: Any) -> str:
    if isinstance(message, str):
        return message.strip()
    for field in ("document", "video", "audio", "animation"):
        media = getattr(message, field, None)
        name = getattr(media, "file_name", None) if media else None
        if name:
            return str(name).strip()
    # Photos usually have no filename; fall back to a caption/text if present.
    return str(getattr(message, "caption", None) or getattr(message, "text", None) or "").strip()


def clean_original_filename(value: str) -> str:
    """Remove uploader handles without rewriting the remaining filename text."""
    name = os.path.basename(str(value or "").strip())
    name = EXTENSION_RE.sub("", name)
    # Work right-to-left so multiple handles can be removed safely. Consume only
    # the whitespace/separator immediately attached to each removed handle;
    # preserve all unrelated spacing, punctuation, and words verbatim.
    for match in reversed(list(USERNAME_RE.finditer(name))):
        left, right = match.span()
        left_ws = left
        while left_ws > 0 and name[left_ws - 1].isspace():
            left_ws -= 1
        left_edge = left_ws
        if left_edge > 0 and name[left_edge - 1] in "-–—_:.":
            left_edge -= 1
            while left_edge > 0 and name[left_edge - 1].isspace():
                left_edge -= 1

        if not name[:left_edge].strip():
            # A leading username may be followed by a visual separator.
            right_ws = right
            while right_ws < len(name) and name[right_ws].isspace():
                right_ws += 1
            if right_ws < len(name) and name[right_ws] in "-–—_:":
                right_ws += 1
                while right_ws < len(name) and name[right_ws].isspace():
                    right_ws += 1
            name = name[:left_edge] + name[right_ws:]
        else:
            name = name[:left_edge] + name[right:]
    return name.strip()


def _candidate_values(message: Any) -> list[str]:
    if isinstance(message, str):
        return [message.strip()] if message.strip() else []
    values: list[str] = []
    filename = _get_filename(message)
    if filename:
        values.append(filename)
    for field in ("caption", "text"):
        value = getattr(message, field, None)
        if value:
            values.append(str(value).strip())
    return list(dict.fromkeys(value for value in values if value))


def _season_and_episode_tokens(filename: str) -> tuple[int | None, list[int], str, bool]:
    """Detect S01/S02 and EP01/Ep01/E01/standalone 01-style markers."""
    text = EXTENSION_RE.sub("", os.path.basename(filename))
    text = USERNAME_RE.sub("", text)
    season_match = re.search(r"(?<![A-Za-z0-9])(?:S|Season\s*)0?(\d{1,2})(?!\d)", text, re.I)
    season = int(season_match.group(1)) if season_match else None

    episodes: list[int] = []
    display_marker = ""
    explicit_episode_spans: list[tuple[int, int]] = []

    combined_pattern = re.compile(
        r"(?<![A-Za-z0-9])S\s*0?(\d{1,2})\s*(?:EP|E)\s*0?(\d{1,4})(?!\d)", re.I
    )
    combined = combined_pattern.search(text)
    if combined:
        season = int(combined.group(1))
        episodes.append(int(combined.group(2)))
        display_marker = re.sub(r"\s+", "", combined.group(0)).upper()
        explicit_episode_spans.append(combined.span())

    # EP01 / Ep01 / ep05 and E01 are recognized even without a season.
    explicit_pattern = re.compile(r"(?<![A-Za-z0-9])(?:EP|E)\s*0?(\d{1,4})(?!\d)", re.I)
    for match in explicit_pattern.finditer(text):
        if any(start <= match.start() < end for start, end in explicit_episode_spans):
            continue
        episodes.append(int(match.group(1)))
        explicit_episode_spans.append(match.span())
        if not display_marker:
            display_marker = re.sub(r"\s+", "", match.group(0))

    # A separated bare number (01, 1, 05, etc.) is also an episode marker.
    # Decimal fragments, years, and resolution tokens such as 720p/1080p are
    # excluded. The caller explicitly wants a standalone count to mean episode.
    if not episodes:
        for match in re.finditer(r"(?<![A-Za-z0-9.])(\d{1,3})(?![A-Za-z0-9.])", text):
            number = int(match.group(1))
            if number in {144, 240, 360, 480, 540, 576, 720, 1080}:
                continue
            if not 0 <= number <= 999:
                continue
            # Do not treat the numeric part of a season token as an episode.
            before = text[max(0, match.start() - 2):match.start()]
            if re.search(r"S\s*$", before, re.I):
                continue
            # Exclude 19xx/20xx release years.
            if number >= 190 and re.match(r"(?:19|20)\d{2}$", match.group(1)):
                continue
            episodes.append(number)
            display_marker = match.group(1)
            break

    # If a season token exists without an episode token, keep the season as a
    # season release rather than misclassifying it as a movie.
    return season, sorted(set(episodes)), display_marker, bool(season_match)


def _clean_title(filename: str, season: int | None, episodes: list[int]) -> str:
    title = EXTENSION_RE.sub("", os.path.basename(filename))
    title = USERNAME_RE.sub("", title)
    # Remove known episode/season markers from the title's base component.
    title = re.sub(r"(?<![A-Za-z0-9])S\s*0?\d{1,2}\s*(?:EP|E)\s*0?\d{1,4}(?!\d)", " ", title, flags=re.I)
    title = re.sub(r"(?<![A-Za-z0-9])(?:EP|E)\s*0?\d{1,4}(?!\d)", " ", title, flags=re.I)
    if season is not None:
        title = re.sub(r"(?<![A-Za-z0-9])(?:S|Season\s*)0?\d{1,2}(?!\d)", " ", title, flags=re.I)
    if episodes:
        # Remove a separated episode number while retaining unrelated title text.
        title = re.sub(r"(?<![A-Za-z0-9.])\d{1,3}(?![A-Za-z0-9.])", " ", title, count=1)
    title = re.sub(r"\b(?:19|20)\d{2}\b", " ", title)
    title = re.sub(r"\b(?:144|240|360|480|540|576|720|1080|1440|2160)\s*p\b", " ", title, flags=re.I)
    title = re.sub(r"\b(?:Tamil|Telugu|Hindi|English|Japanese|Korean|Chinese|Malayalam|Kannada|Arabic|Spanish|French)\b", " ", title, flags=re.I)
    title = re.sub(r"\b(?:ESub|E-Sub|Sub|Subtitles?|Movie|WEB-DL|WEBRip|BluRay|HDRip|x264|x265|HEVC)\b", " ", title, flags=re.I)
    title = re.sub(r"\[[^]]*\]|\([^)]*\)|\{[^}]*\}", " ", title)
    title = re.sub(r"[_|]+", " ", title)
    title = re.sub(r"\s*[-–—:]+\s*", " - ", title)
    title = re.sub(r"(?:\s*-\s*){2,}", " - ", title)
    title = re.sub(r"\s+", " ", title).strip(" ._-–—:")
    return title or "ANIFLIX RELEASE"


def detect_release_metadata(messages: Iterable[Any], auto_settings: dict | None = None) -> dict[str, Any]:
    """Detect post metadata from original filenames, including standalone counts."""
    messages = list(messages or [])
    settings = normalize_auto_detect_settings(auto_settings)
    filenames = [_get_filename(message) for message in messages]
    filenames = [value for value in filenames if value]
    candidates = filenames or [value for message in messages for value in _candidate_values(message)]
    combined = "\n".join(candidates)

    episode_numbers: set[int] = set()
    seasons: set[int] = set()
    marker_for_title = ""
    has_season_token = False
    for filename in filenames:
        season, episodes, marker, saw_season = _season_and_episode_tokens(filename)
        if season is not None:
            seasons.add(season)
        episode_numbers.update(episodes)
        has_season_token = has_season_token or saw_season
        if not marker_for_title and marker:
            marker_for_title = marker

    quality_values = get_auto_batch_qualities(messages)
    qualities = quality_values or []
    years = re.findall(r"(?<!\d)(19\d{2}|20\d{2})(?!\d)", combined)
    languages = [language for language in LANGUAGES if re.search(rf"(?<![A-Za-z]){re.escape(language)}(?![A-Za-z])", combined, re.I)]
    if not languages:
        languages = ["Unknown"]

    if re.search(r"\bESub\b|\bE[- ]?Sub\b", combined, re.I):
        subtitle = "ESub"
        title_subtitle = "Sub"
    elif re.search(r"\b(?:Sub|Subtitles?)\b", combined, re.I):
        subtitle = "Sub"
        title_subtitle = "Sub"
    else:
        subtitle = ""
        title_subtitle = ""

    all_episodes = sorted(episode_numbers)
    all_seasons = sorted(seasons)
    year = years[0] if years else ""
    first_filename = filenames[0] if filenames else ""
    title_base = _clean_title(first_filename or candidates[0] if candidates else "", all_seasons[0] if all_seasons else None, all_episodes)
    if settings.get("manual_title"):
        title_base = str(settings["manual_title"]).strip() or title_base

    if len(all_episodes) > 1:
        if len(all_seasons) == 1:
            marker_for_title = f"S{all_seasons[0]:02d}E{all_episodes[0]:02d}-E{all_episodes[-1]:02d}"
        else:
            marker_for_title = f"{all_episodes[0]:02d}-{all_episodes[-1]:02d}"
    elif all_episodes and all_seasons and not marker_for_title:
        marker_for_title = f"S{all_seasons[0]:02d}E{all_episodes[0]:02d}"
    elif all_episodes and not marker_for_title:
        marker_for_title = f"{all_episodes[0]:02d}"
    elif not all_episodes and all_seasons and not marker_for_title:
        marker_for_title = f"S{all_seasons[0]:02d}"

    post_title_parts = [title_base]
    if marker_for_title:
        post_title_parts.append(marker_for_title)
    if title_subtitle:
        post_title_parts.append(title_subtitle)
    post_title = " - ".join(part for part in post_title_parts if part)

    if all_episodes:
        item_type = "Episode" if len(all_episodes) == 1 else "Episodes"
    elif all_seasons or has_season_token:
        item_type = "Season"
    else:
        item_type = "Movie"

    start_episode = all_episodes[0] if all_episodes else ""
    end_episode = all_episodes[-1] if all_episodes else ""
    season_number = ", ".join(f"{season:02d}" for season in all_seasons) if all_seasons else ""
    season_episode = ""
    if all_seasons:
        season_episode = f"S{all_seasons[0]:02d}"
        if start_episode != "":
            season_episode += f" E{int(start_episode):02d}"
            if end_episode != start_episode:
                season_episode += f"-E{int(end_episode):02d}"

    return {
        "title": title_base,
        "post_title": post_title,
        "year": year,
        "type": item_type,
        "item_type": item_type,
        "season_number": season_number,
        "season_episode": season_episode,
        "start_episode": start_episode,
        "end_episode": end_episode,
        "episode_marker": marker_for_title,
        "quality": ", ".join(qualities) if qualities else "Unknown",
        "language": " + ".join(languages),
        "audio": " + ".join(languages),
        "subtitle": subtitle,
        "original_name": clean_original_filename(first_filename),
        "episodes": {int(season): sorted(int(ep) for ep in all_episodes) for season in all_seasons},
        "file_count": len(messages),
    }


def render_caption(template: str | None, metadata: dict[str, Any]) -> str:
    """Fixed prefix-only caption; ignores legacy full-rewrite templates."""
    original = clean_original_filename(str(metadata.get("original_name") or metadata.get("filename") or ""))
    if not original:
        original = str(metadata.get("title") or "ANIFLIX RELEASE").strip()
    # The cleaner removes every uploader mention, including a duplicate brand,
    # so prefixing here always gives exactly one configured brand at the front.
    return (BRAND_PREFIX + original)[:1024]


def _format_episode(value: Any) -> str:
    if value in (None, ""):
        return ""
    try:
        return f"{int(value):02d}"
    except (TypeError, ValueError):
        return str(value)


def _template_values(metadata: dict[str, Any]) -> dict[str, str]:
    values = {
        key: str(value if value is not None else "")
        for key, value in metadata.items()
        if not isinstance(value, (dict, list))
    }
    values["title"] = str(metadata.get("post_title") or metadata.get("title") or "")
    values["episode"] = _format_episode(metadata.get("start_episode"))
    values["start_episode"] = _format_episode(metadata.get("start_episode"))
    values["end_episode"] = _format_episode(metadata.get("end_episode"))
    start_episode = metadata.get("start_episode")
    end_episode = metadata.get("end_episode")
    if start_episode not in (None, ""):
        start_text = _format_episode(start_episode)
        end_text = _format_episode(end_episode)
        values["episode_range"] = (
            start_text if start_text == end_text or not end_text
            else f"{start_text} ᴛᴏ {end_text}"
        )
    elif metadata.get("season_number"):
        values["episode_range"] = f"S{str(metadata['season_number']).zfill(2)}"
    else:
        values["episode_range"] = ""
    values["season_number"] = str(metadata.get("season_number") or "")
    values["type"] = str(metadata.get("type") or metadata.get("item_type") or "Movie")
    values["item_type"] = str(metadata.get("item_type") or metadata.get("type") or "Movie")
    values["action_text"] = "Download"
    values["how_to_open_download"] = "How To Open & Download"
    values["language"] = str(metadata.get("language") or "Unknown")
    values["audio"] = str(metadata.get("audio") or metadata.get("language") or "Unknown")
    values["quality"] = str(metadata.get("quality") or "Unknown")
    values["year"] = str(metadata.get("year") or "")
    values["subtitle"] = str(metadata.get("subtitle") or "")
    return values


def render_post(template: str, metadata: dict[str, Any], batch_url: str) -> str:
    """Render the post, keep unknown bracket literals, and link the batch URL."""
    values = _template_values(metadata)
    values["batch_link"] = str(batch_url)
    values["download_link"] = str(batch_url)
    rendered = str(template or DEFAULT_POST_TEMPLATE)

    for key, value in values.items():
        rendered = rendered.replace("{" + key + "}", value)

    link_placeholders = ("[Generated Batch Link]", "[Batch Link]", "[Download Link]")
    for placeholder in link_placeholders:
        if placeholder in rendered:
            rendered = rendered.replace(placeholder, f"[{batch_url}]({batch_url})")

    aliases = {
        "Title": "title", "Year": "year", "Quality": "quality", "Audio": "audio",
        "Start Episode": "start_episode", "End Episode": "end_episode",
        "Episode Range": "episode_range", "Season Number": "season_number", "Action Text": "action_text",
        "Item Type": "item_type", "How To Open & Download": "how_to_open_download",
    }
    for label, key in aliases.items():
        rendered = rendered.replace("[" + label + "]", values.get(key, ""))

    # Legacy [Download] is a clickable batch-link label.
    rendered = re.sub(r"\[Download\](?!\()", f"[Download]({batch_url})", rendered)

    has_episode = bool(metadata.get("start_episode") not in (None, ""))
    has_season = bool(metadata.get("season_number"))
    if not has_episode:
        rendered = re.sub(r"(?im)^\s*Episode\s*:\s*.*(?:\n|$)", "", rendered)
    if not has_season:
        rendered = re.sub(r"(?im)^\s*Season\s*:\s*.*(?:\n|$)", "", rendered)
    if not values.get("year"):
        rendered = re.sub(r"(?im)^\s*Year\s*:\s*.*(?:\n|$)", "", rendered)

    # Remove a dangling "to"/separator when only a start or end value exists.
    rendered = re.sub(r"\s+(?:ᴛᴏ|to)\s*(?=[🌟\n]|$)", " ", rendered, flags=re.I)
    rendered = re.sub(r"[ \t]{2,}", " ", rendered)
    rendered = re.sub(r"[ \t]+\n", "\n", rendered)
    rendered = re.sub(r"\n{3,}", "\n\n", rendered)
    return rendered.strip()


def _plain_segment_to_html(value: str) -> str:
    escaped = html.escape(value)
    # Existing Telegram entities are stored as simple Markdown markers. Since
    # the complete post is bold, remove bold markers while retaining their text.
    escaped = re.sub(r"\*\*(.*?)\*\*", r"\1", escaped, flags=re.S)
    escaped = re.sub(r"(?<!\*)\*(?!\s)(.*?)\*(?!\*)", r"\1", escaped, flags=re.S)
    escaped = re.sub(r"__(.*?)__", r"\1", escaped, flags=re.S)
    escaped = re.sub(r"(?<![A-Za-z0-9])_([^_\n]+)_(?![A-Za-z0-9])", r"\1", escaped)
    escaped = re.sub(r"`([^`]+)`", r"\1", escaped)
    return escaped


def render_post_html(template: str, metadata: dict[str, Any], batch_url: str) -> str:
    """Render the template as fully bold Telegram HTML with clickable links."""
    text = render_post(template, metadata, batch_url)
    link_pattern = re.compile(r"\[([^\]]+)\]\((https?://[^)\s]+)\)")
    output: list[str] = []
    cursor = 0
    for match in link_pattern.finditer(text):
        output.append(_plain_segment_to_html(text[cursor:match.start()]))
        label = html.escape(match.group(1))
        url = html.escape(match.group(2), quote=True)
        output.append(f'<a href="{url}">{label}</a>')
        cursor = match.end()
    output.append(_plain_segment_to_html(text[cursor:]))
    return "<b>" + "".join(output) + "</b>"


def telegram_entities_to_markdown(message: Any) -> str:
    """Preserve common Telegram text entities when an admin saves a template."""
    text = str(getattr(message, "text", None) or getattr(message, "caption", None) or "")
    entities = list(getattr(message, "entities", None) or getattr(message, "caption_entities", None) or [])
    if not text or not entities:
        return text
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
    for start, end, replacement in sorted(replacements, reverse=True):
        text = text[:start] + replacement + text[end:]
    return text
