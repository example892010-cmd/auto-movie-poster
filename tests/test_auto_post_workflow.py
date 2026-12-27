from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_private_auto_post_flow_is_poster_then_audio_then_episode():
    source = (ROOT / "bot.py").read_text(encoding="utf-8")
    poster = source.index('if step == "poster":')
    audio = source.index('if step == "audio":', poster)
    episode = source.index('if step == "episode":', audio)
    assert poster < audio < episode
    assert 'session["step"] = "audio"' in source[poster:audio]
    assert 'session["step"] = "episode"' in source[audio:episode]
    assert 'session["audio"] = message.text.strip()' in source[audio:episode]
    assert 'session["episode"] = message.text.strip()' in source[episode:]


def test_poster_message_reference_is_saved_and_reused_for_final_post():
    source = (ROOT / "bot.py").read_text(encoding="utf-8")
    assert 'session["poster_chat_id"]' in source
    assert 'session["poster_message_id"]' in source
    assert 'await client.get_messages(poster_chat_id, poster_message_id)' in source
    assert 'await poster.copy(' in source


def test_cancel_does_not_delete_saved_batch_or_archive_messages():
    source = (ROOT / "bot.py").read_text(encoding="utf-8")
    block = source[source.index('_restore_auto_post_session(user_id)'):source.index('yato_pending =')]
    assert 'AUTO_POST_SESSIONS.pop(user_id, None)' in block
    assert 'delete_messages' not in block
    assert 'delete_batch' not in block
