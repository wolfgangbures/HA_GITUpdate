# Git Update Home Assistant App

Git Update is a Home Assistant app (formerly called an add-on) that keeps a local working copy of any Git repository synchronized and notifies Home Assistant whenever files change. The app exposes a lightweight HTTP API, emits Home Assistant events by default, and can optionally publish MQTT messages for additional automations.

> This project (code and documentation) was generated with AI assistance using GitHub Copilot powered by GPT-5.1-Codex.

## Features
- Scheduled Git fetch + pull with configurable interval and shallow clone depth
- Hash-based change detection with per-file change types (added/modified/deleted/renamed)
- Home Assistant event emission via the Supervisor Core API (default)
- Optional MQTT notifications with configurable topic, QoS, and credentials
- On-demand sync and status endpoints exposed through FastAPI
- Supervisor-friendly logging with structured context for observability
- File deployment into Home Assistant with YAML validation safeguards

## Repository Layout
- `repository.json` – metadata describing this app repository for Home Assistant
- `git-update/` – the app itself (Dockerfile, config, docs, root filesystem)
  - `config.json` – options schema and default values exposed to Home Assistant
  - `Dockerfile` – multi-architecture container build definition
  - `rootfs/` – files copied into the app container (service scripts + Python app)

## Quick Start
1. In Home Assistant, open **Settings → Apps → App store → ⋮ → Repositories** and add this Git repository URL.
2. Install **Git Update** from the App store.
3. Configure the required options (at minimum `repo_url`).
4. Start the app and monitor its logs for sync status and triggered events.

The built-in [Home Assistant Marketplace](https://www.home-assistant.io/integrations/marketplace/) is for community integrations, dashboard content, themes, and templates; it does not install apps such as Git Update. On older Home Assistant versions, the Apps and App store screens may still be labeled Add-ons and Add-on Store.

## Configuration Summary
| Option | Description | Default |
| ------ | ----------- | ------- |
| `repo_url` | Git repository to mirror | `https://github.com/home-assistant/core.git` |
| `branch` | Branch or ref to track | `main` |
| `access_token` | Personal access token for private repos | empty |
| `ha_access_token` | Optional Home Assistant long-lived token fallback | empty |
| `ha_base_url` | Base URL when using `ha_access_token` | `http://homeassistant:8123` |
| `poll_interval` | Sync interval in seconds | `300` |
| `ha_event_name` | Event name fired via Supervisor| `git_update.files_changed` |
| `notify_on_startup` | Emit notification after first sync | `true` |
| `target_path` | Root directory where synced files deploy | `/config` |
| `mqtt_enabled` | Toggle MQTT notifications | `false` |
| `mqtt_topic` | Topic to publish change payloads | `homeassistant/git_update` |
| `ha_verify_ssl` | Verify TLS when calling Home Assistant via `ha_base_url` | `true` |

See `git-update/README.md` for the full option schema with MQTT credentials, SSL verification, and log level controls.

## License
Project license to be determined. Update `LICENSE` if you adopt Apache-2.0, MIT, or another license.
