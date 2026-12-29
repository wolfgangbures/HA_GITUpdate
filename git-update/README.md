# Git Update Home Assistant App

Git Update (formerly a Home Assistant add-on) keeps a local clone of a Git repository inside Home Assistant and surfaces file change notifications.

The app supports 64-bit `amd64` and `aarch64` systems. The deprecated
32-bit `i386`, `armhf`, and `armv7` architectures are no longer supported.
The Home Assistant configuration directory remains mounted read-write at
`/config`, including for existing `target_path` settings.

## Configuration
| Option | Description |
| ------ | ----------- |
| `repo_url` *(required)* | HTTPS or SSH URL of the repository to follow. |
| `branch` | Branch or ref to check out. Defaults to `main`. |
| `access_token` | Token injected into HTTPS URLs for private repositories. Create a read-only PAT (e.g., GitHub > Settings > Developer settings > Personal access tokens > classic) with `repo` scope and paste it here. Leave blank for anonymous access. |
| `ha_access_token` | Optional long-lived Home Assistant token when Supervisor token is unavailable. Generate it via your HA profile (Profile > Security > Long-Lived Access Tokens) and copy the full value into the app options. |
| `ha_base_url` | Base URL used when emitting events with `ha_access_token` (e.g. `http://homeassistant:8123`). |
| `ha_verify_ssl` | Whether to verify TLS certificates when using `ha_base_url`. |
| `target_path` | Root directory where changed files are copied (defaults to `/config`). |
| `poll_interval` | Sync interval in seconds (minimum 60 recommended). |
| `git_depth` | Shallow-clone depth. Set to `0` for full history. |
| `ha_event_name` | Supervisor event fired after changes are discovered. |
| `notify_on_startup` | Emit a notification after the first successful sync. |
| `verify_ssl` | Toggle TLS verification for HTTPS remotes. |
| `log_level` | Logging verbosity (`debug`, `info`, `warning`, `error`). |
| `mqtt_enabled` | Publish change payloads to MQTT. |
| `mqtt_topic` | MQTT topic for change payloads. |
| `mqtt_host`, `mqtt_port` | Broker connection overrides (defaults to `core-mosquitto:1883`). |
| `mqtt_username`, `mqtt_password` | Credentials when anonymous access is disabled. |
| `mqtt_qos`, `mqtt_retain` | Delivery controls for MQTT messages. |
| `http_api_port` | Exposes the management REST API. Disable (set to `0`) to turn off the listener. |

> Ensure the app manifest includes both `homeassistant_api: true` **and** `supervisor_api: true` so the Supervisor injects `SUPERVISOR_TOKEN` and allows `/core/check`. If your environment does not provide that token, set `ha_access_token` to a long-lived access token created in your Home Assistant user profile.

### Obtaining Tokens
1. **Git provider `access_token`**: Use your Git host's personal-access-token flow (for GitHub, visit *Settings > Developer settings > Personal access tokens > classic/new fine-grained*, select read-only scopes such as `repo:status`/`contents`, and copy the generated token into the add-on config). This PAT must remain secret and can be regenerated at any time if revoked.
2. **Home Assistant `ha_access_token`**: In Home Assistant, open your user profile (lower-left avatar) and scroll to **Long-Lived Access Tokens**. Click *Create Token*, give it a name (e.g., "Git Update"), copy the value once shown, and store it in the add-on options. Delete and recreate the token whenever you rotate credentials or the add-on logs indicate the key expired.

All YAML files are validated before deployment. Invalid documents block the notification and surface the parser error in the add-on logs.

After deployment, Home Assistant configuration is validated via the Supervisor `/core/check` endpoint (equivalent to `ha core check`) whenever the add-on runs under Home Assistant OS/Supervisor, so we wait for the final outcome before emitting success events. In standalone installs we fall back to the legacy `check_config` service. If validation fails, an error event is fired instead of the success notification.

## Events

### Success Event: `{ha_event_name}`
Fired after successful sync, deployment, and HA config validation.

Payload:
```json
{
  "event": "git_update.files_changed",
  "branch": "main",
  "commit": "abc123",
  "reason": "scheduled",
  "changes": [{"path": "config.yaml", "change_type": "modified"}],
  "synced_at": "2026-01-09T12:00:00Z"
}
```

### Error Event: `{ha_event_name}.error`
Fired when deployment or HA config validation fails.

Payload:
```json
{
  "event": "git_update.files_changed.error",
  "error_type": "config_validation_error",
  "error_message": "Home Assistant configuration invalid: ...",
  "branch": "main",
  "commit": "abc123",
  "timestamp": "2026-01-09T12:00:00Z"
}
```

## Deployment Flow
- The repository is cloned into the add-on data directory (`/data/repo`).
- After each sync, changed files are copied into `target_path` (default `/config`).
- Deletions and renames are mirrored, removing obsolete files in the destination.
- Only after a successful deployment are Home Assistant events and MQTT messages emitted.

### MQTT Payload
```json
{
  "event": "git_update.files_changed",
  "commit": "abc123",
  "branch": "main",
  "changes": [
    {"path": "custom_components/example/__init__.py", "change_type": "modified"}
  ],
  "synced_at": "2026-01-06T12:00:00Z"
}
```

## API Endpoints
| Method | Path | Description |
| ------ | ---- | ----------- |
| `GET` | `/health` | Liveness probe. |
| `GET` | `/status` | Returns last sync metadata and outstanding errors. |
| `POST` | `/sync` | Immediately triggers a sync (body optional `{ "reason": "manual" }`). |
| `POST` | `/full-sync` | Fetches the configured Git ref, deploys all tracked files, validates the Home Assistant config, and emits a change event. |
| `GET` | `/config` | Shows the effective runtime configuration minus secrets. |

The HTTP API has no authentication. Keep its port reachable only from trusted systems on your Home Assistant network; do not expose it directly to the internet.

## Full-Sync Feature

### What is Full-Sync?
The full-sync operation fetches the latest configured Git ref, then copies or updates every Git-tracked file into your Home Assistant config directory, regardless of modification times, hashes, or whether the commit changed. It validates the Home Assistant configuration and emits a change event so affected domains can reload. It does NOT delete extra files that may exist in your config directory.

### How to Trigger a Full-Sync
- **API**: Send a POST request to `/full-sync` on the app's HTTP API (default port 7999).
  - Example: `curl -X POST http://localhost:7999/full-sync -H "Content-Type: application/json" -d '{"reason":"manual"}'`
- **App Panel**: (Planned) Use the "Full Sync" button in the app config panel to trigger this operation from the UI.

### When to Use
- After disaster recovery or restoring from backup
- If you suspect some files from the repo are missing or outdated in your config
- To force a refresh of all repo files into your Home Assistant config directory

### Forcing Agent Base-Code Updates

When an Agent changes and commits its base code to the Git repository configured in `repo_url`, a normal scheduled sync may wait until the next `poll_interval`. Call `/full-sync` to fetch the latest configured branch and immediately redeploy all tracked files, even if Git reports no new commit. This is useful when the Agent or an operator needs the Home Assistant-side copy refreshed right away; it updates repository files, not the Git Update app's own software version.

```bash
curl -X POST http://<home-assistant-host>:7999/full-sync \
  -H "Content-Type: application/json" \
  -d '{"reason":"agent-base-update"}'
```

The refresh still validates Home Assistant configuration and emits the configured change event. It leaves files that are not in the repository untouched. For a normal fetch that only deploys files changed since the previous commit, use `POST /sync` instead.

### What it Does
- Copies/updates all files from the repo to the config directory
- Does NOT remove or overwrite files that exist only in the config directory

---

## Release Process
1. Update `CHANGELOG.md` with highlights.
2. Bump `version` in `config.json`.
3. Publish and test a beta release first (for example, `v1.0.0-beta`).
4. After the beta is tested and approved, tag and publish the stable release (for example, `v1.0.0`).
5. Build multi-arch images using the Home Assistant app builder or GitHub Actions.
