"""App settings: policy over environment over the person's choice over the built-in app ID."""

import json

import pytest

from fabric_desktop import app_settings
from fabric_desktop.auth import MICROSOFT_CLIENT_ID
from fabric_desktop.service import Service

APP = "11111111-2222-3333-4444-555555555555"
OTHER = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"


@pytest.fixture
def dirs(monkeypatch, tmp_path):
    monkeypatch.setenv("ProgramData", str(tmp_path / "pd"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "la"))
    monkeypatch.delenv("FABRIC_DESKTOP_CLIENT_ID", raising=False)
    monkeypatch.delenv("FABRIC_DESKTOP_BUILTIN_CLIENT_ID", raising=False)
    policy = tmp_path / "pd" / "FabricDesktop" / "policy.json"
    policy.parent.mkdir(parents=True)
    return policy


def test_defaults(dirs):
    s = app_settings.load()
    assert s["client_id"] == {"value": MICROSOFT_CLIENT_ID, "source": "default"}  # no app registration
    assert s["channel"] == {"value": "stable", "source": "default"}
    assert s["show_preview"]["value"] is True


def test_client_id_order(dirs, monkeypatch):
    monkeypatch.setenv("FABRIC_DESKTOP_BUILTIN_CLIENT_ID", APP)
    assert app_settings.load()["client_id"] == {"value": APP, "source": "built_in"}
    app_settings.save({"client_id": OTHER})
    assert app_settings.load()["client_id"] == {"value": OTHER, "source": "user"}
    monkeypatch.setenv("FABRIC_DESKTOP_CLIENT_ID", APP)
    assert app_settings.load()["client_id"]["source"] == "environment"
    dirs.write_text(json.dumps({"client_id": OTHER}))
    assert app_settings.load()["client_id"] == {"value": OTHER, "source": "policy"}


def test_policy_locks_a_setting(dirs):
    dirs.write_text(json.dumps({"channel": "preview", "support_url": "mailto:help@contoso.com"}))
    s = app_settings.load()
    assert s["channel"] == {"value": "preview", "source": "policy"}
    assert s["support_url"]["value"] == "mailto:help@contoso.com"
    with pytest.raises(ValueError, match="organization"):
        app_settings.save({"channel": "stable"})


def test_save_checks_values(dirs):
    with pytest.raises(ValueError, match="isn't an app"):
        app_settings.save({"client_id": "not-a-guid"})
    with pytest.raises(ValueError, match="channel"):
        app_settings.save({"channel": "nightly"})
    with pytest.raises(ValueError, match="can change"):
        app_settings.save({"support_url": "https://x"})
    assert app_settings.save({"channel": "preview", "show_preview": False})["show_preview"]["value"] is False
    assert app_settings.save({"client_id": ""})["client_id"]["source"] == "default"


def test_forge_animations_default_on_saved_and_lockable(dirs):
    assert app_settings.load()["forge_animations"] == {"value": True, "source": "default"}
    assert app_settings.save({"forge_animations": False})["forge_animations"] == {"value": False, "source": "user"}
    assert app_settings.load()["forge_animations"]["value"] is False  # kept for the next start
    dirs.write_text(json.dumps({"forge_animations": False}))
    assert app_settings.load()["forge_animations"]["source"] == "policy"
    with pytest.raises(ValueError, match="organization"):
        app_settings.save({"forge_animations": True})


def test_motion_level_defaults_to_subtle_saved_checked_and_lockable(dirs):
    assert app_settings.load()["motion_level"] == {"value": 1, "source": "default"}
    assert app_settings.save({"motion_level": 3})["motion_level"] == {"value": 3, "source": "user"}
    for bad in (4, -1, True, "2", 2.5):
        with pytest.raises(ValueError, match="motion_level"):
            app_settings.save({"motion_level": bad})
    assert app_settings.load()["motion_level"]["value"] == 3  # kept for the next start
    assert app_settings.save({"motion_wolf": False})["motion_wolf"] == {"value": False, "source": "user"}
    assert app_settings.load()["motion_follow_system"] == {"value": True, "source": "default"}
    assert app_settings.load()["motion_achievements"] == {"value": True, "source": "default"}
    assert app_settings.save({"motion_achievements": False})["motion_achievements"] == {"value": False, "source": "user"}
    assert app_settings.load()["motion_achievements"] == {"value": False, "source": "user"}  # a saved Off stays Off
    dirs.write_text(json.dumps({"motion_level": 0, "motion_sparks": False}))
    loaded = app_settings.load()
    assert loaded["motion_level"] == {"value": 0, "source": "policy"}
    assert loaded["motion_sparks"] == {"value": False, "source": "policy"}
    with pytest.raises(ValueError, match="organization"):
        app_settings.save({"motion_level": 2})
    dirs.write_text(json.dumps({"motion_level": 9}))
    assert app_settings.load()["motion_level"] == {"value": 3, "source": "user"}  # out of range: ignored
    assert "motion_level must be between 0 and 3. Ask IT to change motion_level in the policy file." in app_settings.policy_problems()


def test_layout_choices_default_to_help_on_request_and_take_only_their_choices(dirs):
    loaded = app_settings.load()
    assert [loaded[k] for k in ("ui_explanations", "ui_preview_marks", "ui_density")] == [
        {"value": "on_request", "source": "default"}, {"value": "tags", "source": "default"},
        {"value": "comfortable", "source": "default"}]
    saved = app_settings.save({"ui_explanations": "beside", "ui_preview_marks": "dots", "ui_density": "compact"})
    assert [saved[k]["value"] for k in ("ui_explanations", "ui_preview_marks", "ui_density")] == ["beside", "dots", "compact"]
    with pytest.raises(ValueError, match="beside, on_request"):
        app_settings.save({"ui_explanations": "hidden"})
    dirs.write_text(json.dumps({"ui_density": "tiny"}))
    assert ("ui_density must be one of comfortable, compact. Ask IT to change ui_density in the policy file."
            in app_settings.policy_problems())


def test_learn_mode_defaults_to_professional_and_a_policy_can_set_it(dirs):
    assert app_settings.load()["learn_mode"] == {"value": "professional", "source": "default"}
    assert app_settings.save({"learn_mode": "guided"})["learn_mode"]["value"] == "guided"
    with pytest.raises(ValueError, match="expert, professional, guided"):
        app_settings.save({"learn_mode": "loud"})
    dirs.write_text(json.dumps({"learn_mode": "expert"}))
    assert app_settings.load()["learn_mode"] == {"value": "expert", "source": "policy"}


@pytest.mark.parametrize("first, now", [("focus", "expert"), ("learning", "guided")])
def test_the_first_learn_mode_names_still_read_as_their_new_level(dirs, first, now):
    # Someone who chose Focus or Learning before the levels were renamed keeps their choice.
    app_settings.user_path().parent.mkdir(parents=True, exist_ok=True)
    app_settings.user_path().write_text(json.dumps({"learn_mode": first}), encoding="utf-8")
    assert app_settings.load()["learn_mode"] == {"value": now, "source": "user"}
    dirs.write_text(json.dumps({"learn_mode": first}))
    assert app_settings.load()["learn_mode"] == {"value": now, "source": "policy"}
    assert not [p for p in app_settings.policy_problems() if "learn_mode" in p]


def test_skipping_learns_first_use_question_stores_professional_so_it_isnt_asked_again(dirs):
    # learn.js asks only while the source is "default"; Skip saves the default value as the person's own.
    assert app_settings.save({"learn_mode": "professional"})["learn_mode"] == {"value": "professional", "source": "user"}
    assert app_settings.save({"learn_mode": None})["learn_mode"]["source"] == "default"


def test_forge_animations_off_still_means_motion_off(dirs):
    app_settings.save({"forge_animations": False})
    assert app_settings.load()["motion_level"] == {"value": 0, "source": "user"}
    app_settings.save({"motion_level": 1})  # a level chosen since wins
    assert app_settings.load()["motion_level"] == {"value": 1, "source": "user"}
    dirs.write_text(json.dumps({"forge_animations": False}))
    # An old policy file still locks motion off, whatever level the person chose.
    assert app_settings.load()["motion_level"] == {"value": 0, "source": "policy"}
    with pytest.raises(ValueError, match="organization"):
        app_settings.save({"motion_level": 2})
    dirs.write_text(json.dumps({"forge_animations": False, "motion_level": 1}))
    assert app_settings.load()["motion_level"] == {"value": 1, "source": "policy"}  # a policy level wins over its own old switch


def test_service_uses_the_current_app_id(dirs, tmp_path):
    svc = Service(root=tmp_path / "app")
    assert svc.auth.client_id == MICROSOFT_CLIENT_ID and svc.auth.microsoft
    svc.save_app_settings({"client_id": APP})
    assert svc.auth.client_id == APP
    svc.save_app_settings({"client_id": OTHER})
    assert svc.auth.client_id == OTHER  # a new ID means a new sign-in
    assert not svc.auth.microsoft
    assert svc.sign_out() == {"user": None}


def test_leaves_the_sidecars_own_settings_alone(dirs, tmp_path):
    own = tmp_path / "la" / "FabricDesktop" / "settings.json"
    own.parent.mkdir(parents=True)
    own.write_text(json.dumps({"project": "C:/metadata", "teams_webhook": "https://x"}))
    app_settings.save({"channel": "preview", "show_preview": False})
    assert json.loads(own.read_text()) == {"project": "C:/metadata", "teams_webhook": "https://x"}


def test_save_refuses_a_client_id_the_environment_overrides(dirs, monkeypatch):
    """UX-006: no "Saved" for a value that wouldn't apply; the file stays as it was."""
    app_settings.save({"channel": "preview"})
    before = app_settings.user_path().read_text(encoding="utf-8")
    monkeypatch.setenv("FABRIC_DESKTOP_CLIENT_ID", APP)
    for value in (OTHER, ""):
        with pytest.raises(ValueError, match="FABRIC_DESKTOP_CLIENT_ID environment variable sets client_id"):
            app_settings.save({"client_id": value})
    assert app_settings.user_path().read_text(encoding="utf-8") == before
    assert app_settings.load()["client_id"] == {"value": APP, "source": "environment"}
    assert app_settings.save({"channel": "stable"})["channel"]["value"] == "stable"  # other settings still save


def test_a_subject_level_defaults_to_same_and_a_policy_can_set_it(dirs):
    """GD-08: SQL and notebook guidance follow learn_mode until set; a level is a preference, so it
    can be set by the person or by policy like learn_mode."""
    for key in ("learn_mode_sql", "learn_mode_notebooks"):
        assert app_settings.load()[key] == {"value": "same", "source": "default"}
        assert app_settings.save({key: "expert"})[key]["value"] == "expert"
        with pytest.raises(ValueError):
            app_settings.save({key: "focus"})
    dirs.write_text(json.dumps({"learn_mode_sql": "guided"}))
    assert app_settings.load()["learn_mode_sql"] == {"value": "guided", "source": "policy"}


def test_editor_settings_default_to_the_editors_as_they_were_and_check_what_is_saved(dirs):
    loaded = app_settings.load()
    assert [loaded[k]["value"] for k in ("editor_word_wrap", "editor_font_size", "editor_keys", "editor_key_overrides")] == [
        "off", 0, "default", {}]
    saved = app_settings.save({"editor_word_wrap": "sql", "editor_font_size": 16, "editor_keys": "vim",
                               "editor_key_overrides": {"format": "Alt-Shift-g", "split_cell": "Mod-Shift--"}})
    assert saved["editor_font_size"]["value"] == 16 and saved["editor_key_overrides"]["value"]["format"] == "Alt-Shift-g"
    # A notebook's command mode takes a letter on its own, or two keys one after the other (D D).
    chord = app_settings.save({"editor_key_overrides": {"nb_insert_below": "n", "nb_delete": "Shift-q q"}})
    assert chord["editor_key_overrides"]["value"] == {"nb_insert_below": "n", "nb_delete": "Shift-q q"}
    for bad, says in [({"editor_word_wrap": "auto"}, "must be one of"), ({"editor_font_size": 9}, "10 to 24"),
                      ({"editor_font_size": True}, "10 to 24"), ({"editor_keys": "emacs"}, "must be one of"),
                      ({"editor_key_overrides": {"format": "<b>"}}, "isn't one"),
                      ({"editor_key_overrides": {"nb_delete": "d d d"}}, "isn't one"),
                      ({"editor_key_overrides": {"Format!": "F3"}}, "command name"),
                      ({"editor_key_overrides": ["F3"]}, "map of command to key")]:
        with pytest.raises(ValueError, match=says):
            app_settings.save(bad)
    cleared = app_settings.save({"editor_font_size": 0, "editor_key_overrides": {}})
    assert cleared["editor_font_size"] == {"value": 0, "source": "default"}
    assert cleared["editor_key_overrides"] == {"value": {}, "source": "default"}


def test_a_policy_with_a_bad_editor_setting_says_so(dirs):
    dirs.write_text(json.dumps({"editor_font_size": 40, "editor_key_overrides": {"format": "F3; rm"}}))
    problems = app_settings.policy_problems()
    assert any("editor_font_size must be 0" in p for p in problems)
    assert any(p.startswith("editor_key_overrides has a key for format") for p in problems)


def test_a_bad_editor_setting_from_policy_or_the_user_file_falls_through(dirs):
    dirs.write_text(json.dumps({"editor_font_size": 40, "editor_key_overrides": {"format": "F3; rm"}}))
    app_settings.user_path().parent.mkdir(parents=True, exist_ok=True)
    app_settings.user_path().write_text(json.dumps({"editor_font_size": 9, "editor_key_overrides": {"format": "F3\n"}}),
                                        encoding="utf-8")
    loaded = app_settings.load()
    assert loaded["editor_font_size"] == {"value": 0, "source": "default"}
    assert loaded["editor_key_overrides"] == {"value": {}, "source": "default"}
    app_settings.user_path().write_text(json.dumps({"editor_font_size": 18, "editor_key_overrides": {"format": "F3"}}),
                                        encoding="utf-8")
    loaded = app_settings.load()
    assert loaded["editor_font_size"] == {"value": 18, "source": "user"}
    assert loaded["editor_key_overrides"] == {"value": {"format": "F3"}, "source": "user"}


def test_an_editor_key_or_command_with_a_trailing_newline_is_refused(dirs):
    for bad in ({"format": "F3\n"}, {"format\n": "F3"}):
        with pytest.raises(ValueError):
            app_settings.save({"editor_key_overrides": bad})


def test_an_editor_key_over_64_characters_is_refused(dirs):
    long_key = "Ctrl-" * 12 + "Shift-f"  # 67 characters of repeated modifiers: the pattern alone would take it
    assert len(long_key) > 64
    with pytest.raises(ValueError, match="isn't one"):
        app_settings.save({"editor_key_overrides": {"format": long_key}})
    app_settings.save({"editor_key_overrides": {"format": "Mod-Alt-Shift-F12", "nb_delete": "q q"}})
    assert app_settings.load()["editor_key_overrides"]["value"] == {"format": "Mod-Alt-Shift-F12", "nb_delete": "q q"}
