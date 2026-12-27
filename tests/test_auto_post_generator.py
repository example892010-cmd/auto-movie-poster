from types import SimpleNamespace

from helper.post_generator import (
    BRAND_PREFIX,
    DEFAULT_CAPTION_TEMPLATE,
    DEFAULT_POST_TEMPLATE,
    clean_original_filename,
    detect_release_metadata,
    render_caption,
    render_post,
    render_post_html,
)


def _file(name):
    return SimpleNamespace(
        document=SimpleNamespace(file_name=name),
        video=None, audio=None, animation=None, photo=None,
        caption=None, text=None,
    )


def test_user_example_detects_standalone_episode_and_builds_expected_post_title():
    source = "[SA] Just Because - 01 - 720p English Sub.mkv"
    metadata = detect_release_metadata([_file(source)])
    assert metadata["title"] == "Just Because"
    assert metadata["post_title"] == "Just Because - 01 - Sub"
    assert metadata["start_episode"] == 1
    assert metadata["end_episode"] == 1
    assert metadata["season_number"] == ""
    assert metadata["item_type"] == "Episode"
    assert metadata["quality"] == "720p"
    assert metadata["audio"] == "English"
    assert metadata["subtitle"] == "Sub"

    post = render_post(DEFAULT_POST_TEMPLATE, metadata, "https://t.me/TANJIROENCODERBOT?start=batch_bVY")
    assert "Title : Just Because - 01 - Sub" in post
    assert "🌟 Download Episode 01 🌟" in post
    assert "Quality : [480p, 720p, 1080p]" in post
    assert "Audio : English" in post
    assert "https://t.me/TANJIROENCODERBOT?start=batch_bVY" in post


def test_episode_marker_variants_ep_ep_lowercase_and_e():
    for filename, expected in (
        ("Example EP01 720p.mkv", 1),
        ("Example Ep01 720p.mkv", 1),
        ("Example ep05 720p.mkv", 5),
        ("Example E01 720p.mkv", 1),
    ):
        metadata = detect_release_metadata([_file(filename)])
        assert metadata["start_episode"] == expected, filename
        assert metadata["item_type"] == "Episode", filename


def test_season_markers_and_combined_season_episode_formats():
    cases = (
        ("Show S01 EP05.mkv", "01", 5),
        ("Show S02E11.mkv", "02", 11),
        ("Show S03.mkv", "03", ""),
    )
    for filename, season, episode in cases:
        metadata = detect_release_metadata([_file(filename)])
        assert metadata["season_number"] == season, filename
        assert metadata["start_episode"] == episode, filename
        assert metadata["item_type"] == ("Season" if episode == "" else "Episode")


def test_standalone_episode_number_does_not_mistake_quality_for_episode():
    metadata = detect_release_metadata([_file("My Anime - 05 - 1080p English.mkv")])
    assert metadata["start_episode"] == 5
    assert metadata["quality"] == "1080p"
    assert metadata["item_type"] == "Episode"


def test_caption_is_prefix_only_and_removes_usernames_at_start_middle_and_end():
    samples = (
        ("@Uploader Naruto S01E01.mkv", "Naruto S01E01"),
        ("Naruto @Uploader S01E01.mkv", "Naruto S01E01"),
        ("Naruto S01E01 @Uploader.mkv", "Naruto S01E01"),
        ("Naruto - @Uploader - S01E01.mkv", "Naruto - S01E01"),
        ("@ANIFLIXANIMETAMIL - Naruto S01E01.mkv", "Naruto S01E01"),
        ("Naruto@Uploader S01E01.mkv", "Naruto S01E01"),
    )
    for filename, expected in samples:
        clean = clean_original_filename(filename)
        assert clean == expected, (filename, clean)
        metadata = detect_release_metadata([_file(filename)])
        caption = render_caption(DEFAULT_CAPTION_TEMPLATE, metadata)
        assert caption == BRAND_PREFIX + expected
        assert "@Uploader" not in caption


def test_caption_preserves_original_filename_text_and_only_drops_extension_and_usernames():
    filename = "[SA] Just Because - 01 - 720p English Sub @Uploader.mkv"
    metadata = detect_release_metadata([_file(filename)])
    caption = render_caption(DEFAULT_CAPTION_TEMPLATE, metadata)
    assert caption == "@ANIFLIXANIMETAMIL - [SA] Just Because - 01 - 720p English Sub"


def test_movie_has_no_episode_or_season_and_keeps_year_separate():
    metadata = detect_release_metadata([_file("The Avengers (2012) 1080p Hindi.mkv")])
    assert metadata["title"] == "The Avengers"
    assert metadata["year"] == "2012"
    assert metadata["item_type"] == "Movie"
    assert metadata["start_episode"] == ""
    assert metadata["season_number"] == ""
    template = "Title : [Title]\n\nYear : [Year]\n\nEpisode : [Start Episode]\nSeason : [Season Number]\n🌟 [Action Text] [Item Type] [Start Episode] 🌟"
    rendered = render_post(template, metadata, "https://t.me/example?start=abc")
    assert "Episode :" not in rendered
    assert "Season :" not in rendered
    assert "Download Movie" in rendered


def test_literal_quality_choices_are_preserved_and_generated_link_is_clickable_html():
    metadata = detect_release_metadata([_file("Solo Leveling S02 EP11 1080p Tamil.mkv")])
    template = "Title: [Title]\nQuality: [480p, 720p, 1080p]\nAudio: [Audio]\n📥 Download Link : [Generated Batch Link]"
    url = "https://t.me/TANJIROENCODERBOT?start=batch_abc_123"
    rendered = render_post(template, metadata, url)
    assert "[480p, 720p, 1080p]" in rendered
    assert "Audio: Tamil" in rendered
    html = render_post_html(template, metadata, url)
    assert html.startswith("<b>") and html.endswith("</b>")
    assert f'<a href="{url}">{url}</a>' in html
    assert "[Generated Batch Link]" not in html


def test_html_post_keeps_embedded_link_url_with_underscores_and_bolds_all_text():
    metadata = detect_release_metadata([_file("Movie (2024) 720p Hindi.mkv")])
    template = "Title : [Title]\n<a placeholder> [How To Open & Download]\n[Batch Link]"
    url = "https://t.me/channel_name/123?start=batch_id_01"
    result = render_post_html(template, metadata, url)
    assert result.startswith("<b>") and result.endswith("</b>")
    assert f'href="{url}"' in result
    assert "How To Open &amp; Download" in result


def test_batch_metadata_handles_thirteen_files_and_range():
    files = [_file(f"Series S01E{i:02d} [Tamil] 720p.mkv") for i in range(1, 14)]
    metadata = detect_release_metadata(files)
    assert metadata["file_count"] == 13
    assert metadata["start_episode"] == 1
    assert metadata["end_episode"] == 13
    assert metadata["season_number"] == "01"
    assert metadata["post_title"] == "Series - S01E01-E13"
    assert metadata["item_type"] == "Episodes"
    rendered = render_post(DEFAULT_POST_TEMPLATE, metadata, "https://t.me/example?start=batch_abc")
    assert "🌟 Download Episodes 01 ᴛᴏ 13 🌟" in rendered


def test_default_post_uses_episode_label_for_single_and_season_label_without_episode():
    single = detect_release_metadata([_file("Show EP01 720p.mkv")])
    single_post = render_post(DEFAULT_POST_TEMPLATE, single, "https://t.me/example?start=one")
    assert "🌟 Download Episode 01 🌟" in single_post

    season = detect_release_metadata([_file("Show S02 720p.mkv")])
    season_post = render_post(DEFAULT_POST_TEMPLATE, season, "https://t.me/example?start=season")
    assert "🌟 Download Season S02 🌟" in season_post
