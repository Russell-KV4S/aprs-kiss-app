# Android Auto, Messaging Replies & Battery Optimizations (`feat/android-auto`)

This branch adds Android Auto support, rich `MessagingStyle` message notifications, RadarScope-style NEXRAD radar products, and a full set of Android battery optimizations on top of `upstream/main`.

## 1. Android Auto Car App & Loopback Bridge

- **Car App Service (`packaging/android/car/`)**:
  - `AprsCarAppService` + `AprsMapSurfaceRenderer` render a `NavigationTemplate` map with dark-tinted OpenStreetMap tiles, an offline tactical grid fallback, configurable 5–50 mi range rings (default 15 mi), heard station markers, pan/zoom/recenter, and radar overlay.
  - `CarStationsScreen` (Recent / Closest sort), `CarStationDetailScreen` (`ACTION_NAVIGATE`, Message, Show on Map), `CarMessagesScreen`, `CarChatScreen`, `CarComposeScreen` (`SearchTemplate` voice/keyboard compose + quick replies), `CarRadarScreen`, and `CarSettingsScreen`.
- **Loopback Bridge (`src/aprs_kiss_core/car_bridge.py`)**:
  - `CarBridgeServer` listens on `127.0.0.1:0` with a per-run bearer token written to `car_bridge.json`, wired through `App.start()`, `shutdown()`, `apply_config()`, and `_on_event()`.
- **Template Patching (`packaging/android/patch_template.py`)**:
  - Patches Flet 1.1.2's `build.gradle.kts`, `AndroidManifest.xml`, and `MainActivity.kt`, and copies `car/*.kt` with package substitution.

## 2. Notifications & RadarScope Products

- **Text-Message Notifications (`MessageNotificationHelper.kt`, `MessageReplyReceiver.kt`, `src/aprs_kiss_app/android_notify.py`)**:
  - Per-callsign `MessagingStyle` notifications with `RemoteInput` voice/inline reply, `SEMANTIC_ACTION_MARK_AS_READ`, `CarAppExtender`, and `open_conversation` deep-linking.
- **RadarScope-Style Radar (`src/aprs_kiss_core/radar.py`, `src/aprs_kiss_core/nexrad_sites.json`)**:
  - Supports 7 NEXRAD products (`n0q`, `n0b`, `n0u`, `n0s`, `hsr`, `eet`, `n1p`) using a bundled 160-site WSR-88D nearest-site lookup, exposed in both the main map (`views/map.py`) and Android Auto settings (`views/settings.py`, `CarRadarScreen.kt`).

## 3. Android Battery Optimizations

- **Android Auto & Renderer**:
  - `CarBridge.kt` uses a bounded `Executors.newFixedThreadPool(4)` and skips `mainHandler.post` when no Car listeners are attached; `car_bridge.py` caches the pyjnius `CarBridge` class and `App._notify_car_soon()` skips scheduling when no Car screen is active (throttling routine packet updates to `1.5 s` while keeping urgent message/config updates at `0.35 s`).
  - `CarMapScreen.kt` and `CarStationsScreen.kt` throttle routine packet refreshes to `1.5 s` and coalesce overlapping HTTP fetches; `CarMessagesScreen.kt` and `CarChatScreen.kt` filter out non-message events (`CarBridge.isMessageReason()`).
  - `AprsMapSurfaceRenderer.kt` debounces tile redraws (`100 ms`) and enforces a `60 s` per-tile failure cooldown (`failedUntil`).
- **GPS & Wake/Wi-Fi Locks (`src/aprs_kiss_app/phone_gps.py`)**:
  - Passive `LOWEST` / `600 s` stream when `gps_source != "phone"` (PR #45) or when `needs_background_fixes()` is false.
  - `MEDIUM` (`PRIORITY_BALANCED_POWER_ACCURACY`) at `30 s` in background calm mode when drive detection, beacons, or TAK need fixes; `HIGH` at `10 s` while tracking or navigating; `GeolocatorAndroidConfiguration` with `20 s` calm / `10 s` guiding intervals in Android foreground-only mode; stops off-screen stream when `run_background=False` and nothing needs it.
  - Background Wi-Fi lock held only for remote TCP TNC, remote TAK/multicast, or LAN API (`needs_wifi_lock()`).
- **Transports & Background Loops**:
  - `connection.py` + `ble_kiss.dart`: exponential backoff (`2 s`–`60 s`) for unreachable `bt`/`ble` TNCs and skipping Android's 10 s unfiltered BLE scan in `_find()`.
  - `android_usb.py`: `READ_TIMEOUT_MS = 1500` and reused `_read_buf` in `UsbSerial.read()`.
  - `app.py`, `views/map.py`, `engine.py`, `takgate.py`, `sounds.py`: no UI drawing while `screen_hidden()` (PR #46); skip `_schedule_flush()` when hidden without navigation; skip mobile `backup_ui.daily()` and `desktop_prefers_dark()` polling; `RESUME_GRACE` sleep in background `_watch_internet()`; event-driven `MapView._watch_camera()`/`_watch_radar()`, `Engine._tracker_loop()`, `Engine._bulletin_loop()`, and `TakGateway._loop()`; `_heard_dirty` flag for `heard.json`; pause `_watch_loop()` while hidden; `ReleaseMode.RELEASE` for mobile `Sounds`.

## 4. Verification Status

- **Automated**:
  - Full Python unit suite on `feat/android-auto`: `596` run, `2` skipped, `1` expected Windows NTFS failure (`test_server.PasswordTest.test_file`).
  - GitHub Actions `Release packages` (`release.yml`) `android` job succeeded on `a9d5496` (`https://github.com/Russell-KV4S/aprs-kiss-app/actions/runs/47028454833`).
- **Pending On-Device Checks** (not yet run on physical hardware):
  1. Enable *Keep running in the background*, lock the screen 15–30 min, and verify the notification stays, RF/APRS-IS packets keep arriving, and map/badges catch up on unlock.
  2. Toggle the tracker on/off and verify fixes continue; verify `Sounds` beep playback with `ReleaseMode.RELEASE`.
  3. Test Android Auto on a head unit / DHU (map pan/zoom, station throttling, message notifications/replies, radar overlay).
  4. Optionally profile with `adb shell dumpsys batterystats` and evaluate replacing the permanent `PARTIAL_WAKE_LOCK` in `phone_gps.py` with native `AlarmManager` wakeups.
