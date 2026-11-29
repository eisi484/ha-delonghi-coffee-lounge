# De'Longhi Daedalus / My Coffee Lounge Protocol Notes

Technical findings verified directly against a live **De'Longhi Eletta Ultra (`ECAM47080`)** running:

- `FWWiFiVersion`: `1.1.25`
- `DLAWSAgentVersion`: `1.0.9`
- Cloud / app ecosystem: Gigya (`EU` pool) + AWS IoT Core (`dlg-prod-token-authorizer`)

Cross-checked with public community protocol research from `sk7n4k3d/delonghi-ha` (`delonghi_daedalus` + `docs/daedalus-beverage-research.md`) and `FA9US/mycoffeeHASS`.

---

## 1. Hardware & Local Network Surface (`lan2lan`)

- The Wi-Fi module runs an **ESP32** with Espressif **ESP-IDF** (`esp_http_server`), speaking to the coffee machine mainboard over an internal link.
- A port scan (`22, 23, 53, 80, 443, 1883, 3232, 5000, 5353, 8000, 8080, 8443, 8883, 9000`) shows **only TCP port `443`** open on the appliance's LAN IP.
- HTTPS requests to other paths (`/`, `/ws`, `/status`, `/info`, `/health`, `/version`) return ESP-IDF's default 404:
  `HTTP/1.1 404 Not Found` — `Nothing matches the given URI`.
- TLS on port `443` negotiates TLS 1.2 with a self-signed certificate (`CN=AWS IoT Certificate`).
- `GET /ws/lan2lan` upgrades cleanly to `HTTP/1.1 101 Switching Protocols`.

---

## 2. `/ws/lan2lan` Authentication & Framing Quirks

- **Case-sensitive `auth` vs `AUTH`:**
  - Sending `{"Message":"AUTH","SerialNo":"<serial>","AuthToken":"<jwt>"}` returns `{"Message":"AUTH","Response":"UNAUTHORIZED"}` on `DLAWSAgent 1.0.9`, and the socket rejects subsequent auth attempts.
  - Opening a **fresh** WebSocket connection and sending lowercase `"auth"` succeeds immediately:
    ```json
    {"Message": "auth", "Response": "OK", "ConnectionId": 1}
    ```
    `ConnectionId` increments monotonically per ESP32 boot (`1`, `2`, `3`, ...).
- **WebSocket-level `PING` (`0x9`) drops the socket:**
  - Sending a WebSocket PING control frame causes the ESP32 server to close the TCP/TLS connection immediately (`EOFError` / hangup). Any client (`aiohttp`) connecting to `/ws/lan2lan` must disable automatic WebSocket heartbeats (`heartbeat=None`).
- **Passive idle sockets vs. active `StatusService` pushes:**
  - Keeping an idle `/ws/lan2lan` socket open passively across `Standby -> Initialization -> Busy` emits **zero** broadcast frames.
  - During an **active command** on `/ws/lan2lan` (verified live on `BeverageRequest`), `DLAWSAgent` *does* emit unsolicited **`StatusService`** frames alongside the command reply:
    ```json
    {"Message": "StatusService", "Response": "{\"CurrMode\":7,\"CurrFuncProgress\":4,\"ExitBeverageWithError\":false,\"BeverageDispensing\":0,\"accessories\":{\"None\":true,...},\"peripherals\":{\"Switch\":false,...},\"alarms\":{\"TankLevel\":false,...},\"StepDescr\":\"Grinding\",\"Status\":\"Busy\"}"}
    ```
    Note that `"Response"` inside `StatusService` is a **JSON-encoded string** matching `MachineStatus.reported` (not a nested JSON object). `lan.py` decodes this via `parse_status_service()` and immediately dispatches it into `self.data["status"]`.
- **No read-only status/telemetry queries:**
  - Probing 63 read-only/diagnostic message names (including all AWS IoT shadow names `MachineStatus`, `MachineCapabilities`, `MachineSettings`, `BrewingStatisticsTotals`, `BeanSystems`, `Schedules`, plus `PING`/`ping`, `Heartbeat`, `KeepAlive`, `GetStatus`/`status`, `GetShadow`, `Subscribe`, `Hello`, `Info`, `Version`, `Diag`, `Monitor`, `MonitorParameter*`, `GetBeverages`, `GetProfiles`, `GetAlarms`, `Telemetry`, `Echo`, and `AppId: "MCL"` variants) all returned:
    ```json
    {"Message": "<name>", "Response": "NOT IMPLEMENTED"}
    ```

---

## 3. Power Control (`MachineUI`) — Live Verified

Both explicit power states were verified end-to-end on the `ECAM47080`:

| Action | Request JSON | Machine Reply | Observed Machine Transition (`MachineStatus`) |
|---|---|---|---|
| **Power OFF (Standby)** | `{"AppId":"MCL","Message":"MachineUI","TurnOnOff":1,"RequestId":"<str>","ConnectionId":<int>}` | `{"Message":"MachineUIResponse","Response":"OK","OperationId":1,"AppId":"MCL","RequestId":"<str>","TurnOnOff":1}` | `Idle` -> `Busy` (`CurrMode: 2`) -> `Standby` |
| **Power ON (Warm-up)** | `{"AppId":"MCL","Message":"MachineUI","TurnOnOff":2,"RequestId":"<str>","ConnectionId":<int>}` | `{"Message":"MachineUIResponse","Response":"OK","OperationId":2,"AppId":"MCL","RequestId":"<str>","TurnOnOff":2}` | `Standby` -> `Initialization` -> `Busy` (`CurrMode: 1`) |

### Important Safety Findings

1. **Missing `TurnOnOff` crashes/reboots the ESP32:**
   - Sending `{"ConnectionId":3,"RequestId":41,"Message":"MachineUI","AppId":"MCL"}` *without* `"TurnOnOff"` did not return `"NOT IMPLEMENTED"`. The WebSocket stopped answering subsequent frames, the LAN IP briefly became unreachable (`No route to host`), cloud presence re-registered `ONLINE`, and the next `auth` reset `ConnectionId` back to `1` — indicating an ESP32 crash/watchdog reboot.
   - `lan.py` therefore validates `TurnOnOff in (1, 2)` and non-empty string `RequestId` before serializing any frame.
2. **Never toggle & never retry uncertain outcomes:**
   - Always send explicit `1` (Standby/Off) or `2` (On).
   - Once a `MachineUI` frame is on the wire, if confirmation times out or the socket closes, do not auto-retry or fall back to cloud MQTT (matching `FA9US/mycoffeeHASS`), avoiding duplicate warm-up/rinse cycles.
3. **Cloud MQTT Command Fallback:**
   - Topic: `<machineName>/commands/request` (same `MachineUI` JSON without `ConnectionId`), QoS 1, `retain=False`, MQTT5 **`MessageExpiryInterval = 15` seconds** so stale wake commands expire instead of firing unexpectedly after reconnects.
   - Replies arrive on `<machineName>/commands/response` (`Message == "MachineUIResponse"`, matching `RequestId`, `Response == "OK"`).

---

## 4. AWS IoT Core Policy & Why `MachineSettings` Shadow Writes Fail

- Endpoint: `a2612mo23mfrw1-ats.iot.eu-central-1.amazonaws.com:443` (MQTT5 over WSS, custom authorizer `dlg-prod-token-authorizer`).
- Live `SUBACK` permissions observed for an owner Gigya JWT:
  - **Allowed (`0x00`):**
    - `$aws/things/<thing>/shadow/name/MachineStatus/...` (`get/accepted`, `update/accepted`, `update/documents`, `update/delta`)
    - `$aws/things/<thing>/shadow/name/MachineCapabilities/...`
    - `$aws/things/<thing>/shadow/name/MachineSettings/...` (`get/accepted`, `get/rejected`, `update/accepted`, `update/rejected`, `update/documents`, `update/delta`)
    - `$aws/things/<thing>/shadow/name/BrewingStatisticsTotals/get/{accepted,rejected}`
    - `$aws/things/<thing>/shadow/name/DrinkVisibility/get/{accepted,rejected}` (confirmed live on `ECAM47080`: returns active/hidden recipe ID map `{"id_1": 1, ..., "id_235": 0}`)
    - `<thing>/commands/response`
  - **Absent (`404 No shadow exists`) on `ECAM47080`:**
    - `BeanAdaptSystem`, `BrewingStatisticsUser`, `Schedules`, `BeanSystems`
  - **Denied (`0x87`):**
    - `<thing>/commands/request` (write-only for clients; cannot eavesdrop)
    - Wildcards `$aws/things/<thing>/#`, `<thing>/commands/#`, `$aws/things/<thing>/shadow/name/MachineStatus/#`
- **Why writable `MachineSettings` switches/selects snapped back (removed in `v1.2.0`) & why `Edit*` settings commands are unsupported on `ECAM47080`:**
  - Inspecting the live `MachineSettings` shadow (`version: 3103`) confirmed `"state"` contains **only `"reported"`** — no `"desired"` or `"delta"` section at all, even after HA UI toggles.
  - Publishing an idempotent no-op `{"state":{"desired":{"Editable":{"CoffeeTemp":1}}}}` to `$aws/things/<thing>/shadow/name/MachineSettings/update` while subscribed (`0x00`) to `update/accepted`, `update/rejected`, and `update/documents` produced **no shadow update reply**.
  - Static analysis of `My Coffee Lounge 1.5.0` (`libapp.so`) surfaced `EditCoffeeTemperature`, `EditWaterHardness`, `EditAutoOff`, and `SetProfile`, which apply to newer/other De'Longhi models. Live no-op testing on `ECAM47080` returned **`"Response": "NOT IMPLEMENTED"`** on `/ws/lan2lan` and **`"Response": "notImplemented"`** on AWS IoT `commands/request` for all four, matching the fact that the official app itself does not expose writable machine settings for the `ECAM47080`.
  - All `MachineSettings` fields therefore remain strictly read-only via `sensor` and `binary_sensor`.

---

## 5. Why "Local Cloud" Emulation Isn't Drop-In

- The ESP32 connects to AWS IoT Core over TLS with Amazon Root CA verification (plus device mTLS credentials provisioned during BLE setup), so router/DNS spoofing alone cannot redirect cloud traffic to a self-signed local broker.
- Hybrid operation — **local `/ws/lan2lan` for low-latency commands** + **AWS IoT MQTT5 for shadow telemetry & cloud command fallback** — works without opening the appliance.

---

## 6. Remote Brewing (`BeverageRequest`) — Live Verified (`v1.4.0`)

Verified live on `ECAM47080` (`wss://<lan_ip>:443/ws/lan2lan`, machine `Idle`, Espresso `RecipeId: 1`):

- **Brew request (`LAN2LAN` omits nothing; Cloud MQTT omits `ConnectionId`):**
  ```json
  {
    "AppId": "MCL",
    "Message": "BeverageRequest",
    "RequestId": "<alnum>",
    "RecipeId": 1,
    "BeverageId": 1,
    "ProfileId": 1,
    "Custom": false,
    "Save": false,
    "StopStep": 0,
    "StopBrew": false,
    "beverageParameters": {"Water": 40, "Aroma": 4},
    "ConnectionId": 1
  }
  ```
- **Observed `OK` response + immediate machine transition:**
  ```json
  {
    "Message": "BeverageRequestResponse",
    "Response": "OK",
    "OperationId": 1,
    "AppId": "MCL",
    "RequestId": "<alnum>",
    "ProfileId": 1,
    "RecipeId": 1,
    "ErrorDescription": ""
  }
  ```
  Followed immediately by a `StatusService` frame reporting `"StepDescr": "Grinding"` and `"Status": "Busy"` while `MachineStatus` on AWS IoT transitioned simultaneously.
- **Observed `KO` rejection (e.g. `StopBrew: true` while in `Standby`):**
  ```json
  {
    "Message": "BeverageRequestResponse",
    "Response": "KO",
    "AppId": "MCL",
    "RequestId": "<alnum>",
    "ProfileId": 1,
    "RecipeId": 1,
    "ErrorDescription": "generic alarm"
  }
  ```
- **Accessory & parameter constraints (`ContentStack SKU 0132250242`):**
  - Recipes without `Accessory` brew via the standard coffee spout (`None` or any state).
  - `Accessory = 1` (`16` Hot Water, `22` Tea) requires `accessories.Water == true` (`WaterSpout`).
  - `Accessory = 2` (Hot Milk / LatteCrema Hot recipes) requires `accessories.IDFHot == true`.
  - `Accessory = 6` (Cold Milk / Iced / Cold Brew Milk recipes) requires `accessories.IDFCold == true`.
  - All 64 built-in `ECAM47080` default values (`Water`, `WaterQty2`, `MilkQty`, `Aroma`) and safe min/max bounds are enforced in `statistics.py` (`ELETTA_ULTRA_RECIPE_SPECS`) before dispatching `BeverageRequest`.

---

## 7. Unverified App Protocol Strings (`My Coffee Lounge 1.5.0` `libapp.so`)

- **Untested on `ECAM47080`:** `ServiceRequest`, `ResetRecipeRequest`, `SetCustomRecipe` / `SetCustomRecipeRequest`, `SetProfileRecipe` / `SetProfileRecipeRequest`, `WriteUserProfileRequest` / `DeleteUserProfileRequest`.
- **Cloud environment note:** Static strings also list fallback EU/US IoT Core hosts and REST API stages (`dlg-qlt`, `dlg-dev`), though `ECAM47080` EU production traffic uses `8q8c9xktb0...` and `a2612mo23mfrw1-ats...`.
- **Warning against static-only inversions:** Static notes from `libapp.so` sometimes listed `TurnOnOff: 1` as ON and `2` as OFF; live `ECAM47080` execution proves **`1 = OFF (Standby)`** and **`2 = ON (Warm-up)`**. Always verify state transitions against live telemetry before shipping new active commands.

---

## 8. Verified `ECAM47080` (`SKU 0132250242`) Drink ID Catalog

Cross-referencing the live `DrinkVisibility` + `BrewingStatisticsTotals.Recipes` shadows with De'Longhi's public ContentStack `prod_drink` CMS entries for `ECAM47080` (`0132250242`) confirms all **70** recipe IDs (`64` built-in drinks + `6` custom slots `230–235`; see `statistics.py` for the full dictionary):

- **Hot Coffee & Classics (`1–40`):** `1` Espresso, `3` Long (also UI-labeled Filter Coffee on some SKUs), `4` 2x Espresso, `5` Doppio+, `6` Americano, `7` Cappuccino, `8` Latte Macchiato, `9` Caffè Latte, `10` Flat White, `11` Espresso Macchiato, `12` Hot Milk, `13` Cappuccino Doppio, `15` Cappuccino Mix, `16` Hot Water, `20` Espresso Lungo, `22` Tea, `23` Coffee Pot, `24` Cortado, `27` Brew Over Ice, `28` Verlängerter, `29` Café con Leche, `30` Café au Lait, `31` Galão, `32` Drip Style, `33` Caffè Crema, `34` Red Eye, `35` Black Eye, `36` Espresso Intenso, `37` Ristretto Napoletano, `38` Babyccino, `39` Milchkaffee, `40` Koffie Verkeerd
- **Iced (`50–57`):** `50` Iced Americano, `51` Iced Cappuccino, `52` Iced Latte Macchiato, `53` Iced Cappuccino Mix, `54` Iced Flat White, `55` Iced Cold Milk, `56` Iced Caffè Latte, `57` Over Ice Espresso
- **Mug Hot (`80–87`):** `80` Mug Americano, `81` Mug Cappuccino, `82` Mug Latte Macchiato, `83` Mug Caffè Latte, `84` Mug Cappuccino Mix, `85` Mug Flat White, `86` Mug Hot Milk, `87` Mug Coffee
- **Mug Iced (`100–107`):** `100` Mug Iced Brew Over Ice, `101` Mug Iced Americano, `102` Mug Iced Cappuccino, `103` Mug Iced Latte Macchiato, `104` Mug Iced Caffè Latte, `105` Mug Iced Cappuccino Mix, `106` Mug Iced Flat White, `107` Mug Iced Cold Milk
- **Cold Brew & Cold Brew Mug (`120–124`, `140–142`):** `120` Cold Brew Coffee, `121` Cold Brew Coffee Essence, `122` Cold Brew Coffee Pot, `123` Cold Brew Latte, `124` Cold Brew Cappuccino, `140` Cold Brew Mug, `141` Cold Brew Latte Mug, `142` Cold Brew Cappuccino Mug
- **Custom Recipe Slots (`230–235`):** `230–235` `CustomBev1–CustomBev6` (matching `MachineCapabilities.CustomizedDrinks = 6`)

---

## 9. App Native Client Findings (`WebSocketClient.java` / `libapp.so` v2)

Cross-checking `My Coffee Lounge 1.5.0` (`WebSocketClient.java`, `AWSCloudApplianceConnection.java`, `libapp.so`) against live `ECAM47080` (`DLAWSAgent 1.0.9`) telemetry:

- **LAN Discovery:** Confirmed **no mDNS, UDP broadcast, or BLE scan** is used for LAN discovery — the app exclusively connects to `wss://<LanIpAddress>:443/ws/lan2lan` from the AWS shadow/API.
- **Persistent WebSocket & Keepalive:** `WebSocketClient.java` keeps a **single persistent WebSocket** open (relying on TCP keepalive only, never sending WS-level `PING` frames) and wraps incoming `StatusService` JSON strings (`Response: "{...}"`) directly into `{"state": {"reported": <inner>}}` shadow updates.
- **Static vs. Live Wire Format Differences on `ECAM47080` (`DLAWSAgent 1.0.9`):**
  - Command replies on `ECAM47080` use dedicated `*Response` message names (`MachineUIResponse`, `BeverageRequestResponse`), while **unsupported** commands echo the request's `Message` with `"Response": "NOT IMPLEMENTED"`.
  - `StatusService` on `ECAM47080` delivers `StepDescr` as a **string** (`"Grinding"`, `"Unknown"`) and `CurrMode` as an **integer** (`1` = power on, `2` = power off, `7` = `Idle` / active mode).
- **Live-Verified Unsupported Commands on `ECAM47080` (`DLAWSAgent 1.0.9`):**
  - `ServiceRequest` (`{"AppId":"MCL","Message":"ServiceRequest","Type":"Rinse","RequestId":"..."}`) returned **`{"Message": "ServiceRequest", "Response": "NOT IMPLEMENTED"}`** over `/ws/lan2lan`, matching `EditCoffeeTemperature`, `EditWaterHardness`, `EditAutoOff`, and `SetProfile`.
  - Follow-up inspection of `en-US.json` and `libapp.so` confirms the official app itself exposes no manual Rinse/Clean/Descale/Drain button in settings/health menus (only a `Smart Rinsing` pre-brew prompt on `"cold rinse needed"` / `"hot rinse needed"`). Maintenance routines on `ECAM47080` are therefore hardware-display only.
  - **Display-only maintenance pre-warnings (`v1.5.0` live observation):** Yellow pre-warnings on the touchscreen (*"Entkalkung: Bald"* at `DecalPerc = 98%` and *"Maschinenreinigung: Benötigt"* with the *"Später"* button) do **not** set `alarms.Descale`, `alarms.Clean`, or `alarms.BrewUnitClean` to `true` in `MachineStatus` (`Descale` triggers only upon reaching `100%`), so remote brewing remains unblocked while those reminders are dismissible.
- **Candidate Commands & Fields Not Yet Tested Live on `ECAM47080`:**
  - **Recipes & Profiles:** `SetProfileRecipe` / `SetProfileRecipeRequest`, `SetCustomRecipeRequest` (`RecipeId` `230–235`), `ResetRecipeRequest`, `WriteUserProfileRequest`, `DeleteUserProfileRequest`.
  - **Extended `BeverageRequest.beverageParameters`:** `size` (`size_step_small`..`extra_large`), `CoffeeTemperature` (int), `Granulometry` (int), `MilkFoam` (int `0–2`), `ExtraShotEnabled` (bool), `Double` (bool), `Inversion` (bool). (`CoffeeCreaminess` is absent in `libapp.so` v1.5.0.)
  - **Observed `CurrMode` integers on `ECAM47080`:** `0` (`Standby`), `1` (`TurningOn` / warm-up), `2` (`TurningOff` / standby transition), `7` (`Idle` / active brewing).
