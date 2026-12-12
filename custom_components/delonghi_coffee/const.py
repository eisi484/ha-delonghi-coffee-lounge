"""Constants for the De'Longhi Coffee (Coffee Lounge / Daedalus) integration."""

from __future__ import annotations

from typing import Final

DOMAIN: Final = "delonghi_coffee"
MANUFACTURER: Final = "De'Longhi"
PLATFORMS: Final[list[str]] = ["sensor", "binary_sensor", "switch", "select", "button"]

# ---------------------------------------------------------------------------
# Gigya (SAP CDC) identity provider. Public app-wide API keys extracted from
# the My Coffee Lounge APK manifest (one per Gigya pool).
# ---------------------------------------------------------------------------
GIGYA_URL: Final = "https://accounts.eu1.gigya.com"

GIGYA_POOL_EU: Final = "EU"
GIGYA_POOL_EU_US: Final = "EU_US"
GIGYA_POOL_CH: Final = "CH"

GIGYA_API_KEYS: Final[dict[str, str]] = {
    GIGYA_POOL_EU: "4_mXSplGaqrFT0H88TAjqJuA",
    GIGYA_POOL_EU_US: "3_e5qn7USZK-QtsIso1wCelqUKAK_IVEsYshRIssQ-X-k55haiZXmKWDHDRul2e5Y2",
    GIGYA_POOL_CH: "3_WP_c8OVu_yOoqYXN3Dq-Oi7nNkbS2bwqS3rQXJ6SPkodgE4FOpyuE_UVlrCuSGEm",
}

DEFAULT_GIGYA_POOL: Final = GIGYA_POOL_EU

# Fallback TTL if an id_token lacks an `exp` claim (Gigya issues 90-day JWTs).
GIGYA_JWT_TTL_SECONDS: Final = 90 * 24 * 60 * 60
GIGYA_JWT_REFRESH_MARGIN_SECONDS: Final = 300

# Config entry keys
CONF_POOL: Final = "pool"
CONF_JWT: Final = "jwt"  # noqa: S105
CONF_SESSION_TOKEN: Final = "session_token"  # noqa: S105
CONF_SESSION_SECRET: Final = "session_secret"  # noqa: S105
CONF_MACHINE_NAME: Final = "machine_name"
CONF_SERIAL_NUMBER: Final = "serial_number"
CONF_MODEL: Final = "model"
CONF_LAN_CERT_SHA256: Final = "lan_cert_sha256"

# Options keys
CONF_ENABLE_STATISTICS: Final = "enable_statistics"
CONF_WATER_PULSES_PER_LITER: Final = "water_pulses_per_liter"
CONF_RESET_LAN_CERT: Final = "reset_lan_cert"
DEFAULT_ENABLE_STATISTICS: Final = True
DEFAULT_WATER_PULSES_PER_LITER: Final = 2500

# ---------------------------------------------------------------------------
# AWS REST API ("My Coffee Lounge" / Daedalus)
# ---------------------------------------------------------------------------
AWS_REST_URL: Final = "https://8q8c9xktb0.execute-api.eu-central-1.amazonaws.com/dlg-prod"
AWS_REST_SOURCE_HEADER: Final = "mycoffeelounge"

# ---------------------------------------------------------------------------
# AWS IoT Core — persistent MQTT5 push connection
# ---------------------------------------------------------------------------
MQTT_ENDPOINT: Final = "a2612mo23mfrw1-ats.iot.eu-central-1.amazonaws.com"
MQTT_PORT: Final = 443
MQTT_AUTHORIZER: Final = "dlg-prod-token-authorizer"
MQTT_CLIENT_ID_PREFIX: Final = "dlg-appliance-kit-android-"
MQTT_KEEPALIVE_SECONDS: Final = 90
MQTT_CONNECT_TIMEOUT_SECONDS: Final = 15
MQTT_SUBSCRIBE_TIMEOUT_SECONDS: Final = 10
MQTT_RECONNECT_INITIAL_SECONDS: Final = 5
MQTT_RECONNECT_MAX_SECONDS: Final = 300

# Device shadow names
SHADOW_MACHINE_STATUS: Final = "MachineStatus"
SHADOW_MACHINE_CAPABILITIES: Final = "MachineCapabilities"
SHADOW_MACHINE_SETTINGS: Final = "MachineSettings"
SHADOW_BREWING_STATISTICS: Final = "BrewingStatisticsTotals"
SHADOW_DRINK_VISIBILITY: Final = "DrinkVisibility"
SHADOW_BEAN_SYSTEMS: Final = "BeanSystems"
SHADOW_SCHEDULES: Final = "Schedules"

# Active machine commands (MachineUI over local /ws/lan2lan + AWS IoT MQTT)
COMMAND_APP_ID: Final = "MCL"
COMMAND_EXPIRY_SECONDS: Final = 15
COMMAND_RESPONSE_TIMEOUT_SECONDS: Final = 10
TURN_OFF: Final = 1
TURN_ON: Final = 2
DEFAULT_BREW_PROFILE_ID: Final = 1

# Wire protocol message types (shared by local /ws/lan2lan and AWS MQTT commands)
MSG_MACHINE_UI: Final = "MachineUI"
MSG_MACHINE_UI_RESPONSE: Final = "MachineUIResponse"
MSG_BEVERAGE_REQUEST: Final = "BeverageRequest"
MSG_BEVERAGE_REQUEST_RESPONSE: Final = "BeverageRequestResponse"
MSG_STATUS_SERVICE: Final = "StatusService"

SERVICE_BREW: Final = "brew"
SERVICE_STOP_BREW: Final = "stop_brew"

# Brewing statistics keys & time-of-day buckets
BREWING_STATISTICS_KEYS: Final[dict[str, str]] = {
    "Brew": "brew_count",
    "Stopped": "stopped_brew_count",
    "InError": "brewing_error_count",
}
BREWING_TIME_OF_DAY_KEYS: Final[tuple[str, ...]] = (
    "Time0_2",
    "Time3_5",
    "Time6_8",
    "Time9_11",
    "Time12_14",
    "Time15_17",
    "Time18_20",
    "Time21_23",
)
BREWING_CLUSTER_KEYS: Final[dict[str, str]] = {
    "HOT": "hot_brew_count",
    "COLD": "cold_brew_count",
}
STATISTICS_REFRESH_SECONDS: Final = 15 * 60

# Dispatcher signal used to notify entities that a fresh shadow push arrived
SIGNAL_UPDATE: Final = f"{DOMAIN}_update_{{machine_name}}"
