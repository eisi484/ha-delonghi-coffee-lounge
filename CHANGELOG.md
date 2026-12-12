# Changelog

All notable changes to **De'Longhi Coffee Lounge for Home Assistant** are documented in this file.

## [2.1.0] - Unreleased

### Diagnostics & Status Instrumentation
- **Status-Change Instrumentation:** Added debug-level logging for every `MachineStatus.Status` transition with source (`mqtt:get/accepted`, `mqtt:update/accepted`, `lan:StatusService(persistent)`, `lan:StatusService(one-shot)`), monotonic timestamp, and MQTT shadow `version`/`timestamp`.
- **Diagnostics Ring Buffer & LAN2LAN Telemetry:** Exposed the last 50 status transitions (redacted, no IP/serial) and persistent `Lan2LanClient` connect/disconnect timestamps and unsolicited `StatusService` frame counts in integration diagnostics.
- **Stale Shadow Update Guard:** Added `threading.Lock` synchronization around `MachineStatus` updates and rejected incoming MQTT shadow payloads with an older `version`/`timestamp` than already applied.

### Brew UX
- **Status-Aware Button Availability:** `button.brew` is now only `available` when connected and `Idle`; `button.stop_brew` is only `available` when connected and brewing is active (`Busy` or `BeverageDispensing > 0`).
- **Translated Brew Precondition Errors:** Rejected brew attempts now raise localized `HomeAssistantError` messages (DE/EN) for `Initialization`, `Standby`, `Busy`, and other non-`Idle` states.
- **Custom Card (`v2.1.0`):** Shows `"Heizt auf …"` / `"Heating up …"` during `Initialization` and `"Standby, zuerst einschalten"` / `"Standby, turn on first"` during `Standby`, keeping the card brew button disabled and dimmed until `Idle`. Also fixes drink carousel re-centering when returning from hidden display stages (`Initialization` / `Busy` / alarms).

## [2.0.0] - 2026-12-12 (Hardening & Security Release)

### Security & Reliability
- **TOFU LAN TLS Certificate Pinning:** The local `/ws/lan2lan` WebSocket client (both persistent and one-shot) now pins the machine's TLS certificate SHA-256 fingerprint on first successful authentication (Trust On First Use) before transmitting the Gigya JWT. A mismatch closes the socket immediately without sending credentials, falls back cleanly to Cloud MQTT, logs a one-time warning, and raises a Home Assistant Repair issue.
- **Certificate Pin Reset Option:** Added a **Reset pinned LAN TLS certificate** (*LAN-Zertifikat zurücksetzen*) checkbox in the integration's **Configure** options flow for firmware updates or mainboard replacements, automatically clearing any active mismatch repair issue.
- **Shadow Delta Deep-Merge:** `.../shadow/.../update/accepted` payloads are now recursively deep-merged into existing `status`, `capabilities`, and `settings` state without mutating objects read by entities, while `.../get/accepted` continues to replace the full document.
- **Native MQTT5 Auto-Reconnect:** Replaced duplicate client-recreation loops with `awscrt` native MQTT5 auto-reconnect (`1s`–`60s` backoff, `REJOIN_POST_SUCCESS`) and non-blocking post-reconnect resubscribe, rebuilding the client on auth failures or JWT rotation/expiry. The client is also rebuilt with a fresh JWT after 3 failed auto-reconnects or more than 5 minutes without a connection (with a one-time `WARNING`), triggering the Home Assistant reauth flow if the Gigya session is invalid.
- **Persistent LAN2LAN Hardening:**
  - `Lan2LanClient._run_loop` now catches all non-cancellation exceptions (including `DeLonghiAuthError` / `DeLonghiApiError` / closed session errors) and retries with exponential backoff instead of terminating the background task.
  - `Lan2LanClient.async_send_command` now evaluates `response_matcher(reply)` and raises `LanUncertainOutcomeError` on `False` (preserving the strict no-retry invariant).
  - `_try_lan_command` waits briefly (up to 3 s) for a connecting persistent LAN2LAN client before falling back to a one-shot socket, avoiding duplicate simultaneous WebSocket connections.
- **Thread-Safe `awscrt` Resources:** Guarded shared `awscrt` client resources with a dedicated `threading.Lock` and aborted `request_statistics_refresh` cleanly when stopped.

### Architecture, Frontend & Testing
- **Single-Source Service Registration:** Moved `ble_pair`, `brew`, and `stop_brew` service registration to `async_setup` with `CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)`. Services remain registered cleanly across entry reloads/unloads and raise `HomeAssistantError` if no entry is loaded.
- **Manifest-Driven Card Version:** Removed the hardcoded `_CARD_VERSION` in `__init__.py`; the Lovelace resource cache-buster `?v=` is now read dynamically from `manifest.json` (`2.0.0`), with a parity check against `CARD_VERSION` in `delonghi-coffee-card.js`.
- **Home Assistant Integration Tests:** Added `pytest-homeassistant-custom-component` tests covering config flow (login, invalid credentials, reauth), entry setup/unload, and service lifecycle, integrated into GitHub Actions CI. CI now runs on Python 3.14 with `pytest-homeassistant-custom-component==0.13.375` (Home Assistant `2026.10.4`).

---

## [1.x] Summary

- **1.9.0:** Smooth `requestAnimationFrame` pour fill & meniscus, centered SVG card geometry, offline card state, and TCP keepalive (`20s/10s/3`) on the upgraded LAN2LAN WebSocket socket.
- **1.8.0 – 1.8.1:** In-display TFT alarms with pulsing borders, refined cup/glass vessel shapes, 2-phase milk/coffee pouring animations, animated README demo GIF, and localized German drink names in HA `select`/`sensor` entities.
- **1.7.0 – 1.7.3:** Eletta Ultra glass fascia & brushed metal strip UI, 3-phase TFT display (heating/rinsing/brewing), full DE/EN localization, and drink carousel sorted by recently/most-brewed counts.
- **1.6.0 – 1.6.8:** Built-in `custom:delonghi-coffee-card` Lovelace resource, swipeable drink carousel, progressive glass fill, Android WebView scroll-reset fix, and Idle-only drink selection lock.
- **1.5.0:** Added `select.recipe`, `select.profile`, `button.brew`, and `button.stop_brew` entities.
- **1.4.0 – 1.4.1:** Remote brewing (`BeverageRequest`), persistent `/ws/lan2lan` listener with live `StatusService` frames, and brew services.
- **1.3.0:** `DrinkVisibility` shadow support, 64 Eletta Ultra (`ECAM47080`) recipe names, and `BrewingStatisticsTotals` sensors.
- **1.2.0:** Hybrid LAN2LAN + Cloud MQTT power switch (`TurnOnOff`) and removal of non-working `MachineSettings` shadow writes.
- **1.0.x – 1.1.0:** Initial Coffee Lounge (Daedalus) integration with Gigya passwordless JWT rotation, AWS IoT Core MQTT5 push telemetry, diagnostics, and BLE pairing.
