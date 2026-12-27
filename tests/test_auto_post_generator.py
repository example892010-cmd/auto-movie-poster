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


def test_title_is_filename_only_and_episode_quality_audio_metadata_are_removed():
    metadata = detect_release_metadata([_file("[SA] Just Because - 01-03 - 720p English Sub.mkv")])
    assert metadata["title"] == "Just Because"
    assert metadata["quality"] == "720p"


def test_caption_prefix_removes_usernames_but_preserves_remaining_filename_text():
    filename = "[SA] Just Because - 01 - 720p English Sub @Uploader.mkv"
    metadata = detect_release_metadata([_file(filename)])
    assert render_caption(DEFAULT_CAPTION_TEMPLATE, metadata) == (
        "@ANIFLIXANIMETAMIL - [SA] Just Because - 01 - 720p English Sub"
    )
    assert clean_original_filename("@Uploader Naruto S01E01.mkv") == "Naruto S01E01"


def test_new_workflow_replaces_only_four_placeholders_and_keeps_literal_quality_list():
    metadata = detect_release_metadata([_file("[SA] Just Because - 01-03 - 720p English Sub.mkv")])
    metadata.update(audio="Tamil Esub", episode="01 - 05")
    url = "https://t.me/example_bot?start=batch_abc_123"
    rendered = render_post(DEFAULT_POST_TEMPLATE, metadata, url)
    assert "Title : Just Because" in rendered
    assert "Audio : Tamil Esub" in rendered
    assert "Download Episodes 01 - 05" in rendered
    assert "Quality : [480p, 720p, 1080p]" in rendered
    assert f"[{url}]({url})" in rendered
    assert "01-03" not in rendered.split("Title : ", 1)[1].split("\n", 1)[0]


def test_episode_value_is_inserted_exactly_everywhere_placeholder_appears():
    metadata = {"title": "Series", "audio": "Japanese", "episode": "01 - 05"}
    rendered = render_post(
        "{title}\n{audio}\n{episode} / {episode}\n{batch_link}",
        metadata,
        "https://t.me/example?start=abc",
    )
    assert "01 - 05 / 01 - 05" in rendered


def test_old_episode_placeholders_are_migrated_to_single_episode_placeholder():
    metadata = {"title": "Example", "audio": "Japanese", "episode": "01-12"}
    rendered = render_post(
        "{title} | {audio} | {start_episode} to {end_episode} | {batch_link}",
        metadata,
        "https://t.me/example?start=abc",
    )
    assert "Example | Japanese | 01-12 to 01-12" in rendered
    assert "{start_episode}" not in rendered
    assert "{end_episode}" not in rendered


def test_unknown_template_text_and_line_breaks_are_preserved():
    metadata = {"title": "Movie", "audio": "Hindi", "episode": "01"}
    template = "Title : {title}\n\nQuality : [480p, 720p, 1080p]\n\nCustom text stays"
    assert render_post(template, metadata, "https://t.me/example") == template.replace("{title}", "Movie")


def test_html_post_bolds_everything_and_keeps_batch_link_clickable():
    metadata = {"title": "Movie", "audio": "Tamil", "episode": "01 - 05"}
    url = "https://t.me/channel_name/123?start=batch_id_01"
    html = render_post_html("{title}\n{audio}\n{episode}\n{batch_link}", metadata, url)
    assert html.startswith("<b>") and html.endswith("</b>")
    assert f'<a href="{url}">{url}</a>' in html


def test_default_template_has_only_requested_placeholders():
    for token in ("{title}", "{audio}", "{episode}", "{batch_link}"):
        assert token in DEFAULT_POST_TEMPLATE
    assert "{start_episode}" not in DEFAULT_POST_TEMPLATE
    assert "{end_episode}" not in DEFAULT_POST_TEMPLATE
