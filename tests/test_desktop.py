from sitwell import desktop


def test_menu_entries_run_without_a_terminal(tmp_path):
    written = desktop.install("/opt/my env/bin/python", tmp_path)
    assert {path.name for path in written} == {
        f"sitwell-{name}.desktop"
        for name in ("start", "pause", "resume", "snooze", "status", "quit")
    }
    pause = (tmp_path / "sitwell-pause.desktop").read_text()
    assert 'Exec="/opt/my env/bin/python" -m sitwell pause --notify\n' in pause
    assert "Terminal=false" in pause
    assert "-m sitwell daemon\n" in (tmp_path / "sitwell-start.desktop").read_text()


def test_remove_takes_only_our_entries(tmp_path):
    (tmp_path / "other.desktop").write_text("keep me")
    desktop.install("python", tmp_path)
    assert len(desktop.remove(tmp_path)) == 6
    assert [path.name for path in tmp_path.iterdir()] == ["other.desktop"]


def test_menu_folder_follows_xdg(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    assert desktop.applications_dir() == tmp_path / "applications"
