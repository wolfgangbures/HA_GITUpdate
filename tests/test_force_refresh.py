from __future__ import annotations

import asyncio
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

APP_DIR = Path(__file__).resolve().parents[1] / "git-update" / "rootfs" / "app"
sys.path.insert(0, str(APP_DIR))

from git import Repo

from git_update.config import Options
from git_update.deployer import FileDeployer
from git_update.git_client import GitRepoManager, GitSyncResult
from git_update.models import StatusResponse
from git_update.service import GitUpdateService


class FullRefreshTests(unittest.IsolatedAsyncioTestCase):
    async def test_full_refresh_deploys_and_notifies_even_when_git_is_unchanged(self):
        calls: list[tuple[str, object]] = []

        class FakeRepo:
            def sync(self):
                calls.append(("sync", None))
                return GitSyncResult(
                    before="same-commit",
                    after="same-commit",
                    branch="main",
                    changes=[],
                )

            def tracked_files(self):
                calls.append(("tracked_files", None))
                return ["automations/office.yaml"]

        class FakeDeployer:
            def deploy(self, changes):
                calls.append(("deploy", changes))

            def full_sync(self, tracked_files):
                calls.append(("full_sync", tracked_files))

        service = GitUpdateService.__new__(GitUpdateService)
        service.options = SimpleNamespace(notify_on_startup=False)
        service.repo = FakeRepo()
        service.deployer = FakeDeployer()
        service.status = StatusResponse(healthy=True)
        service._sync_lock = asyncio.Lock()
        service.notifier = SimpleNamespace(
            _ha=SimpleNamespace(check_config=AsyncMock(return_value=(True, None))),
            notify=AsyncMock(
                side_effect=lambda changes, branch, commit, reason: calls.append(
                    ("notify", (changes, branch, commit, reason))
                )
            ),
            notify_error=AsyncMock(),
        )

        await service.trigger_full_sync("manual-full-sync")

        self.assertEqual(
            [name for name, _ in calls],
            ["sync", "tracked_files", "full_sync", "notify"],
        )
        deployed_files = calls[2][1]
        self.assertEqual(deployed_files, ["automations/office.yaml"])
        notification_changes, branch, commit, reason = calls[3][1]
        self.assertEqual(
            [(change.path, change.change_type) for change in notification_changes],
            [("automations/office.yaml", "modified")],
        )
        self.assertEqual((branch, commit, reason), ("main", "same-commit", "manual-full-sync"))
        service.notifier._ha.check_config.assert_awaited_once()
        service.notifier.notify_error.assert_not_awaited()
        self.assertTrue(service.status.healthy)
        self.assertIsNone(service.status.pending_reason)

    def test_tracked_files_excludes_git_metadata_and_untracked_files(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            repo_path = Path(temp_dir) / "repo"
            repo_path.mkdir()
            (repo_path / "tracked.yaml").write_text("value: tracked\n", encoding="utf-8")
            (repo_path / "untracked.yaml").write_text("value: untracked\n", encoding="utf-8")
            repo = Repo.init(repo_path, initial_branch="main")
            repo.index.add(["tracked.yaml"])
            repo.index.commit("Initial tracked file")

            manager = GitRepoManager(
                Options(repo_url="https://example.invalid/repo.git"),
                repo_dir=repo_path,
            )

            self.assertEqual(manager.tracked_files(), ["tracked.yaml"])
            manager.ensure_repo().close()
            repo.close()

    def test_full_deploy_copies_only_tracked_files_without_removing_extras(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            repo_path = root / "repo"
            target_path = root / "config"
            repo_path.mkdir()
            (repo_path / ".git").mkdir()
            (repo_path / ".git" / "config").write_text("git metadata", encoding="utf-8")
            (repo_path / "tracked.yaml").write_text("value: fresh\n", encoding="utf-8")
            (target_path / "extra.yaml").parent.mkdir(parents=True, exist_ok=True)
            (target_path / "extra.yaml").write_text("value: keep\n", encoding="utf-8")

            with patch("git_update.deployer.REPO_DIR", repo_path):
                deployer = FileDeployer(SimpleNamespace(target_path=str(target_path)))
                deployer.full_sync(["tracked.yaml"])

            self.assertEqual(
                (target_path / "tracked.yaml").read_text(encoding="utf-8"),
                "value: fresh\n",
            )
            self.assertTrue((target_path / "extra.yaml").exists())
            self.assertFalse((target_path / ".git" / "config").exists())


if __name__ == "__main__":
    unittest.main()
