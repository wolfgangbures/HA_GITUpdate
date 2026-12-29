from __future__ import annotations

import asyncio
import logging
import traceback
from datetime import datetime, timezone
from typing import Any

from .config import Options, load_options
from .deployer import DeploymentError, FileDeployer
from .git_client import GitRepoManager
from .models import FileChange, StatusResponse, SyncMetadata
from .notifier import Notifier
from .secrets import redact

_LOGGER = logging.getLogger(__name__)


class GitUpdateService:
    async def trigger_full_sync(self, reason: str) -> None:
        async with self._sync_lock:
            await self._execute_sync(reason, force_refresh=True)

    def __init__(self, options: Options | None = None) -> None:
        self.options = options or load_options()
        self.repo = GitRepoManager(self.options)
        self.deployer = FileDeployer(self.options)
        self.notifier = Notifier(self.options)
        self.status = StatusResponse(healthy=True, last_sync=None, pending_reason=None, error=None)
        try:
            self.repo.preflight()
        except Exception as exc:  # noqa: BLE001
            message = redact(str(exc))
            _LOGGER.error("Startup preflight failed: %s", message)
            self.status = StatusResponse(
                healthy=False,
                last_sync=None,
                pending_reason=None,
                error=message,
            )
        self._sync_lock = asyncio.Lock()
        self._stop = asyncio.Event()

    async def run(self) -> None:
        if self.options.notify_on_startup:
            await self.trigger_sync("startup")
        while not self._stop.is_set():
            await self.trigger_sync("scheduled")
            try:
                await asyncio.wait_for(
                    self._stop.wait(), timeout=self.options.poll_interval
                )
            except asyncio.TimeoutError:
                continue

    async def trigger_sync(self, reason: str) -> None:
        async with self._sync_lock:
            await self._execute_sync(reason)

    async def _execute_sync(self, reason: str, force_refresh: bool = False) -> None:
        self.status = StatusResponse(
            healthy=self.status.healthy,
            last_sync=self.status.last_sync,
            pending_reason=reason,
            error=self.status.error,
        )
        try:
            result = await asyncio.to_thread(self.repo.sync)
            metadata = SyncMetadata(
                commit_before=result.before,
                commit_after=result.after,
                branch=result.branch,
                changes=result.changes,
                synced_at=datetime.now(timezone.utc),
                reason=reason,
                initial_sync=result.initial,
            )
            notification_changes = result.changes
            full_refresh_file_count = 0
            if result.changes or force_refresh:
                try:
                    if force_refresh:
                        if result.changes:
                            await asyncio.to_thread(self.deployer.deploy, result.changes)
                        tracked_files = await asyncio.to_thread(self.repo.tracked_files)
                        full_refresh_file_count = len(tracked_files)
                        await asyncio.to_thread(self.deployer.full_sync, tracked_files)
                        changed_paths = {change.path for change in result.changes}
                        notification_changes = [
                            *result.changes,
                            *(
                                FileChange(path=path, change_type="modified")
                                for path in tracked_files
                                if path not in changed_paths
                            ),
                        ]
                    else:
                        await asyncio.to_thread(self.deployer.deploy, result.changes)
                except DeploymentError as exc:
                    _LOGGER.error("Deployment failed: %s", redact(str(exc)))
                    await self.notifier.notify_error(
                        "deployment_error",
                        redact(str(exc)),
                        result.branch,
                        result.after,
                    )
                    self.status = StatusResponse(
                        healthy=False,
                        last_sync=metadata,
                        pending_reason=None,
                        error=redact(str(exc)),
                    )
                    return

                # Forced refreshes need validation even when the Git commit is unchanged.
                is_valid, validation_error = await self.notifier._ha.check_config()
                if is_valid is False:
                    error_msg = "Home Assistant configuration invalid"
                    if validation_error:
                        error_msg = f"{error_msg}: {validation_error}"
                    _LOGGER.error(error_msg)
                    await self.notifier.notify_error(
                        "config_validation_error",
                        redact(error_msg),
                        result.branch,
                        result.after,
                    )
                    self.status = StatusResponse(
                        healthy=False,
                        last_sync=metadata,
                        pending_reason=None,
                        error=redact(error_msg),
                    )
                    return
                if is_valid is None:
                    _LOGGER.warning(
                        "Skipped Home Assistant config validation (reason=%s)",
                        validation_error or "unknown",
                    )

            self.status = StatusResponse(healthy=True, last_sync=metadata, pending_reason=None, error=None)
            
            if force_refresh:
                _LOGGER.info(
                    "Full refresh completed: %d tracked file(s) deployed on branch %s @ %s",
                    full_refresh_file_count,
                    result.branch,
                    result.after[:7] if result.after else "unknown",
                )
            elif result.changes:
                _LOGGER.info("Sync completed: %d file(s) changed on branch %s @ %s", 
                            len(result.changes), result.branch, result.after[:7] if result.after else "unknown")
            else:
                _LOGGER.debug("Sync completed: no changes detected on branch %s @ %s",
                             result.branch, result.after[:7] if result.after else "unknown")
            
            should_notify = force_refresh or bool(result.changes) or (
                self.options.notify_on_startup and reason == "startup"
            )
            if should_notify:
                await self.notifier.notify(notification_changes, result.branch, result.after, reason)
        except Exception as exc:  # noqa: BLE001
            redacted = redact(str(exc))
            _LOGGER.error("Sync failed: %s", redacted)
            _LOGGER.debug(
                "Sync failure traceback (message redacted):\n%s",
                "".join(traceback.format_tb(exc.__traceback__)),
            )
            self.status = StatusResponse(
                healthy=False,
                last_sync=self.status.last_sync,
                pending_reason=None,
                error=redacted,
            )

    def public_config(self) -> dict[str, Any]:
        data = self.options.model_dump()
        data.pop("access_token", None)
        data.pop("ha_access_token", None)
        if data.get("ha_base_url"):
            data["ha_base_url"] = "***redacted***"
        data.pop("mqtt_password", None)
        return data

    async def shutdown(self) -> None:
        self._stop.set()
        await self.notifier.aclose()
