"""Source control > Deploy (Preview, PB-041): what a deploy of a repository folder would do to a workspace.

Reads the repository on this PC and, from Fabric, the linked workspace's name, its items and the
definitions of the items the source also has. Writes nothing anywhere: no Fabric write, no file written,
nothing from the repository run. Deploy itself is a later step with its own confirm.
"""

from __future__ import annotations

from typing import Any

from . import deploy_preview, deploy_source, fabric_git
from .fabric_api import definition_parts
from .git.cli import GitError


class DeployPreviewMixin:
    def deploy_preview(self, repo: str, env: str, folder: str = "", parameter_env: str = "") -> dict[str, Any]:
        """Preview a deploy of ``folder`` in the repository to the workspace linked for ``env``. parameter.yml's
        values are read for ``parameter_env`` (default: the environment's name in capitals, as TEST)."""
        r = self._repo(repo)  # type: ignore[attr-defined]
        env = fabric_git.env_name(env)
        links = fabric_git.read_links(r.root)
        if links["problem"]:
            raise GitError(links["problem"], kind="invalid")
        link = links["envs"].get(env)
        if not link:
            raise GitError(f"Link this repository to a {env.title()} workspace first (Fabric workspace tab).", kind="invalid")
        ws = link["workspace_id"]
        api = self.fabric  # type: ignore[attr-defined]
        name = str(api.get_workspace(ws).get("displayName") or link.get("workspace_name") or ws)
        target = deploy_source.Target(ws, name, api.list_items(ws))
        try:
            prepared = deploy_source.prepare(r.root, folder, (parameter_env or env.upper()).strip(), target)
        except deploy_source.SourceError as exc:
            raise GitError(str(exc), kind="invalid") from None
        out = deploy_preview.preview(prepared, target,
                                     lambda item_id: definition_parts(api.get_item_definition(ws, item_id)))
        out.update(env=env, folder=folder, commit=r.head(), uncommitted=bool(r.status().get("dirty")))
        return out
