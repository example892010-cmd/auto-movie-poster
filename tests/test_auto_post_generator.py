from types import SimpleNamespace

from helper.post_generator import (
    DEFAULT_CAPTION_TEMPLATE,
    DEFAULT_POST_TEMPLATE,
    detect_release_metadata,
    render_caption,
    render_post,
)


def _file(name):
    return SimpleNamespace(
        document=SimpleNamespace(file_name=name),
        video=None, audio=None, animation=None, photo=None,
        caption=None, text=None,
    )


def test_detect_anime_episode_metadata_and_caption():
    metadata = detect_release_metadata([
        _file("A Wild Last Boss Appeared S02 EP11 [Tamil] [1080p].mkv")
    ])
    assert metadata["title"] == "A Wild Last Boss Appeared"
    assert metadata["season_episode"] == "S02 E11"
    assert metadata["season_number"] == "02"
    assert metadata["type"] == "Episodes"
    assert metadata["quality"] == "1080p"
    caption = render_caption(DEFAULT_CAPTION_TEMPLATE, metadata)
    assert "A Wild Last Boss Appeared" in caption
    assert "S02 E11" in caption
    assert "Tamil" in caption
    assert "1080p" in caption


def test_detect_movie_year_languages_and_subtitle():
    metadata = detect_release_metadata([
        _file("The Avengers (2012) [Tamil + Telugu + Hindi] ESub 1080p.mkv")
    ])
    assert metadata["title"] == "The Avengers"
    assert metadata["year"] == "2012"
    assert metadata["type"] == "Movie"
    assert metadata["language"] == "Tamil + Telugu + Hindi"
    assert metadata["subtitle"] == "ESub"


def test_post_template_replaces_known_tokens_and_keeps_literal_brackets():
    metadata = detect_release_metadata([_file("Solo Leveling S02 EP11 1080p Tamil.mkv")])
    template = "Title: [Title]\nQuality: [Quality]\nAvailable: [480p, 720p, 1080p]\n[Download]({batch_link})"
    rendered = render_post(template, metadata, "https://t.me/example?start=batch_x")
    assert "Title: Solo Leveling" in rendered
    assert "Quality: 1080p" in rendered
    assert "[480p, 720p, 1080p]" in rendered
    assert rendered.count("https://t.me/example?start=batch_x") == 1


def test_default_post_contains_one_clickable_batch_link():
    metadata = detect_release_metadata([_file("Movie (2024) 720p Hindi.mkv")])
    rendered = render_post(DEFAULT_POST_TEMPLATE, metadata, "https://t.me/example?start=abc")
    assert rendered.count("https://t.me/example?start=abc") == 1
    assert "[Download](https://t.me/example?start=abc)" in rendered
