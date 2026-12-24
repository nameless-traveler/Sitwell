import pytest

from sitwell.config import (
    Config,
    ConfigError,
    PostureConfig,
    default_config_path,
    load_config,
    to_toml,
)


@pytest.fixture(autouse=True)
def isolated_environment(monkeypatch, tmp_path):
    monkeypatch.delenv("SITWELL_CONFIG", raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))


def write(tmp_path, text, name="config.toml"):
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return path


def test_defaults_are_sane():
    posture = Config().posture
    assert posture.bad_seconds == 20.0
    assert posture.slouch_recover < posture.slouch_drop
    assert 1 < posture.close_recover < posture.close_ratio


def test_missing_default_file_means_defaults():
    assert load_config() == Config()


def test_default_path_follows_xdg_and_the_environment_override(monkeypatch, tmp_path):
    assert default_config_path() == tmp_path / "xdg" / "sitwell" / "config.toml"
    monkeypatch.setenv("SITWELL_CONFIG", str(tmp_path / "mine.toml"))
    assert default_config_path() == tmp_path / "mine.toml"


def test_a_named_file_that_does_not_exist_is_an_error(tmp_path):
    with pytest.raises(ConfigError, match="not found"):
        load_config(tmp_path / "nope.toml")


def test_environment_override_pointing_nowhere_is_an_error(monkeypatch, tmp_path):
    monkeypatch.setenv("SITWELL_CONFIG", str(tmp_path / "nope.toml"))
    with pytest.raises(ConfigError, match="not found"):
        load_config()


def test_values_from_the_file_override_defaults(tmp_path):
    path = write(tmp_path, "[posture]\nbad_seconds = 30\nclose_ratio = 1.3\n")
    config = load_config(path)
    assert config.posture.bad_seconds == 30.0
    assert config.posture.close_ratio == 1.3
    assert config.posture.slouch_drop == PostureConfig().slouch_drop


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("[other]\nx = 1\n", "unknown section"),
        ("[posture]\nbad_secs = 3\n", "unknown posture setting"),
        ('[posture]\nbad_seconds = "soon"\n', "must be a number"),
        ("[posture]\nbad_seconds = true\n", "must be a number"),
        ("[posture]\nbad_seconds = -5\n", "positive number"),
        ("[posture]\nslouch_recover = 0.3\n", "slouch_recover < slouch_drop"),
        ("[posture]\nclose_recover = 0.9\n", "close_recover < close_ratio"),
        ("[posture\nbad_seconds = 3\n", "config.toml"),
    ],
)
def test_bad_files_are_rejected_with_a_clear_message(tmp_path, text, message):
    with pytest.raises(ConfigError, match=message):
        load_config(write(tmp_path, text))


def test_printed_settings_load_back_unchanged(tmp_path):
    custom = Config(PostureConfig(bad_seconds=45.0, close_ratio=1.4, slouch_drop=0.2))
    for config in (Config(), custom):
        assert load_config(write(tmp_path, to_toml(config), "round.toml")) == config


def test_printed_settings_explain_each_value():
    text = to_toml(Config())
    assert text.startswith("[posture]")
    assert "# how long bad posture must last" in text


def test_the_other_sections_load_too(tmp_path):
    path = write(tmp_path, "[blink]\nblink_fps = 10\n[breaks]\nbreak_every_minutes = 30\n")
    config = load_config(path)
    assert config.blink.blink_fps == 10.0
    assert config.breaks.break_every_minutes == 30.0
    assert config.watch.watch_fps == 2.0


@pytest.mark.parametrize(
    "text",
    [
        "[blink]\nclosed_ratio = 0.9\n",
        "[blink]\nsample_seconds = 90\n",
        "[blink]\nlow_blinks_per_minute = 20\n",
        "[blink]\nblink_min_seconds = 100\n",
        "[watch]\nwatch_fps = 0\n",
    ],
)
def test_impossible_blink_and_watch_settings_are_rejected(tmp_path, text):
    with pytest.raises(ConfigError):
        load_config(write(tmp_path, text))
