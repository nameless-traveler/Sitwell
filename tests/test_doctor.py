from pathlib import Path

from sitwell import doctor


def test_mediapipe_cv2_numpy_import_on_this_machine():
    info = doctor.collect()
    failed = {m.name: m.error for m in info["modules"] if not m.ok}
    assert not failed, failed
    assert doctor.is_healthy(info)


def test_probe_module_reports_failure_instead_of_raising():
    status = doctor.probe_module("definitely_not_a_real_module")
    assert not status.ok
    assert status.version is None
    assert "ModuleNotFoundError" in status.error


def test_camera_devices_are_sorted(monkeypatch):
    monkeypatch.setattr(doctor.glob, "glob", lambda _pattern: ["/dev/video2", "/dev/video0"])
    assert doctor.camera_devices() == ["/dev/video0", "/dev/video2"]


def test_session_info_reads_environment(monkeypatch):
    monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "GNOME")
    assert doctor.session_info() == {"session_type": "wayland", "desktop": "GNOME"}


def test_session_info_defaults_to_unknown(monkeypatch):
    monkeypatch.delenv("XDG_SESSION_TYPE", raising=False)
    monkeypatch.delenv("XDG_CURRENT_DESKTOP", raising=False)
    assert doctor.session_info() == {"session_type": "unknown", "desktop": "unknown"}


def test_render_lists_every_probed_module_and_flags_failures():
    info = {
        "python": "3.13.0",
        "platform": "test-platform",
        "modules": [
            doctor.ModuleStatus("mediapipe", "9.9.9", None),
            doctor.ModuleStatus("cv2", None, "ImportError: libGL.so.1 missing"),
        ],
        "cameras": [],
        "session": {"session_type": "x11", "desktop": "XFCE"},
        "notify_send": None,
    }
    text = doctor.render(info)
    assert "mediapipe     9.9.9" in text
    assert "FAILED (ImportError: libGL.so.1 missing)" in text
    assert "none found" in text
    assert "x11 / XFCE" in text
    assert "not found" in text
    assert not doctor.is_healthy(info)


def test_render_lists_model_status_when_present():
    from sitwell import models

    ok = models.ModelStatus(models.FACE_MODEL, Path("/m/face_landmarker.task"), models.OK)
    missing = models.ModelStatus(
        models.POSE_MODEL, Path("/m/pose_landmarker_lite.task"), models.MISSING
    )
    info = {
        "python": "3.13.0",
        "platform": "p",
        "modules": [],
        "cameras": [],
        "session": {"session_type": "x11", "desktop": "XFCE"},
        "notify_send": None,
        "models_dir": "/m",
        "models": [ok, missing],
    }
    text = doctor.render(info)
    assert "models dir    /m" in text
    assert "face model    ok" in text
    assert "pose model    MISSING" in text
