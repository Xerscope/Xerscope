"""A folder typed in the Files window is read only under the folder root (app/base/session.py).

The root is XERSCOPE_FOLDER_ROOT, else the folder of XERSCOPE_DATA, else the home directory. A folder
outside it is refused with a message, never listed, never read.
"""

import os
from pathlib import Path

import pytest
from conftest import file_boxes, file_name, folder_input, open_files, read_folder
from streamlit.testing.v1 import AppTest

import xerscope
from xerscope.app.base import session
from xerscope.app.baseline import baseline_file
from xerscope.sample import generate

APP = str(Path(xerscope.__file__).parent / "app" / "streamlit_app.py")

pytestmark = pytest.mark.oracle("characterization")


def test_the_root_is_the_variable_then_the_data_folder_then_home(tmp_path, monkeypatch):
    monkeypatch.delenv("XERSCOPE_FOLDER_ROOT", raising=False)
    monkeypatch.delenv("XERSCOPE_DATA", raising=False)
    assert session.folder_root() == Path(os.path.realpath(Path.home()))
    monkeypatch.setenv("XERSCOPE_DATA", str(tmp_path / "exports"))
    assert session.folder_root() == Path(os.path.realpath(tmp_path / "exports"))
    monkeypatch.setenv("XERSCOPE_FOLDER_ROOT", str(tmp_path))
    assert session.folder_root() == Path(os.path.realpath(tmp_path))


def test_a_folder_under_the_root_is_accepted_and_one_outside_or_climbing_out_is_not(tmp_path, monkeypatch):
    root = tmp_path / "root"
    (root / "exports").mkdir(parents=True)
    (tmp_path / "elsewhere").mkdir()
    monkeypatch.setenv("XERSCOPE_FOLDER_ROOT", str(root))
    assert session.folder_under_root(str(root)) == Path(os.path.realpath(root))
    assert session.folder_under_root(str(root / "exports")) == Path(os.path.realpath(root / "exports"))
    assert session.folder_under_root(str(root / "exports" / "..")) == Path(os.path.realpath(root))
    assert session.folder_under_root(str(tmp_path / "elsewhere")) is None
    assert session.folder_under_root(str(root / ".." / "elsewhere")) is None
    assert session.folder_under_root(str(root) + "x") is None  # a sibling whose name starts like the root


def test_a_link_inside_the_root_is_followed_before_the_check(tmp_path, monkeypatch):
    """app/base/session.py folder_under_root resolves links (realpath, not abspath): a link under the root that
    points outside is refused, one that points inside is read as its target."""
    root, outside = tmp_path / "root", tmp_path / "elsewhere"
    (root / "exports").mkdir(parents=True)
    (outside / "sub").mkdir(parents=True)
    (root / "escape").symlink_to(outside, target_is_directory=True)
    (root / "shortcut").symlink_to(root / "exports", target_is_directory=True)
    monkeypatch.setenv("XERSCOPE_FOLDER_ROOT", str(root))
    assert session.folder_under_root(str(root / "escape")) is None
    assert session.folder_under_root(str(root / "escape" / "sub")) is None
    assert session.folder_under_root(str(root / "shortcut")) == Path(os.path.realpath(root / "exports"))


def linked_out(tmp_path, monkeypatch) -> tuple[Path, Path]:
    """A data folder (the root) holding a week, a link to a week inside it and a link to one outside."""
    data, elsewhere = tmp_path / "data", tmp_path / "elsewhere"
    generate(data, weeks=3)
    (data / "kept").mkdir()
    elsewhere.mkdir()
    first, second, third = sorted(data.glob("*.xer"))
    third.rename(elsewhere / "out.xer")
    (data / "out.xer").symlink_to(elsewhere / "out.xer")
    second.rename(data / "kept" / "in.xer")
    (data / "in.xer").symlink_to(data / "kept" / "in.xer")
    monkeypatch.setenv("XERSCOPE_DATA", str(data))
    monkeypatch.delenv("XERSCOPE_FOLDER_ROOT", raising=False)
    monkeypatch.delenv("XERSCOPE_BASELINE", raising=False)
    return data, elsewhere


@pytest.mark.oracle("property")
def test_a_link_to_a_file_outside_the_root_is_refused_with_the_reason(tmp_path, monkeypatch):
    """CWE-59: the link is listed, its box disabled and labelled; a link that stays inside is offered."""
    linked_out(tmp_path, monkeypatch)
    at = open_files(AppTest.from_file(APP, default_timeout=120).run())
    boxes = {file_name(box): box for box in file_boxes(at)}
    assert boxes["out.xer"].disabled and boxes["out.xer"].label == f"out.xer — {session.REFUSED_LINK}"
    assert not boxes["in.xer"].disabled and "PRJ" in boxes["in.xer"].label


@pytest.mark.oracle("property")
def test_a_file_replaced_by_a_link_outside_after_it_was_read_is_skipped_and_said(tmp_path, monkeypatch):
    data, elsewhere = linked_out(tmp_path, monkeypatch)
    (data / "out.xer").unlink()
    at = read_folder(AppTest.from_file(APP, default_timeout=120).run())
    assert len(at.session_state["items"]) == 2
    name = at.session_state["items"][0][0]
    (data / name).unlink()
    (data / name).symlink_to(elsewhere / "out.xer")
    at.run()
    assert f"{name}: {session.REFUSED_LINK}; the file is skipped" in at.session_state["errors"]
    assert name not in [kept for kept, _data in at.session_state["items"] or []]


@pytest.mark.oracle("property")
def test_a_linked_baseline_outside_the_root_is_not_offered_and_is_named(tmp_path, monkeypatch):
    """Next to the updates and in the baselines folder, which may itself be a link."""
    data, elsewhere = linked_out(tmp_path, monkeypatch)
    (elsewhere / "plan.xml").write_text("<APIBusinessObjects/>")
    (data / "plan.xml").symlink_to(elsewhere / "plan.xml")
    state = {"files_source": ("folder", str(data), ("in.xer",))}
    assert baseline_file.folder_baseline_names(state) == []
    assert baseline_file.refused_baseline_links(state) == ["plan.xml"]
    (data / "baselines").symlink_to(elsewhere, target_is_directory=True)
    assert baseline_file.folder_baseline_names(state) == []
    assert baseline_file.refused_baseline_links(state) == ["plan.xml", "baselines"]


@pytest.mark.oracle("property")
@pytest.mark.parametrize("opens_name_by_name", [True, False])
def test_a_link_put_in_place_after_the_check_is_not_followed(tmp_path, monkeypatch, opens_name_by_name):
    """The check resolves the path; the file, then its folder, turns into a link before the opening."""
    root, outside = tmp_path / "root", tmp_path / "elsewhere"
    (root / "sub").mkdir(parents=True)
    outside.mkdir()
    (root / "sub" / "a.xer").write_bytes(b"inside")
    (outside / "a.xer").write_bytes(b"outside")
    monkeypatch.setenv("XERSCOPE_FOLDER_ROOT", str(root))
    if not opens_name_by_name:  # as on Windows, where os.open takes no dir_fd
        monkeypatch.setattr(session.os, "supports_dir_fd", set())
    with session.open_in_root(root / "sub" / "a.xer") as file:
        assert file.read() == b"inside"
    resolved = os.path.realpath(root / "sub" / "a.xer")
    realpath = os.path.realpath
    answers = [resolved]  # what the check is told: the file as it was before the swap
    (root / "sub").rename(root / "old")
    (root / "sub").symlink_to(outside, target_is_directory=True)
    monkeypatch.setattr(
        session.os.path,
        "realpath",
        lambda path, **kw: answers.pop() if answers and str(path).endswith("a.xer") else realpath(path, **kw),
    )
    with pytest.raises(OSError), session.open_in_root(root / "sub" / "a.xer"):
        pass


@pytest.mark.skipif(not hasattr(os, "geteuid") or os.geteuid() == 0, reason="root crosses any folder; Windows")
@pytest.mark.skipif(not hasattr(os, "O_PATH"), reason="needs O_PATH (Linux)")
@pytest.mark.oracle("property")
def test_a_folder_that_may_only_be_crossed_stands_above_a_readable_file(tmp_path, monkeypatch):
    """POSIX: search permission alone (mode 0111) lets a path through a folder; ``open`` reads the file below."""
    above = tmp_path / "root" / "above"
    (above / "exports").mkdir(parents=True)
    (above / "exports" / "a.xer").write_bytes(b"inside")
    monkeypatch.setenv("XERSCOPE_FOLDER_ROOT", str(tmp_path / "root"))
    above.chmod(0o111)
    try:
        with session.open_in_root(above / "exports" / "a.xer") as file:
            assert file.read() == b"inside"
    finally:
        above.chmod(0o755)


def test_the_files_window_refuses_a_folder_outside_the_root(tmp_path, monkeypatch):
    data, elsewhere = tmp_path / "data", tmp_path / "elsewhere"
    generate(data, weeks=2)
    generate(elsewhere, weeks=2)
    monkeypatch.setenv("XERSCOPE_DATA", str(data))
    monkeypatch.delenv("XERSCOPE_FOLDER_ROOT", raising=False)
    monkeypatch.delenv("XERSCOPE_BASELINE", raising=False)
    at = open_files(AppTest.from_file(APP, default_timeout=120).run())
    assert file_boxes(at)
    folder_input(at).input(str(elsewhere)).run()
    assert not at.exception, [e.value for e in at.exception]
    assert any("outside the one xerscope may read" in e.value for e in at.error)
    assert not file_boxes(at)


@pytest.mark.oracle("property")
def test_the_root_of_the_file_system_holds_every_folder(tmp_path, monkeypatch):
    """XERSCOPE_FOLDER_ROOT=/: every folder lies under it; a trailing slash and "~" change nothing."""
    monkeypatch.setenv("XERSCOPE_FOLDER_ROOT", "/")
    assert session.folder_under_root(str(tmp_path)) == Path(os.path.realpath(tmp_path))
    assert session.folder_under_root("/") == Path("/")
    monkeypatch.setenv("XERSCOPE_FOLDER_ROOT", f"{tmp_path}/")
    monkeypatch.setenv("HOME", str(tmp_path))
    assert session.folder_under_root("~/") == Path(os.path.realpath(tmp_path))
