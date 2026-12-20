import hashlib

from sitwell import models


def spec_for(content: bytes) -> models.ModelSpec:
    return models.ModelSpec(
        "demo",
        "demo.task",
        "https://example.invalid/demo.task",
        hashlib.sha256(content).hexdigest(),
    )


def test_missing_file_is_reported_with_a_download_command(tmp_path):
    statuses = models.check_models(tmp_path, (spec_for(b"hello"),))
    assert statuses[0].state == models.MISSING
    text = models.problem_text(statuses)
    assert "Missing model" in text
    assert "curl -L" in text
    assert str(tmp_path / "demo.task") in text


def test_matching_file_is_ok(tmp_path):
    (tmp_path / "demo.task").write_bytes(b"hello")
    statuses = models.check_models(tmp_path, (spec_for(b"hello"),))
    assert statuses[0].ok
    assert models.problem_text(statuses) == ""


def test_wrong_content_is_a_checksum_mismatch(tmp_path):
    (tmp_path / "demo.task").write_bytes(b"tampered")
    statuses = models.check_models(tmp_path, (spec_for(b"hello"),))
    assert statuses[0].state == models.BAD_CHECKSUM
    assert "Checksum mismatch" in models.problem_text(statuses)


def test_pose_model_is_optional():
    assert models.required_specs(use_pose=False) == (models.FACE_MODEL,)
    assert models.required_specs(use_pose=True) == models.ALL_MODELS


def test_pinned_models_have_checksums_and_https_urls():
    for spec in models.ALL_MODELS:
        assert len(spec.sha256) == 64
        assert spec.url.startswith("https://")


def test_default_models_dir_follows_environment(monkeypatch, tmp_path):
    monkeypatch.setenv("SITWELL_MODELS", str(tmp_path / "custom"))
    assert models.default_models_dir() == tmp_path / "custom"
    monkeypatch.delenv("SITWELL_MODELS")
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    assert models.default_models_dir() == tmp_path / "data" / "sitwell" / "models"
