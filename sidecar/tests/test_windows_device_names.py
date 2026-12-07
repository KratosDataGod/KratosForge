"""One list of the names Windows keeps for devices (filenames.WINDOWS_DEVICES). tmdl's check, and the
places that import it, and an entity's name check read it, so a name added there reaches each of them.
The sets below are what each held before they were shared: none of them changes."""
from __future__ import annotations

from fabric_desktop import filenames, tmdl
from fabric_desktop.meta import project

_DIGITS = "123456789¹²³"
WAS_TMDL = {"CON", "PRN", "AUX", "NUL", "CLOCK$", "CONIN$", "CONOUT$",
            *(f"COM{i}" for i in _DIGITS), *(f"LPT{i}" for i in _DIGITS)}
WAS_FILENAMES = {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$", "CLOCK$",
                 *(f"{d}{n}" for d in ("COM", "LPT") for n in "0123456789¹²³")}
WAS_ENTITY = WAS_TMDL | {"COM0", "LPT0"}


def test_each_check_refuses_exactly_what_it_did_before():
    assert set(filenames.WINDOWS_DEVICES) == WAS_FILENAMES
    assert set(tmdl._RESERVED) == WAS_TMDL
    assert set(project._DEVICE_NAMES) == WAS_ENTITY


def test_every_list_is_read_from_the_one_list():
    assert tmdl._RESERVED <= filenames.WINDOWS_DEVICES
    assert project._DEVICE_NAMES is filenames.WINDOWS_DEVICES


def test_the_places_that_borrow_tmdls_list_still_see_it():
    from fabric_desktop import backup
    from fabric_desktop.git import platform_files
    from fabric_desktop.localdata import engine, projects
    for module in (backup, platform_files, engine, projects):
        assert module._DEVICE_NAMES is tmdl._RESERVED, module.__name__
