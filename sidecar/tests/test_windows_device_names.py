"""One list of the names Windows keeps for devices (filenames.WINDOWS_DEVICES), and one way to match a
name against it (filenames.is_windows_device): every place that names a file or folder from what someone
typed refuses the same names, CONIN$, CLOCK$ and COM¹ included, with any extension or trailing dots
and spaces."""
from __future__ import annotations

import pytest

from fabric_desktop import filenames, tmdl
from fabric_desktop.meta import project

ALL = {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$", "CLOCK$",
       *(f"{d}{n}" for d in ("COM", "LPT") for n in "0123456789¹²³")}


def test_the_one_list_holds_every_device_name_windows_keeps():
    assert set(filenames.WINDOWS_DEVICES) == ALL


def test_every_list_is_the_one_list():
    assert tmdl._RESERVED is filenames.WINDOWS_DEVICES
    assert project._DEVICE_NAMES is filenames.WINDOWS_DEVICES
    from fabric_desktop import backup
    from fabric_desktop.git import platform_files
    from fabric_desktop.localdata import engine, projects
    for module in (backup, platform_files, engine, projects):
        assert module._DEVICE_NAMES is filenames.WINDOWS_DEVICES, module.__name__


@pytest.mark.parametrize("name", ["con", "NUL.txt", "com1 .csv", "LPT²", "clock$", "Conin$.json", "aux. ", "COM0", "con\n", "nul\r\n"])
def test_a_device_name_is_matched_with_any_case_extension_or_trailing_dots_and_spaces(name):
    assert filenames.is_windows_device(name)


@pytest.mark.parametrize("name", ["console", "nullable.txt", "com10", "lpt", "my con", "CON-1", "", ".con"])
def test_a_name_that_only_looks_like_one_is_not(name):
    assert not filenames.is_windows_device(name)


NEWLY_REFUSED = ["COM¹", "lpt3.txt", "CONIN$", "conout$.csv", "CLOCK$", "com0"]


@pytest.mark.parametrize("name", NEWLY_REFUSED)
def test_every_check_of_a_typed_name_refuses_each_device_name(name):
    from fabric_desktop import environments, notebook, notebook_resources, warehouse_project_service
    with pytest.raises(ValueError, match="device"):
        notebook_resources.check_name(name)
    with pytest.raises(ValueError, match="device"):
        notebook.check_folder_part(name)
    if environments._NAME.fullmatch(name):  # names with $ or ¹ are refused before, as not letters and numbers
        with pytest.raises(ValueError, match="device"):
            environments.check_name(name)
    assert not warehouse_project_service._segment_ok(name)
