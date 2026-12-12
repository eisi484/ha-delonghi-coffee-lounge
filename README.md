<p align="center">
  <img src="custom_components/delonghi_coffee/brand/logo.png" width="180" alt="De'Longhi Coffee Lounge Integration Logo" />
</p>

# De'Longhi Coffee Lounge Integration for Home Assistant

[![hacs_badge](https://img.shields.io/badge/HACS-Custom-orange.svg)](https://github.com/hacs/default)
[![GitHub release](https://img.shields.io/github/v/release/eisi484/ha-delonghi-coffee-lounge?include_prereleases)](https://github.com/eisi484/ha-delonghi-coffee-lounge/releases)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Donate PayPal](https://img.shields.io/badge/Donate-PayPal-0079C1.svg?logo=paypal)](https://paypal.me/eisi484)

Custom integration for Home Assistant providing real-time AWS IoT Core shadow telemetry, brewing statistics, BLE pairing, and **verified local LAN2LAN + Cloud MQTT power & remote brew control** for De'Longhi coffee machines using the **My Coffee Lounge** (Daedalus) platform — tested live on a **De'Longhi Eletta Ultra (`ECAM47080`)**.

> [!NOTE]
> Telemetry is pushed via a persistent **AWS IoT Core MQTT5** connection (plus live `StatusService` WebSocket frames during active LAN commands — no polling delay). Power **ON / OFF** and **`brew` / `stop_brew`** commands use **local `/ws/lan2lan` first** when the machine's LAN IP is reachable, and automatically fall back to **AWS IoT MQTT (`commands/request`)** with a 15-second message expiry. See [Protocol Notes](docs/PROTOCOL_NOTES.md) for hardware & protocol research details.

---

## ✨ Features

- ☕ **Verified Remote Brewing (`delonghi_coffee.brew` & `delonghi_coffee.stop_brew`, `v1.4.0`):** Start any of the **64** built-in Eletta Ultra recipes by name or ID (with optional `water`, `water_qty2`, `milk`, `aroma`, `length_index`, `profile_id`, `save`) or abort an active brew via local `/ws/lan2lan` first (cloud MQTT fallback), with pre-brew checks for `Idle` status, blocking alarms, safe parameter ranges, and required hot/cold milk carafe or hot-water spout accessories.
- 🎨 **Built-in Lovelace Custom Card (`custom:delonghi-coffee-card`, `v1.8.0`):** Automatically registered Eletta-Ultra-inspired card with piano-black glass fascia, brushed metal strip, 4.3" TFT display, recently/most-brewed drink carousel, 2-phase milk/coffee pouring animations, in-display pulsing alarms, and `DE`/`EN` localization.
- 🔌 **Verified Power Control (`switch.power`):** Explicit Power ON (`TurnOnOff: 2`) and Standby/OFF (`TurnOnOff: 1`) over local **`wss://<lan_ip>:443/ws/lan2lan`** with automatic **AWS IoT MQTT** fallback (`<machineName>/commands/request`, `MessageExpiryInterval = 15s`, reply check on `commands/response`, no blind retries or toggles).
- ⚡ **Real-Time Telemetry (Push):** Immediate shadow updates via persistent AWS IoT MQTT5 push connection (`awscrt`).
- 🔐 **Passwordless Session Rotation:** Authenticates once via Gigya (`EU`, `EU_US`, `CH` pools) and stores only `sessionToken` + `sessionSecret` (`accounts.getJWT`, 90-day JWT rotation) — your password is never persisted in Home Assistant.
- 📊 **Telemetry, Maintenance & Brewing Statistics Sensors:** Machine status, dispensing progress, lifetime water volume (with configurable flowmeter calibration), descale/filter/grounds levels & counts, plus optional `BrewingStatisticsTotals` (total brews, stopped, errors, hot/cold, time-of-day buckets, and per-recipe counters).
- 🚨 **44 Binary Sensors & Alarms:** Machine alarms, peripherals, LatteCrema/accessory detection, read-only settings flags, and cloud connectivity.
- 🔵 **Bluetooth LE (BLE) Pairing Service:** Built-in `delonghi_coffee.ble_pair` service to provision unconfigured or Wi-Fi-reset machines.
- 🛡️ **Redacted Diagnostics:** Safe Home Assistant diagnostics download scrubbing JWTs, session secrets, emails, and serials.

---

## 🎨 Custom Dashboard Card (`custom:delonghi-coffee-card`)

<p align="center">
  <img src="docs/card-demo.gif" width="400" alt="De'Longhi Eletta Ultra Custom Card Live Demo (Idle, Heating, Rinsing, 2-Phase Brewing, Display Alarm)" />
</p>

The integration automatically registers `/delonghi_coffee_frontend/delonghi-coffee-card.js` as a Lovelace module resource (Storage mode) and provides an animated Eletta-Ultra-inspired card:

- **Piano-Black Glass Fascia & Brushed Metal Strip:** Color-coded **LatteCrema (`HOT` / `COOL`) ring** (dimmed in standby, white when idle without carafe, blue for cold carafe, red for hot carafe), touch **Power** & **Brew/Stop** buttons on the right, and a realistic brushed-metal accent strip (`silber`, `titan`, or `schwarz` variant).
- **4.3" TFT Display & Smart Drink Carousel:** Swipeable drink carousel inside the TFT display with distinct vessel shapes (**espresso cup**, **coffee cup**, **wide cappuccino cup**, **tall latte/iced glass**), automatically sorted by **recently brewed** and **most-brewed** drinks (`recipe_counts`), plus profile switching (`P1`–`P6`) via the top-left avatar.
- **3-Phase Process & 2-Phase Milk/Coffee Pouring:** Visualizes **Heating** (glow & heat waves), **Rinsing** (blue streams into the drip tray), and **Brewing** (progressive glass filling with dynamic stream length, surface splash, steam, and **Phase 1/2 Milk foam → Phase 2/2 Espresso** for milk drinks).
- **In-Display Alarms & Maintenance:** Critical and maintenance alerts (water tank empty, grounds full, beans empty, descaling/cleaning needed) appear directly inside the TFT display with custom icons and a pulsing red/amber border, while bottom meters track **Descaling**, **Filter**, and **Grounds** (`%`).
- **Auto-Localized (`DE` / `EN`) & Zero-Config:** Adapts drink names (e.g., *Filterkaffee*, *To Go*, *Heißwasser*) and UI strings to Home Assistant's language and auto-detects all entities via `getStubConfig`.

---

## 🛠️ Installation via HACS (Recommended)

1. Make sure [HACS](https://hacs.xyz/) is installed in your Home Assistant instance.
2. Open **HACS** in Home Assistant.
3. Click the **3 dots** in the top-right corner and choose **Custom repositories**.
4. Add the repository URL:
   ```text
   https://github.com/eisi484/ha-delonghi-coffee-lounge
   ```
   Category: **Integration**
5. Click **Add**, search for **De'Longhi Coffee Lounge**, and click **Download**.
6. Restart Home Assistant.

---

## ⚙️ Setup & Options

1. Navigate to **Settings → Devices & Services → Add Integration**.
2. Search for **De'Longhi Coffee Lounge**.
3. Sign in with your **My Coffee Lounge** email & password (only used once to obtain a Gigya session token/secret; password is discarded immediately).
4. Under **Configure** on the integration entry, you can optionally adjust:
   - **Enable brewing statistics (`BrewingStatisticsTotals` shadow)**
   - **Water flowmeter calibration (`pulses per liter`, default `2500`)**
   - **Reset pinned LAN TLS certificate** *(clears the stored TOFU fingerprint after a firmware update or mainboard replacement)*

> [!TIP]
> **Upgrading to v2.0.0:** `v2.0.0` introduces **TOFU LAN TLS certificate pinning** for `/ws/lan2lan` (the machine's SHA-256 certificate fingerprint is pinned automatically on the first successful LAN auth). If the machine's certificate changes later (e.g. after a firmware update or board swap), Home Assistant raises a Repair issue and falls back to Cloud MQTT until you reset the pin under **Settings → Devices & Services → De'Longhi Coffee Lounge → Configure**. See [CHANGELOG.md](CHANGELOG.md) for full details.
>
> **Upgrading from v1.0.x / v1.1.0:** Writable settings controls (`select.*` and `UserConf` `switch.*` entities) were removed in `v1.2.0` after live testing proved `MachineSettings/update` (`state.desired`) is not accepted/applied by Daedalus machines (see [Protocol Notes](docs/PROTOCOL_NOTES.md#4-aws-iot-core-policy--why-machinesettings-shadow-writes-fail)). All setting values remain available read-only under **Sensors** and **Diagnostic Binary Sensors**. Old unavailable entities can be deleted from the HA Entity Registry after updating.

---

## 📖 Entity Reference

### 🔌 Switch, Select & Button Entities (5 Control Entities)
| Entity (`translation_key`) | Description |
|---|---|
| `switch.power` (*Power* / *Ein / Aus*) | Explicit Power ON (`TurnOnOff=2`) and Standby (`TurnOnOff=1`). Prefers local `/ws/lan2lan`, falls back to AWS IoT `commands/request` if LAN is unreachable. Guards against switching during active `Busy`/`Initialization` states or when `DisableTurnON` is enabled. |
| `select.recipe` (*Recipe* / *Getränk*) | Single dropdown listing the active beverages from `DrinkVisibility` (falling back to all 64 built-in Eletta Ultra recipes). Restores your last selection across restarts. |
| `select.profile` (*Profile* / *Profil*) | User profile selector (`1`–`6`, capped by `MachineCapabilities.UserProfiles`). |
| `button.brew` (*Brew* / *Zubereiten*) | Starts brewing the selected `select.recipe` for `select.profile` after running all `Idle`, alarm, and milk/water accessory checks. |
| `button.stop_brew` (*Stop brew* / *Zubereitung stoppen*) | Aborts an active dispensing cycle (`StopBrew=true`). |

---

### 📊 Telemetry & Maintenance Sensors (16 Static + Optional Statistics)
| Sensor (`translation_key`) | Unit / Values | Source |
|---|---|---|
| `status` | `Standby`, `Initialization`, `Busy`, `Idle`, … | `MachineStatus` |
| `beverage_progress` | `%` | `MachineStatus` |
| `water_volume_liters` | `L` (HA Water Dashboard compatible) | `MachineSettings.NotEditable.WaterTotQty` |
| `grounds_count` | Count | `MachineSettings.NotEditable.CoffeeGroundsCnt` |
| `water_lifetime` | Pulses | `MachineSettings.NotEditable.WaterTotQty` |
| `water_total` | Pulses (since last descale) | `MachineSettings.NotEditable.WaterCalcQty` |
| `descale_count` | Count | `MachineSettings.NotEditable.CalcTotCnt` |
| `filter_change_count` | Count | `MachineSettings.NotEditable.FilterTotCnt` |
| `descale_pct` | `%` | `MachineSettings.NotEditable.DecalPerc` |
| `grounds_pct` | `%` | `MachineSettings.NotEditable.GroundCntPerc` |
| `filter_pct` | `%` | `MachineSettings.NotEditable.FilterUsagePerc` |
| `granulometry` | `0.5` – `7.0` | `MachineSettings.NotEditable.Granulometry` |
| `coffee_temp` | `0` (`Low`), `1` (`Medium`), `2` (`High`) | `MachineSettings.Editable.CoffeeTemp` |
| `active_profile_sensor` | `1` – `N` | `MachineSettings.Editable.SetProfile` |
| `lan_ip` | IPv4 / IPv6 *(Diagnostic)* | `MachineStatus.LanIpAddress` |
| `model` | Text *(Diagnostic)* | Cloud device metadata / `MachineCapabilities` |

When **Enable brewing statistics** is active on supported machines (including `ECAM47080`), the integration also exposes:
- Totals: `brew_count` (with `extra_shot`, `aroma`, `length`, `coffee_moments`, and `clusters` attributes), `stopped_brew_count`, `brewing_error_count`
- Temperature clusters: `hot_brew_count`, `cold_brew_count`
- Time-of-day distribution: `brewing_hours` *(Diagnostic, with 3h buckets in attributes)*
- Per-recipe counters (disabled by default): all 64 named Eletta Ultra (`ECAM47080`) recipes + generic `recipe_<id>` fallback for additional IDs, each enriched with `drink_name` and `visible` attributes
- Drink catalog visibility: `visible_drinks` *(Diagnostic, with `visible_drinks` and `hidden_drinks` ID/name maps from the `DrinkVisibility` shadow)*

---

### 🚨 Binary Sensors (44 Entities)
- **Alarms (21):** `alarm_descale`, `alarm_tank_level`, `alarm_no_coffee`, `alarm_waste`, `alarm_filter`, `alarm_ground_fine`, `alarm_broken_grinder`, `alarm_brew_unit_clean`, `alarm_clean`, `alarm_drain`, `alarm_infuser`, `alarm_motor_pos`, `alarm_heater_ntc`, `alarm_bubble`, `alarm_imbocco`, `alarm_fan`, `alarm_fridge`, `alarm_general`, `alarm_ui_memory`, `alarm_wifi_down`, `alarm_tank_presence`
- **Peripherals (10):** `water_spout`, `jug`, `hot_jug`, `tank_presence`, `water_tank_low`, `drip_presence`, plus diagnostics `switch`, `grinder`, `brew_unit_down`, `brew_unit_up`
- **Accessories (6, Diagnostic):** `water_accessory`, `hot_frother`, `hot_cleaning`, `cold_frother`, `cold_cleaning`, `steam_wand`
- **Settings Read-Only Flags (6, Diagnostic):** `setting_sound`, `setting_energy_saving`, `setting_cup_warmer`, `setting_auto_off`, `setting_remote_lock`, `setting_filter`
- **Connectivity (1, Diagnostic):** `connected`

---

## ☕ Brew & Services

### `delonghi_coffee.brew` & `delonghi_coffee.stop_brew`
Starts or aborts a beverage on an `Idle` machine after verifying no blocking alarms are active and the required spout/milk carafe is attached (prefers local `/ws/lan2lan`, falls back to AWS IoT MQTT):

```yaml
service: delonghi_coffee.brew
data:
  recipe: Espresso
  water: 40
  aroma: 4
```

```yaml
service: delonghi_coffee.stop_brew
```

### `delonghi_coffee.ble_pair`

The integration also provides `delonghi_coffee.ble_pair` to pair a new or Wi-Fi-reset machine over Bluetooth LE:

```yaml
service: delonghi_coffee.ble_pair
data:
  ble_mac: "84:1F:E8:3B:9A:94"
  pin: "123456"
  ssid: "Your_WiFi_Name"
  password: "Your_WiFi_Password"
```

---

## 🔒 Architecture & Security

- **Identity & Auth:** Gigya (`accounts.eu1.gigya.com`) with passwordless `sessionToken` + HMAC `getJWT` rotation; pools `EU`, `EU_US`, and `CH` are probed automatically.
- **Cloud Telemetry & Fallback Commands:** AWS IoT Core (`a2612mo23mfrw1-ats.iot.eu-central-1.amazonaws.com:443`) over MQTT5/WSS (`dlg-prod-token-authorizer`).
- **Local Commands (`lan2lan`):** Direct TLS WebSocket (`wss://<lan_ip>:443/ws/lan2lan`). Only RFC1918/link-local IPs are accepted (`validate_lan_host` rejects public IPs, loopbacks, and hostnames before transmitting a JWT).
- **TOFU LAN Certificate Pinning (`v2.0.0`):** On the first successful `/ws/lan2lan` authentication, the machine's peer TLS certificate SHA-256 fingerprint is pinned in the config entry (`lan_cert_sha256`). Subsequent persistent and one-shot connections verify the certificate *before* sending the Gigya JWT; on mismatch, the socket is closed immediately without leaking credentials, Cloud MQTT fallback handles commands, and a Home Assistant Repair issue is created (resettable via **Configure**). See [Protocol Notes](docs/PROTOCOL_NOTES.md) for all observed protocol details and quirks.

---

## ☕ Support My Work

If you find this integration useful and would like to support my work, feel free to buy me a coffee!

[![Donate with PayPal](https://img.shields.io/badge/Buy_Me_A_Coffee-PayPal-0079C1?style=for-the-badge&logo=paypal&logoColor=white)](https://paypal.me/eisi484)

---

## 📄 License

Distributed under the [MIT License](LICENSE).

---

## ⚠️ Disclaimer & Liability Waiver

This project is an independent open-source custom integration developed for Home Assistant and is **not affiliated with, endorsed by, or associated with De'Longhi S.p.A.** or any of its subsidiaries.

"De'Longhi", "Eletta", "LatteCrema", "Coffee Lounge", and related product names or logos are trademarks or registered trademarks of De'Longhi S.p.A. All product names, trademarks, and registered trademarks used in this repository are property of their respective owners and are used solely for identification, compatibility, and educational purposes.

> [!CAUTION]
> **Use at your own risk.** Turning the appliance on or off remotely can trigger automatic hot-water rinsing cycles — always ensure the spouts and drip tray are clear before enabling remote power control. This software is provided "as is", without warranty of any kind.
