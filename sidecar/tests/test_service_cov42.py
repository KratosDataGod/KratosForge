"""The engine's service: the branches the other tests leave. A sign-in organization that turns out to be the
person's own (not a guest), and the folders the OneDrive row lists: every kind, the ones without a folder left
out, and local data projects that can't be read. No network; every name and id here is made up."""

from pathlib import Path

import pytest

from fabric_desktop import app_settings
from fabric_desktop.service import Service

HOME_TENANT = "aaaaaaaa-1111-2222-3333-444444444444"


@pytest.fixture
def svc(tmp_path, monkeypatch):
    # app_settings.save writes under LOCALAPPDATA (else ~/.local/share): kept in tmp_path, so the sign-in
    # organization chosen here never reaches a later test or the real settings of whoever runs the tests
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "localappdata"))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    s = Service(root=tmp_path / "app")
    monkeypatch.setattr(Service, "_start_retention_sweep", lambda self: None)
    monkeypatch.setattr(Service, "_start_usage_send", lambda self: None)
    monkeypatch.setattr(Service, "_saved_account", lambda self: {
        "home_account_id": f"oid-1.{HOME_TENANT}", "username": "ana@contoso.example"})
    return s


def test_choosing_ones_own_organization_to_sign_in_to_is_not_a_guest(svc, monkeypatch):
    app_settings.save({"sign_in_tenant": "contoso.example"})
    monkeypatch.setattr(Service, "_organization_of", lambda self, value: {
        "tenant_id": HOME_TENANT.upper(), "domain": "contoso.example", "name": "Contoso"})  # case differs
    env = svc.environment()
    assert env["tenant"] == HOME_TENANT.upper() and env["guest"] is False and env["organization"] == ""

    other = "bbbbbbbb-1111-2222-3333-444444444444"
    monkeypatch.setattr(Service, "_organization_of", lambda self, value: {
        "tenant_id": other, "domain": "northwind.example", "name": "Northwind"})
    guest = svc.environment()  # the contrast: another organization's tenant makes a guest
    assert guest["tenant"] == other and guest["guest"] is True and guest["organization"]


def test_the_onedrive_row_lists_every_kind_of_folder_and_skips_those_without_one(svc, tmp_path, monkeypatch):
    svc._save_settings(meta_project=str(tmp_path / "meta"), meta_project_moved_from=str(tmp_path / "old-meta"))
    monkeypatch.setattr(app_settings, "sql_limits", lambda: {"sql_temp_dir": str(tmp_path / "sqltemp")})
    monkeypatch.setattr(Service, "list_local_projects", lambda self: [
        {"name": "sales", "folder": str(tmp_path / "sales")}, {"name": "nowhere", "folder": ""}])
    monkeypatch.setattr(Service, "_git_saved", lambda self: {"repos": [
        {"path": str(tmp_path / "repos" / "pipelines")}, {"name": "no path"}]})
    assert svc._local_folders() == {
        "The app's data folder": str(svc.root),
        "The metadata project": str(tmp_path / "meta"),
        "The metadata project's old copy, which you can delete": str(tmp_path / "old-meta"),
        "The SQL page's temp folder": str(tmp_path / "sqltemp"),
        "Local data project sales": str(tmp_path / "sales"),
        f"Repository {Path(tmp_path / 'repos' / 'pipelines').name}": str(tmp_path / "repos" / "pipelines"),
    }


def test_local_data_projects_that_cant_be_read_leave_the_rest_of_the_row(svc, tmp_path, monkeypatch):
    def broken(self):
        raise OSError("projects file locked")
    monkeypatch.setattr(app_settings, "sql_limits", lambda: {"sql_temp_dir": ""})
    monkeypatch.setattr(Service, "list_local_projects", broken)
    monkeypatch.setattr(Service, "_git_saved", lambda self: {"repos": [{"path": str(tmp_path / "r")}]})
    assert svc._local_folders() == {"The app's data folder": str(svc.root), "Repository r": str(tmp_path / "r")}
