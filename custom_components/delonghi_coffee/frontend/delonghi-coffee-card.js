const CARD_VERSION = "1.8.1";
const CARD_TAG = "delonghi-coffee-card";

// ── Alarm entity matching ────────────────────────────────────────────────────
const WATER_ALARM_RE = /wassertank_leer|wassertank_niedrig|wassertank_fehlt|water_tank_low|tank_level/i;
const WASTE_ALARM_RE = /kaffeesatz_behalter_leeren|satzbehalter|waste/i;
const ALARM_ENTITY_RE =
  /alarm|wassertank_leer|wassertank_niedrig|wassertank_fehlt|water_tank_low|tank_level|kaffeebohnen_leer|no_coffee|kaffeesatz_behalter_leeren|satzbehalter|waste|entkalkung_notig|descale|mahlgrad_zu_fein|ground_fine|mahlwerk_defekt|broken_grinder|bruhgruppe_reinigen|brew_unit_clean|reinigung_erforderlich|clean|ablauf_fehler|drain|bruheinheit_fehler|infuser|motorfehler|motor_pos|heizung_fehler|heater_ntc|luftblase|bubble|imbocco|lufter_fehler|fan|kuhlung_fehler|fridge|allgemeiner_fehler|general|ui_speicherfehler|ui_memory|wlan_ausfall|wifi_down/i;
const NON_ALARM_SUFFIX_RE = /_(eingesetzt|aktiv|montiert|angeschlossen|online)$/;

function isActiveDeLonghiAlarm(eid, st) {
  return (
    eid.startsWith("binary_sensor.") &&
    /delonghi|de_longhi|ecam/i.test(eid) &&
    st?.state === "on" &&
    ALARM_ENTITY_RE.test(eid) &&
    !NON_ALARM_SUFFIX_RE.test(eid)
  );
}

function findDeLonghiEntity(states, suffixRegex, domain) {
  const keys = Object.keys(states).filter(
    (eid) => eid.startsWith(`${domain}.`) && suffixRegex.test(eid)
  );
  return (
    keys.find((eid) => /delonghi|de_longhi|ecam/i.test(eid)) ||
    keys[0] ||
    ""
  );
}

function escapeHtml(val) {
  return String(val ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

// ── Drink classification + German display labels + glass SVG ─────────────────
const DRINK_LABELS_DE = {
  "Long": "Filterkaffee",
  "Hot Milk": "Heiße Milch",
  "Hot Water": "Heißwasser",
  "Tea": "Tee",
  "Coffee Pot": "Kaffeekanne",
  "Brew Over Ice": "Over Ice",
  "Drip Style": "Filterkaffee (Drip)",
  "Iced Cold Milk": "Kalte Milch",
  "Over Ice Espresso": "Espresso auf Eis",
  "Mug Americano": "Americano To Go",
  "Mug Cappuccino": "Cappuccino To Go",
  "Mug Latte Macchiato": "Latte Macchiato To Go",
  "Mug Caffè Latte": "Caffè Latte To Go",
  "Mug Cappuccino Mix": "Cappuccino Mix To Go",
  "Mug Flat White": "Flat White To Go",
  "Mug Hot Milk": "Heiße Milch To Go",
  "Mug Coffee": "Kaffee To Go",
  "Mug Iced Brew Over Ice": "Over Ice To Go",
  "Mug Iced Americano": "Iced Americano To Go",
  "Mug Iced Cappuccino": "Iced Cappuccino To Go",
  "Mug Iced Latte Macchiato": "Iced Latte Macchiato To Go",
  "Mug Iced Caffè Latte": "Iced Caffè Latte To Go",
  "Mug Iced Cappuccino Mix": "Iced Cappuccino Mix To Go",
  "Mug Iced Flat White": "Iced Flat White To Go",
  "Mug Iced Cold Milk": "Kalte Milch To Go",
  "Cold Brew Coffee": "Cold Brew Kaffee",
  "Cold Brew Coffee Essence": "Cold Brew Essenz",
  "Cold Brew Coffee Pot": "Cold Brew Kanne",
  "Cold Brew Mug": "Cold Brew To Go",
  "Cold Brew Latte Mug": "Cold Brew Latte To Go",
  "Cold Brew Cappuccino Mug": "Cold Brew Cappuccino To Go",
};

const STATUS_LABELS_DE = {
  idle: "Bereit",
  standby: "Standby",
  off: "Aus",
  initialization: "Initialisierung",
  rinsing: "Spülen",
  descaling: "Entkalkung",
  cleaning: "Reinigung",
  brewing: "Zubereitung",
  busy: "Beschäftigt",
  turning_off: "Ausschalten",
  "turning off": "Ausschalten",
  unknown: "Unbekannt",
  unavailable: "Nicht verfügbar",
};

function isGermanLang(hass) {
  const lang = hass?.language;
  return !lang || String(lang).toLowerCase().startsWith("de");
}

function displayDrinkName(name, isDe = true) {
  return isDe ? (DRINK_LABELS_DE[name] || name) : name;
}

function translateStatus(status, isDe = true) {
  if (!isDe) return status;
  const key = String(status || "").toLowerCase();
  return STATUS_LABELS_DE[key] || status;
}

function classifyDrink(name) {
  const n = String(name || "").toLowerCase();
  if (/hot water|heißwasser|heisswasser|\btea\b|\btee\b/.test(n)) {
    return /\btea\b|\btee\b/.test(n) ? "tea" : "water";
  }
  const isCold = /iced|cold|over ice|kalte|auf eis/.test(n);
  const isMilkOnly = /(hot milk|cold milk|heiße milch|heisse milch|kalte milch|babyccino)/.test(n);
  if (isMilkOnly) return isCold ? "cold_milk" : "hot_milk";
  const hasMilk = /cappuccino|latte|flat white|macchiato|cortado|galao|galão|leche|lait|milchkaffee|verkeerd/.test(n);
  if (isCold && hasMilk) return "cold_milk_coffee";
  if (isCold) return "cold_coffee";
  if (/latte macchiato|caffe latte|caffè latte|galão|galao|au lait|milchkaffee|verkeerd/.test(n)) {
    return "layered_milk";
  }
  if (hasMilk) return "cappuccino";
  if (/espresso|ristretto|doppio/.test(n) && !/lungo|americano/.test(n)) {
    return "espresso";
  }
  return "coffee";
}

function isMilkCoffeeKind(kind) {
  return kind === "cappuccino" || kind === "layered_milk" || kind === "cold_milk_coffee";
}

function getVesselShape(kind) {
  if (kind === "espresso") {
    return {
      cup: "M 16 25 L 40 25 L 37 44 Q 35 49 28 49 Q 21 49 19 44 Z",
      handle: "M 40 28 C 46 28, 46 39, 38.5 39",
      ic: "M 18 27 L 38 27 L 35.5 43.5 Q 34 47 28 47 Q 22 47 20.5 43.5 Z",
      liqTop: 31,
      liqBot: 47,
      cx: 28,
      rx: 9.5,
      lx: 16,
      lw: 24,
    };
  }
  if (kind === "cappuccino") {
    return {
      cup: "M 10 19 L 44 19 C 43 37, 39 49, 27 49 C 15 49, 11 37, 10 19 Z",
      handle: "M 43.5 23 C 50.5 23, 50.5 37, 41 37",
      ic: "M 12.5 21 L 41.5 21 C 40.5 36, 37 47, 27 47 C 17 47, 13.5 36, 12.5 21 Z",
      liqTop: 22,
      liqBot: 47,
      cx: 27,
      rx: 13.5,
      lx: 11,
      lw: 32,
    };
  }
  if (kind === "coffee") {
    return {
      cup: "M 13 17 L 41 17 L 38 44 Q 36 50 27 50 Q 18 50 16 44 Z",
      handle: "M 41 21 C 48 21, 48 36, 39 36",
      ic: "M 15 19 L 39 19 L 36.5 43.5 Q 35 48 27 48 Q 19 48 17.5 43.5 Z",
      liqTop: 23,
      liqBot: 48,
      cx: 27,
      rx: 11.5,
      lx: 14,
      lw: 26,
    };
  }
  if (["layered_milk", "cold_milk_coffee", "cold_coffee", "cold_milk", "tea"].includes(kind)) {
    return {
      cup: "M 17 9 L 43 9 L 39.5 48 Q 38.5 52 30 52 Q 21.5 52 20.5 48 Z",
      handle: "",
      ic: "M 19 11 L 41 11 L 38 46.5 Q 37 49.5 30 49.5 Q 23 49.5 22 46.5 Z",
      liqTop: 13,
      liqBot: 49.5,
      cx: 30,
      rx: 10.5,
      lx: 17,
      lw: 26,
    };
  }
  return {
    cup: "M 15 15 L 45 15 L 41.5 47 Q 40 51 30 51 Q 20 51 18.5 47 Z",
    handle: "",
    ic: "M 17 17 L 43 17 L 40 45.5 Q 38.5 48.5 30 48.5 Q 21.5 48.5 20 45.5 Z",
    liqTop: 21,
    liqBot: 48.5,
    cx: 30,
    rx: 12.5,
    lx: 16,
    lw: 28,
  };
}

function renderDrinkGlass(name, fillPct = 100, prefix = "g") {
  const kind = classifyDrink(name);
  const v = getVesselShape(kind);
  const clamped = Math.max(0, Math.min(100, Number(fillPct) || 0));
  const fillH = ((v.liqBot - v.liqTop) * clamped) / 100;
  const fillY = v.liqBot - fillH;
  const hasCoffeePhase = clamped >= 55;

  const layerMap = {
    espresso: `<rect x="${v.lx}" y="31" width="${v.lw}" height="18" fill="#2e1508"/><ellipse cx="${v.cx}" cy="31" rx="${v.rx}" ry="2.4" fill="#c08840"/>`,
    coffee:   `<rect x="${v.lx}" y="23" width="${v.lw}" height="27" fill="#3d1f0a"/><ellipse cx="${v.cx}" cy="23" rx="${v.rx}" ry="2.8" fill="#c8903e"/>`,
    cappuccino: hasCoffeePhase
      ? `<rect x="${v.lx}" y="34" width="${v.lw}" height="15" fill="#e2d8cc"/><rect x="${v.lx}" y="27" width="${v.lw}" height="7" fill="#623318"/><rect x="${v.lx}" y="21" width="${v.lw}" height="7" fill="#f8f4ee"/><ellipse cx="${v.cx}" cy="21" rx="${v.rx}" ry="2.8" fill="#fff"/>`
      : `<rect x="${v.lx}" y="27" width="${v.lw}" height="22" fill="#efe7dc"/><rect x="${v.lx}" y="21" width="${v.lw}" height="7" fill="#faf7f2"/><ellipse cx="${v.cx}" cy="21" rx="${v.rx}" ry="2.8" fill="#fff"/>`,
    layered_milk: hasCoffeePhase
      ? `<rect x="${v.lx}" y="34" width="${v.lw}" height="17" fill="#ede0d2"/><rect x="${v.lx}" y="24" width="${v.lw}" height="10" fill="#62321a"/><rect x="${v.lx}" y="13" width="${v.lw}" height="11" fill="#faf8f4"/><ellipse cx="${v.cx}" cy="13" rx="${v.rx}" ry="2.6" fill="#fff"/>`
      : `<rect x="${v.lx}" y="22" width="${v.lw}" height="29" fill="#efe4d6"/><rect x="${v.lx}" y="13" width="${v.lw}" height="10" fill="#faf8f4"/><ellipse cx="${v.cx}" cy="13" rx="${v.rx}" ry="2.6" fill="#fff"/>`,
    hot_milk:  `<rect x="${v.lx}" y="21" width="${v.lw}" height="30" fill="#ede5d8"/><ellipse cx="${v.cx}" cy="21" rx="${v.rx}" ry="2.8" fill="#f9f5ef"/>`,
    cold_milk: `<rect x="${v.lx}" y="18" width="${v.lw}" height="33" fill="#dbeafe"/><rect x="23" y="22" width="6.5" height="6.5" rx="1.4" fill="rgba(255,255,255,0.65)" transform="rotate(-12 26 25)"/><rect x="31" y="25" width="6.5" height="6.5" rx="1.4" fill="rgba(255,255,255,0.55)" transform="rotate(14 34 28)"/>`,
    cold_milk_coffee: hasCoffeePhase
      ? `<rect x="${v.lx}" y="33" width="${v.lw}" height="18" fill="#bfdbfe"/><rect x="${v.lx}" y="23" width="${v.lw}" height="10" fill="#73401e"/><rect x="${v.lx}" y="13" width="${v.lw}" height="10" fill="#eff8ff"/>`
      : `<rect x="${v.lx}" y="22" width="${v.lw}" height="29" fill="#dbeafe"/><rect x="${v.lx}" y="13" width="${v.lw}" height="9" fill="#eff8ff"/>`,
    cold_coffee: `<rect x="${v.lx}" y="18" width="${v.lw}" height="33" fill="#3d1a08"/><rect x="22" y="21" width="6.5" height="6.5" rx="1.4" fill="rgba(186,230,253,0.55)" transform="rotate(-15 25 24)"/>`,
    tea:       `<rect x="${v.lx}" y="18" width="${v.lw}" height="33" fill="#b45309" fill-opacity="0.75"/><ellipse cx="${v.cx}" cy="18" rx="${v.rx}" ry="2.4" fill="#f59e0b" fill-opacity="0.6"/>`,
    water:     `<rect x="${v.lx}" y="21" width="${v.lw}" height="30" fill="#bae6fd" fill-opacity="0.38"/><ellipse cx="${v.cx}" cy="21" rx="${v.rx}" ry="2.4" fill="#e0f2fe" fill-opacity="0.6"/>`,
  };
  const layers = layerMap[kind] || layerMap.water;

  const cid = `${prefix}-${kind}-${v.handle ? "h" : "g"}`;
  const fid = `${cid}-f`;
  return `<svg viewBox="8 7 44 47" class="drink-svg" aria-hidden="true">
    <defs>
      <clipPath id="${cid}"><path d="${v.ic}"/></clipPath>
      <clipPath id="${fid}"><rect x="8" y="${fillY.toFixed(1)}" width="44" height="${fillH.toFixed(1)}"/></clipPath>
    </defs>
    ${v.handle ? `<path d="${v.handle}" fill="none" stroke="rgba(226,232,240,0.72)" stroke-width="2.4" stroke-linecap="round"/>` : ""}
    <path d="${v.cup}" fill="rgba(255,255,255,0.07)" stroke="rgba(226,232,240,0.62)" stroke-width="1.6"/>
    <g clip-path="url(#${cid})"><g clip-path="url(#${fid})">${layers}</g></g>
    <path d="${v.ic}"  fill="none" stroke="rgba(255,255,255,0.22)" stroke-width="0.9"/>
    <path d="${v.cup}" fill="none" stroke="rgba(241,245,249,0.72)" stroke-width="1.4"/>
  </svg>`;
}

// ── Brew visualisation helpers ───────────────────────────────────────────────
const BV = { H: 134, G: 84, N: 8, Y0: 7, SCALE: 84 / 47 };

function surfaceY(name, pct) {
  const v = getVesselShape(classifyDrink(name));
  return v.liqBot - (v.liqBot - v.liqTop) * Math.max(0, Math.min(100, pct)) / 100;
}

function streamColors(name, isMilkPhase = false) {
  const k = classifyDrink(name);
  if (isMilkPhase || k === "hot_milk" || k === "cold_milk") return ["#f6f1e8", "#d8d0c2", "rgba(246,241,232,0.5)"];
  if (k === "water" || k === "tea")                         return ["#bae6fd", "#7dd3fc", "rgba(125,211,252,0.5)"];
  return ["#e0a04a", "#8a5226", "rgba(217,146,58,0.45)"];
}

// ── Alarm display classifier ──────────────────────────────────────────────────
function describeAlarm(eid, friendlyName, isDe = true) {
  const tr = (de, en) => (isDe ? de : en);
  if (WATER_ALARM_RE.test(eid)) {
    return {
      severity: "crit",
      title: tr("Wassertank leer", "Water tank empty"),
      hint: tr("Tank auffüllen", "Refill water tank"),
      icon: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M12 2.5C9 7 6.5 10.2 6.5 14a5.5 5.5 0 0 0 11 0c0-3.8-2.5-7-5.5-11.5z"/><path d="M5 19L19 5"/></svg>`,
    };
  }
  if (WASTE_ALARM_RE.test(eid)) {
    return {
      severity: "crit",
      title: tr("Kaffeesatz voll", "Grounds full"),
      hint: tr("Behälter leeren", "Empty grounds tray"),
      icon: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M5 7h14l-1.5 12h-11z"/><path d="M3 7h18"/><path d="M9 11v4M15 11v4"/></svg>`,
    };
  }
  if (/kaffeebohnen_leer|no_coffee/i.test(eid)) {
    return {
      severity: "crit",
      title: tr("Bohnen leer", "Beans empty"),
      hint: tr("Bohnen nachfüllen", "Refill coffee beans"),
      icon: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><ellipse cx="12" cy="12" rx="6" ry="9" transform="rotate(30 12 12)"/><path d="M8.5 16.5C11 13.5 13 10.5 15.5 7.5"/></svg>`,
    };
  }
  if (/entkalkung_notig|descale/i.test(eid)) {
    return {
      severity: "warn",
      title: tr("Entkalkung nötig", "Descale needed"),
      hint: tr("Programm starten", "Run descale cycle"),
      icon: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3l1.8 4.2L18 9l-4.2 1.8L12 15l-1.8-4.2L6 9l4.2-1.8z"/><path d="M18.5 15.5v4M16.5 17.5h4"/></svg>`,
    };
  }
  if (/bruhgruppe_reinigen|reinigung_erforderlich|clean/i.test(eid)) {
    return {
      severity: "warn",
      title: tr("Reinigung nötig", "Clean needed"),
      hint: tr("Brühgruppe prüfen", "Check brew unit"),
      icon: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="8"/><path d="M9 12l2 2 4-4"/></svg>`,
    };
  }
  return {
    severity: "crit",
    title: friendlyName || tr("Warnung", "Warning"),
    hint: tr("Maschine prüfen", "Check machine"),
    icon: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3L2.5 20h19z"/><path d="M12 9.5v4.5M12 17h.01"/></svg>`,
  };
}

// ── Icons ────────────────────────────────────────────────────────────────────
const ICON_BEAN  = `<svg viewBox="0 0 12 12"><ellipse cx="6" cy="6" rx="3.2" ry="4.6" transform="rotate(35 6 6)" fill="#c79a63"/><path d="M3.6 8.4C5.4 7 6.6 5 8.4 3.6" stroke="#1b1410" stroke-width="0.9" fill="none"/></svg>`;
const ICON_MILK  = `<svg viewBox="0 0 12 12"><path d="M6 1.2C4.2 3.6 3 5 3 7a3 3 0 0 0 6 0c0-2-1.2-3.4-3-5.8z" fill="#e8eef8"/></svg>`;
const ICON_WATER = `<svg viewBox="0 0 12 12"><path d="M6 1.2C4.2 3.6 3 5 3 7a3 3 0 0 0 6 0c0-2-1.2-3.4-3-5.8z" fill="#7dd3fc"/></svg>`;
const ICON_CUP   = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M5 10h11v4.5a4.5 4.5 0 0 1-4.5 4.5h-2A4.5 4.5 0 0 1 5 14.5zM16 11.5h1.4a2.2 2.2 0 0 1 0 4.4H16M8.5 3.5c-.8 1 .8 1.8 0 3M12.5 3.5c-.8 1 .8 1.8 0 3"/></svg>`;
const ICON_STOP  = `<svg viewBox="0 0 24 24" fill="currentColor"><rect x="6.5" y="6.5" width="11" height="11" rx="2.5"/></svg>`;
const ICON_POWER = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><path d="M12 3v8M7.2 6.6a7 7 0 1 0 9.6 0"/></svg>`;

function tileMeta(name) {
  const k = classifyDrink(name);
  if (k === "water" || k === "tea") return ICON_WATER;
  if (k === "hot_milk" || k === "cold_milk") return ICON_MILK;
  if (["cappuccino", "layered_milk", "cold_milk_coffee"].includes(k)) return ICON_BEAN + ICON_MILK;
  return ICON_BEAN;
}

// ── Card element ─────────────────────────────────────────────────────────────
class DeLonghiCoffeeCard extends HTMLElement {
  static getStubConfig(hass) {
    const states = hass?.states || {};
    return {
      title: "De'Longhi Eletta Ultra",
      variant: "silber",
      power_entity:        findDeLonghiEntity(states, /(ein_aus|power)$/,                        "switch"),
      status_entity:       findDeLonghiEntity(states, /_status$/,                                "sensor"),
      recipe_entity:       findDeLonghiEntity(states, /_(getrank|recipe)$/,                      "select"),
      profile_entity:      findDeLonghiEntity(states, /_(profil|profile)$/,                      "select"),
      brew_entity:         findDeLonghiEntity(states, /_(zubereiten|brew)$/,                     "button"),
      stop_entity:         findDeLonghiEntity(states, /_(zubereitung_stoppen|stop_brew)$/,       "button"),
      descale_entity:      findDeLonghiEntity(states, /_(entkalkungsstand|descale_pct)$/,        "sensor"),
      filter_entity:       findDeLonghiEntity(states, /_(wasserfilter_stand|filter_pct)$/,       "sensor"),
      grounds_entity:      findDeLonghiEntity(states, /_(kaffeesatz_behalter|grounds_pct)$/,     "sensor"),
      brews_entity:        findDeLonghiEntity(states, /_(bezuge_gesamt|brew_count)$/,            "sensor"),
      hot_frother_entity:  findDeLonghiEntity(states, /_(warmer_milchaufschaumer_angeschlossen|hot_frother)$/,  "binary_sensor"),
      cold_frother_entity: findDeLonghiEntity(states, /_(kalter_milchaufschaumer_angeschlossen|cold_frother)$/, "binary_sensor"),
    };
  }

  static getConfigForm() {
    return {
      schema: [
        { name: "title",   selector: { text: {} } },
        { name: "variant", selector: { select: { options: ["silber", "titan", "schwarz"] } } },
        { name: "power_entity",        selector: { entity: { domain: "switch" } } },
        { name: "status_entity",       selector: { entity: { domain: "sensor" } } },
        { name: "recipe_entity",       selector: { entity: { domain: "select" } } },
        { name: "profile_entity",      selector: { entity: { domain: "select" } } },
        { name: "brew_entity",         selector: { entity: { domain: "button" } } },
        { name: "stop_entity",         selector: { entity: { domain: "button" } } },
        { name: "descale_entity",      selector: { entity: { domain: "sensor" } } },
        { name: "filter_entity",       selector: { entity: { domain: "sensor" } } },
        { name: "grounds_entity",      selector: { entity: { domain: "sensor" } } },
        { name: "brews_entity",        selector: { entity: { domain: "sensor" } } },
        { name: "hot_frother_entity",  selector: { entity: { domain: "binary_sensor" } } },
        { name: "cold_frother_entity", selector: { entity: { domain: "binary_sensor" } } },
      ],
    };
  }

  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._config = {};
    this._hass = null;
    this._lastSig = "";
    this._pendingRecipe = null;
    this._pendingUntil = 0;
    this._skipNextCenter = false;
    this._shellBuilt = false;
    this._recipesSig = "";
    this._carouselTouching = false;
    this._currentRecipeRef = "Espresso";
    this._isIdleRef = false;
    this._lastCenteredRecipe = "";
    this._brewKey = "";
    this._haBrewStartedAt = 0;
    this._wasBrewing = false;
    this._brewInitiatedByHa = false;
    this._recentDrinks = null;
    this._prevRecipeCounts = null;
  }

  _storageKey() {
    return `delonghi_recent_drinks:${this._config.recipe_entity || "default"}`;
  }

  _loadRecentDrinks() {
    if (Array.isArray(this._recentDrinks)) return this._recentDrinks;
    try {
      const raw = localStorage.getItem(this._storageKey());
      const parsed = raw ? JSON.parse(raw) : [];
      this._recentDrinks = Array.isArray(parsed) ? parsed.filter((x) => typeof x === "string") : [];
    } catch {
      this._recentDrinks = [];
    }
    return this._recentDrinks;
  }

  _pushRecentDrink(name) {
    if (!name) return;
    const list = this._loadRecentDrinks().filter((x) => x !== name);
    list.unshift(name);
    this._recentDrinks = list.slice(0, 25);
    try {
      localStorage.setItem(this._storageKey(), JSON.stringify(this._recentDrinks));
    } catch {
      // Ignore storage quota / private mode errors
    }
  }

  _sortRecipesForCarousel(recipes, recipeCounts) {
    if (!recipes.length) return recipes;
    if (recipeCounts && typeof recipeCounts === "object") {
      if (this._prevRecipeCounts) {
        for (const [name, cnt] of Object.entries(recipeCounts)) {
          const prev = Number(this._prevRecipeCounts[name] ?? 0);
          if (Number(cnt) > prev) {
            this._pushRecentDrink(name);
          }
        }
      }
      this._prevRecipeCounts = { ...recipeCounts };
    }
    const recent = this._loadRecentDrinks();
    const recentRank = new Map(recent.map((name, idx) => [name, idx]));
    const origIdx = new Map(recipes.map((name, idx) => [name, idx]));
    return [...recipes].sort((a, b) => {
      const ra = recentRank.has(a) ? recentRank.get(a) : Infinity;
      const rb = recentRank.has(b) ? recentRank.get(b) : Infinity;
      if (ra !== rb) return ra - rb;
      const ca = Number(recipeCounts?.[a] ?? 0);
      const cb = Number(recipeCounts?.[b] ?? 0);
      if (ca !== cb) return cb - ca;
      return origIdx.get(a) - origIdx.get(b);
    });
  }

  setConfig(config) {
    if (!config) throw new Error("Invalid configuration");
    this._config = { ...config };
    this._lastSig = "";
    this._render();
  }

  getCardSize() { return 5; }

  set hass(hass) {
    this._hass = hass;
    if (!this._config || !hass?.states) return;
    const stub = DeLonghiCoffeeCard.getStubConfig(hass);
    let patched = false;
    for (const [k, v] of Object.entries(stub)) {
      if (!this._config[k] && v) { this._config[k] = v; patched = true; }
    }
    const sig = this._buildSignature();
    if (patched || sig !== this._lastSig) {
      this._lastSig = sig;
      this._render();
    }
  }

  _watchedEntities() {
    const c = this._config;
    return [
      c.power_entity, c.status_entity, c.recipe_entity, c.profile_entity,
      c.brew_entity, c.stop_entity, c.descale_entity, c.filter_entity,
      c.grounds_entity, c.brews_entity, c.hot_frother_entity, c.cold_frother_entity,
    ].filter(Boolean);
  }

  _buildSignature() {
    if (!this._hass) return "";
    const parts = this._watchedEntities().map((eid) => {
      const st = this._hass.states[eid];
      if (!st) return `${eid}:missing`;
      const a = st.attributes || {};
      return `${eid}:${st.state}:${a.current_mode ?? ""}:${a.step_description || ""}:${a.beverage_dispensing_pct || ""}:${a.function_progress || ""}:${(a.options || []).length}`;
    });
    const alarms = Object.entries(this._hass.states)
      .filter(([eid, st]) => isActiveDeLonghiAlarm(eid, st))
      .map(([eid]) => eid);
    return parts.join("|") + "#" + alarms.join(",");
  }

  _callService(domain, service, data) {
    if (!this._hass) return;
    this._hass.callService(domain, service, data);
  }

  _stateObj(eid) {
    return eid && this._hass ? this._hass.states[eid] : undefined;
  }

  // ── Shell (CSS + HTML structure) ────────────────────────────────────────────
  _ensureShell() {
    if (this._shellBuilt || !this.shadowRoot) return;
    this._shellBuilt = true;

    this.shadowRoot.innerHTML = `
<style>
  :host { display: block; }

  ha-card {
    overflow: hidden; border-radius: 16px; color: #f3f1ee;
    background-image:
      url("data:image/svg+xml,<svg xmlns='http://www.w3.org/2000/svg' width='200' height='200'><filter id='g'><feTurbulence type='fractalNoise' baseFrequency='0.9' numOctaves='2' seed='3' stitchTiles='stitch'/><feColorMatrix type='matrix' values='0.33 0.33 0.33 0 0 0.33 0.33 0.33 0 0 0.33 0.33 0.33 0 0 0 0 0 0 1'/></filter><rect width='100%25' height='100%25' filter='url(%23g)'/></svg>"),
      linear-gradient(180deg, #1c1d20 0%, #121315 100%);
    background-blend-mode: soft-light, normal;
    border: 1px solid rgba(255,255,255,0.06);
    box-shadow: 0 14px 36px rgba(0,0,0,0.55), 0 2px 4px rgba(0,0,0,0.35);
  }

  /* ── Schwarze Glasfront ── */
  .glass {
    position: relative; padding: 14px 10px 14px;
    display: grid; grid-template-columns: 54px 1fr 40px; gap: 8px; align-items: center;
    background:
      linear-gradient(112deg, rgba(255,255,255,0.10) 0%, rgba(255,255,255,0.025) 26%, transparent 27%, transparent 64%, rgba(255,255,255,0.05) 65%, transparent 82%),
      linear-gradient(180deg, #181a1f 0%, #07080a 100%);
    box-shadow: inset 0 1px 0 rgba(255,255,255,0.22);
  }

  /* ── LatteCrema-Ring ── */
  .lc-ring { position: relative; width: 54px; height: 54px; justify-self: center; }
  .lc-dots {
    position: absolute; inset: 0; border-radius: 50%;
    border: 2px dotted var(--lc-color, rgba(255,255,255,0.15));
    box-shadow: var(--lc-glow, none); transition: all 0.4s ease;
  }
  .lc-ring.busy .lc-dots { animation: spinGlow 4s linear infinite; }
  @keyframes spinGlow { from { transform: rotate(0deg); } to { transform: rotate(360deg); } }
  .lc-hot, .lc-cool {
    position: absolute; left: 0; right: 0; text-align: center;
    font-size: 6px; font-weight: 700; letter-spacing: 0.9px; transition: color 0.3s ease;
  }
  .lc-hot  { top: 9px;    color: var(--lc-hot,  #8b909a); }
  .lc-cool { bottom: 9px; color: var(--lc-cool, #8b909a); }
  .lc-name {
    position: absolute; inset: 0; display: flex; align-items: center; justify-content: center;
    font-family: Georgia, 'Times New Roman', serif; font-style: italic;
    font-size: 8.5px; color: var(--lc-text, #e5e7eb); transition: color 0.3s ease;
  }

  /* ── Touch-Tasten (Power + Zubereiten) ── */
  .touch-zone { display: flex; flex-direction: column; align-items: center; gap: 12px; }
  .touch-btn {
    width: 38px; height: 38px; border-radius: 50%; padding: 0; cursor: pointer;
    display: flex; align-items: center; justify-content: center;
    border: 1px solid var(--tb-border, rgba(255,255,255,0.3));
    background: var(--tb-bg, transparent);
    color: var(--tb-color, #cfd3da);
    transition: transform 0.15s ease, background 0.25s ease, border-color 0.25s ease, color 0.25s ease, box-shadow 0.25s ease;
  }
  .touch-btn:active:not(:disabled) { transform: scale(0.9); }
  .touch-btn:disabled { cursor: not-allowed; }
  .touch-btn svg { width: 19px; height: 19px; }
  #power-btn { --tb-border: var(--pwr-border); --tb-bg: var(--pwr-bg); --tb-color: var(--pwr-color); }
  #brew-btn  { --tb-border: var(--brw-border); --tb-bg: var(--brw-bg); --tb-color: var(--brw-color); box-shadow: var(--brw-glow, none); }

  /* ── Display (Originaloptik TFT) ── */
  .display {
    position: relative; height: 184px; border-radius: 8px; overflow: hidden;
    background: var(--tft-bg, radial-gradient(120% 90% at 50% 0%, #1c2433 0%, #0b0f16 72%));
    box-shadow: 0 0 0 3px #040506, 0 0 0 4px rgba(255,255,255,0.10), inset 0 0 18px rgba(0,0,0,0.55);
    display: flex; flex-direction: column; transition: box-shadow 0.3s ease;
  }
  .display::after {
    content: ''; position: absolute; inset: 0; pointer-events: none;
    background: linear-gradient(118deg, rgba(255,255,255,0.07) 0%, rgba(255,255,255,0.015) 34%, transparent 35%);
  }
  .display-content { display: flex; flex-direction: column; flex: 1; min-height: 0; transition: opacity 0.4s ease; }
  .display.off .display-content { opacity: 0; }
  .display.busy  { box-shadow: 0 0 0 3px #040506, 0 0 0 4px rgba(245,158,11,0.35), inset 0 0 18px rgba(245,158,11,0.12); }
  .display.heat  { box-shadow: 0 0 0 3px #040506, 0 0 0 4px rgba(251,146,60,0.4),  inset 0 0 18px rgba(251,146,60,0.14); }
  .display.rinse { box-shadow: 0 0 0 3px #040506, 0 0 0 4px rgba(56,189,248,0.35),  inset 0 0 18px rgba(56,189,248,0.12); }
  .display.alarm      { animation: alarmPulse 1.6s ease-in-out infinite; }
  .display.alarm-warn { animation: alarmWarnPulse 2s ease-in-out infinite; }
  @keyframes alarmPulse {
    0%, 100% { box-shadow: 0 0 0 3px #040506, 0 0 0 4px rgba(239,68,68,0.45), inset 0 0 18px rgba(239,68,68,0.16); }
    50%      { box-shadow: 0 0 0 3px #040506, 0 0 0 5px rgba(239,68,68,0.95), inset 0 0 24px rgba(239,68,68,0.32); }
  }
  @keyframes alarmWarnPulse {
    0%, 100% { box-shadow: 0 0 0 3px #040506, 0 0 0 4px rgba(245,158,11,0.45), inset 0 0 18px rgba(245,158,11,0.14); }
    50%      { box-shadow: 0 0 0 3px #040506, 0 0 0 5px rgba(245,158,11,0.9),  inset 0 0 24px rgba(245,158,11,0.28); }
  }

  /* ── Alarm-Ansicht im Display ── */
  .stage-alarm {
    flex: 1; min-height: 0; display: none; flex-direction: column;
    align-items: center; justify-content: center; gap: 6px; padding: 6px 16px 12px;
    text-align: center; animation: fadeIn 0.3s ease-out;
  }
  .alarm-icon {
    width: 44px; height: 44px; border-radius: 50%;
    display: flex; align-items: center; justify-content: center;
    background: rgba(239,68,68,0.16); color: #fca5a5;
    border: 1px solid rgba(239,68,68,0.45);
    box-shadow: 0 0 16px rgba(239,68,68,0.25);
  }
  .stage-alarm.warn .alarm-icon {
    background: rgba(245,158,11,0.16); color: #fcd34d;
    border-color: rgba(245,158,11,0.45); box-shadow: 0 0 16px rgba(245,158,11,0.22);
  }
  .alarm-icon svg { width: 22px; height: 22px; }
  .alarm-title { font-size: 15px; font-weight: 700; color: #f8fafc; line-height: 1.15; }
  .alarm-hint  { font-size: 11px; color: #cbd5e1; }

  /* ── Topbar ── */
  .topbar { display: grid; grid-template-columns: auto 1fr auto; align-items: center; gap: 6px; padding: 7px 9px 0; height: 26px; flex: none; }
  .top-left, .top-right { display: flex; align-items: center; gap: 5px; }
  .avatar {
    width: 16px; height: 16px; border-radius: 50%; background: #3b82f6; color: #fff;
    border: none; cursor: pointer; font-size: 7px; font-weight: 700;
    display: flex; align-items: center; justify-content: center; font-family: inherit;
    transition: opacity 0.2s ease;
  }
  .avatar:disabled { opacity: 0.4; cursor: default; }
  .ico { width: 11px; height: 11px; color: #9aa3b2; }
  .status-pill { justify-self: center; min-width: 0; max-width: 100%; display: inline-flex; align-items: center; gap: 5px; font-size: 9.5px; color: #d1d5db; }
  .status-pill span:last-child { overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
  .dot { width: 6px; height: 6px; border-radius: 50%; flex-shrink: 0; background: var(--status-color, #9ca3af); box-shadow: 0 0 6px var(--status-color, #9ca3af); }
  .dot.busy { animation: pulseDot 1.2s ease-in-out infinite; }
  @keyframes pulseDot { 0%,100% { opacity: 1; transform: scale(1); } 50% { opacity: 0.4; transform: scale(0.75); } }
  .maint-dot { width: 6px; height: 6px; border-radius: 50%; background: transparent; }
  .maint-dot.warn { background: #f59e0b; box-shadow: 0 0 5px #f59e0b; }
  .maint-dot.crit { background: #ef4444; box-shadow: 0 0 5px #ef4444; animation: pulseDot 1.2s ease-in-out infinite; }

  /* ── Karussell ── */
  .stage-carousel { flex: 1; display: flex; align-items: center; min-height: 0; transition: opacity 0.3s ease, filter 0.3s ease; }
  .stage-carousel.locked { opacity: 0.35; filter: grayscale(0.5); pointer-events: none; }
  .drink-carousel {
    display: flex; gap: 4px; overflow-x: auto; scroll-snap-type: x mandatory;
    scrollbar-width: none; -webkit-overflow-scrolling: touch;
    padding: 0 calc(50% - 38px); width: 100%;
  }
  .drink-carousel::-webkit-scrollbar { display: none; }
  .drink-tile {
    flex: 0 0 76px; scroll-snap-align: center;
    display: flex; flex-direction: column; align-items: center; gap: 4px;
    padding: 10px 2px 7px; border-radius: 12px; border: none;
    background: transparent; color: #aeb3bd; cursor: pointer;
    transition: transform 0.14s ease, background 0.2s ease, color 0.2s ease;
  }
  .drink-tile:active { transform: scale(0.94); }
  .drink-tile.active { background: rgba(255,255,255,0.09); color: #fff; box-shadow: inset 0 0 0 1px rgba(255,255,255,0.12); }
  .drink-tile .drink-svg { width: 46px; height: 57px; }
  .drink-svg { display: block; filter: drop-shadow(0 2px 3px rgba(0,0,0,0.5)); }
  .drink-name {
    font-size: 10.5px; line-height: 1.1; text-align: center; font-weight: 500; min-height: 23px;
    display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; word-break: break-word;
  }
  .tile-meta { display: flex; gap: 3px; height: 10px; align-items: center; opacity: 0.8; }
  .tile-meta svg { width: 10px; height: 10px; }

  /* ── Zubereitung / Spülen / Aufheizen im Display ── */
  .stage-brew { flex: 1; min-height: 0; display: none; align-items: center; justify-content: center; gap: 20px; padding: 0 16px 8px; animation: fadeIn 0.4s ease-out; }
  @keyframes fadeIn { from { opacity: 0; transform: translateY(5px); } to { opacity: 1; transform: none; } }

  .bv-left { position: relative; width: 100px; height: 134px; flex: none; }

  .bv-nozzle {
    position: absolute; top: 0; left: 50%; transform: translateX(-50%); width: 40px; height: 8px;
    border-radius: 3px 3px 5px 5px; z-index: 3;
    background: linear-gradient(180deg, #e3e5e8, #8f9296 55%, #2a2b2e 56%, #0a0a0b);
    box-shadow: 0 2px 5px rgba(0,0,0,0.6); display: flex; justify-content: center; align-items: flex-end; gap: 14px;
  }
  .bv-nozzle i { width: 4px; height: 3px; border-radius: 0 0 2px 2px; background: #000; }

  .streams {
    position: absolute; top: 8px; left: 50%; transform: translateX(-50%);
    display: flex; gap: 14px; height: 60px; z-index: 2;
    transition: height 0.35s linear, opacity 0.35s ease;
  }
  .stream {
    width: 3px; height: 100%; border-radius: 0 0 2px 2px;
    background: linear-gradient(180deg, var(--s1, #d9923a), var(--s2, #8a5226) 50%, var(--s1, #d9923a));
    background-size: 100% 16px; opacity: 0.92;
    box-shadow: 0 0 5px var(--sg, rgba(217,146,58,0.45));
    animation: flow 0.38s linear infinite;
  }
  .stream:nth-child(2) { animation-duration: 0.31s; animation-delay: -0.12s; width: 2.5px; }
  @keyframes flow { to { background-position: 0 16px; } }

  .splash { position: absolute; left: 50%; top: 60px; width: 0; height: 0; z-index: 4; transition: top 0.35s linear, opacity 0.35s ease; }
  .splash i { position: absolute; left: -7px; top: -2px; width: 14px; height: 5px; border-radius: 50%; border: 1px solid var(--s1, #d9923a); animation: ripple 1.2s ease-out infinite; }
  .splash i:nth-of-type(2) { animation-delay: 0.6s; }
  .splash b { position: absolute; left: -1.5px; top: -2px; width: 3px; height: 3px; border-radius: 50%; background: var(--s1, #d9923a); opacity: 0; animation: hop 0.7s ease-out infinite; }
  @keyframes ripple { 0% { transform: scale(0.3); opacity: 0.95; } 100% { transform: scale(3.6, 2.6); opacity: 0; } }
  @keyframes hop {
    0% { transform: translate(0,0); opacity: 0; } 12% { opacity: 1; }
    50% { transform: translate(var(--dx), -11px); opacity: 1; } 100% { transform: translate(calc(var(--dx) * 1.7), 1px); opacity: 0; }
  }

  .bv-glass { position: absolute; bottom: 0; left: 50%; transform: translateX(-50%); width: 68px; height: 84px; z-index: 1; }
  .bv-glass .drink-svg { width: 68px; height: 84px; filter: drop-shadow(0 5px 7px rgba(0,0,0,0.5)); }
  .bv-glass::after { content: ''; position: absolute; bottom: -4px; left: 2px; right: 2px; height: 8px; border-radius: 50%; background: radial-gradient(rgba(0,0,0,0.6), transparent 70%); z-index: -1; }

  .steam-wrap { position: absolute; top: -13px; left: 50%; transform: translateX(-50%); display: flex; gap: 36px; height: 16px; z-index: 5; }
  .steam { width: 2px; height: 11px; border-radius: 50%; background: rgba(255,255,255,0.4); filter: blur(1.6px); animation: steamRise 2.4s ease-in-out infinite; }
  .steam:nth-child(2) { animation-delay: 1.1s; height: 13px; }
  @keyframes steamRise { 0% { transform: translateY(5px) scaleX(1); opacity: 0; } 30% { opacity: 0.55; } 100% { transform: translateY(-12px) scaleX(1.8); opacity: 0; } }
  .stage-brew.done .streams, .stage-brew.done .splash { opacity: 0; }

  /* Spülen: Abtropfschale */
  .rv-streams { height: calc(100% - 8px - 20px); }
  .rv-tray { position: absolute; bottom: 0; left: 50%; margin-left: -46px; width: 92px; height: 20px; }
  .rv-tray::before { content: ''; position: absolute; left: 0; right: 0; bottom: 0; height: 9px; border-radius: 3px 3px 6px 6px; background: linear-gradient(180deg,#3a3c41,#16171a); box-shadow: 0 1px 0 rgba(255,255,255,0.12); }
  .rv-tray::after { content: ''; position: absolute; left: 4px; right: 4px; bottom: 7px; height: 2px; border-radius: 2px; background: rgba(125,211,252,0.55); animation: level 4s ease-in-out infinite alternate; }
  @keyframes level { from { height: 1px; opacity: 0.4; } to { height: 4px; opacity: 0.8; } }
  .rv-tray i { position: absolute; left: 50%; bottom: 7px; width: 14px; height: 5px; margin-left: -7px; border: 1px solid rgba(125,211,252,0.8); border-radius: 50%; animation: ripple 1.5s ease-out infinite; }
  .rv-tray i:nth-of-type(2) { animation-delay: 0.75s; }
  .rv-tray b { position: absolute; left: 50%; bottom: 8px; width: 3px; height: 3px; margin-left: -1.5px; border-radius: 50%; background: #bae6fd; opacity: 0; animation: hop 0.8s ease-out infinite; }

  /* Aufheizen */
  .heat-svg { position: absolute; inset: 0; margin: auto; width: 96px; height: 124px; }
  .heat-glow { transform-origin: 40px 66px; animation: heatPulse 1.6s ease-in-out infinite; }
  @keyframes heatPulse { 0%,100% { opacity: 0.55; transform: scale(0.92); } 50% { opacity: 1; transform: scale(1.08); } }
  .heat-wave { fill: none; stroke: #fb923c; stroke-width: 2; stroke-linecap: round; opacity: 0; animation: heatRise 1.8s ease-in-out infinite; }
  .heat-wave:nth-of-type(2) { animation-delay: 0.6s; } .heat-wave:nth-of-type(3) { animation-delay: 1.2s; }
  @keyframes heatRise { 0% { transform: translateY(8px); opacity: 0; } 40% { opacity: 0.95; } 100% { transform: translateY(-8px); opacity: 0; } }
  .heat-water { animation: heatWater 1.6s ease-in-out infinite alternate; }
  @keyframes heatWater { from { opacity: 0.35; } to { opacity: 0.7; } }

  /* Rechts: Info-Panel */
  .bv-right { display: flex; flex-direction: column; justify-content: center; gap: 4px; min-width: 0; flex: 1; max-width: 132px; }
  .bv-name  { font-size: 12px; font-weight: 600; color: #e5e7eb; line-height: 1.15; }
  .bv-pct   { font-size: 38px; font-weight: 700; color: #fbbf24; line-height: 1; font-variant-numeric: tabular-nums; text-shadow: 0 0 14px rgba(251,191,36,0.35); transition: color 0.3s ease; }
  .bv-pct small { font-size: 14px; font-weight: 600; margin-left: 1px; }
  .stage-brew.done .bv-pct { color: #4ade80; text-shadow: 0 0 14px rgba(74,222,128,0.4); animation: pop 0.5s ease-out; }
  @keyframes pop { 0% { transform: scale(0.85); } 60% { transform: scale(1.1); } 100% { transform: scale(1); } }
  .bv-sub { font-size: 10px; color: #9aa3b2; }
  .stage-brew.done .bv-sub { color: #4ade80; }
  .bv-title { font-size: 15px; font-weight: 700; color: #e5e7eb; }
  .bv-state { font-size: 18px; font-weight: 600; color: #7dd3fc; display: flex; align-items: baseline; gap: 1px; }
  .bv-state.heat { color: #fb923c; }
  .bv-state .dots span { animation: blink 1.4s infinite both; }
  .bv-state .dots span:nth-child(2) { animation-delay: 0.2s; } .bv-state .dots span:nth-child(3) { animation-delay: 0.4s; }
  @keyframes blink { 0%,80%,100% { opacity: 0.15; } 40% { opacity: 1; } }
  .bv-bar { margin-top: 6px; height: 4px; border-radius: 999px; background: rgba(255,255,255,0.1); overflow: hidden; position: relative; }
  .bv-bar i { display: block; height: 100%; border-radius: 999px; background: linear-gradient(90deg,#d97706,#fbbf24); transition: width 0.4s ease, background 0.3s ease; position: relative; overflow: hidden; }
  .bv-bar i::after { content: ''; position: absolute; inset: 0; background: linear-gradient(90deg, transparent, rgba(255,255,255,0.55), transparent); transform: translateX(-100%); animation: shimmer 1.6s linear infinite; }
  @keyframes shimmer { to { transform: translateX(100%); } }
  .stage-brew.done .bv-bar i { background: linear-gradient(90deg,#16a34a,#4ade80); }
  .bv-bar.ind i { width: 42%; position: absolute; background: linear-gradient(90deg, transparent, #38bdf8, transparent); animation: slide 1.5s ease-in-out infinite; transition: none; }
  .bv-bar.ind.heat i { background: linear-gradient(90deg, transparent, #fb923c, transparent); }
  .bv-bar.ind i::after { display: none; }
  @keyframes slide { 0% { left: -42%; } 100% { left: 100%; } }

  /* ── Gebürsteter Metallstreifen ── */
  .strip {
    height: 12px;
    background-image:
      url("data:image/svg+xml,<svg xmlns='http://www.w3.org/2000/svg' width='300' height='300'><filter id='f'><feTurbulence type='fractalNoise' baseFrequency='0.004 0.95' numOctaves='3' seed='11' stitchTiles='stitch'/><feColorMatrix type='matrix' values='0.33 0.33 0.33 0 0 0.33 0.33 0.33 0 0 0.33 0.33 0.33 0 0 0 0 0 0 1'/><feComponentTransfer><feFuncR type='linear' slope='2.2' intercept='-0.6'/><feFuncG type='linear' slope='2.2' intercept='-0.6'/><feFuncB type='linear' slope='2.2' intercept='-0.6'/></feComponentTransfer></filter><rect width='100%25' height='100%25' filter='url(%23f)'/></svg>"),
      linear-gradient(180deg, var(--m-base, #b7b9bd), var(--m-hi, #d8dadd) 60%, var(--m-base, #b7b9bd));
    background-blend-mode: soft-light, normal;
    box-shadow: inset 0 1px 0 rgba(255,255,255,0.5), inset 0 -1px 0 rgba(0,0,0,0.4), 0 -1px 0 rgba(0,0,0,0.7);
  }

  /* ── Unterer Bereich ── */
  .body { padding: 12px 16px 14px; display: flex; flex-direction: column; gap: 10px; }
  .body:empty { display: none; }
  .alarms { display: flex; flex-wrap: wrap; gap: 6px; }
  .alarm-chip { font-size: 12px; padding: 4px 10px; border-radius: 999px; background: rgba(239,68,68,0.2); color: #fca5a5; border: 1px solid rgba(239,68,68,0.35); font-weight: 500; }
  .meters { display: grid; grid-template-columns: repeat(3, 1fr); gap: 10px; }
  .meter-head { display: flex; justify-content: space-between; font-size: 11px; color: #a8a29e; margin-bottom: 4px; }
  .meter-val { font-weight: 600; color: #f3f1ee; }
  .meter-track { height: 5px; border-radius: 999px; background: rgba(255,255,255,0.1); overflow: hidden; }
  .meter-fill { height: 100%; border-radius: 999px; transition: width 0.4s ease; }
  .meter-fill.ok   { background: linear-gradient(90deg,#16a34a,#4ade80); }
  .meter-fill.warn { background: linear-gradient(90deg,#d97706,#fbbf24); }
  .meter-fill.crit { background: linear-gradient(90deg,#dc2626,#f87171); }
  .footer { font-size: 11px; color: #6b7280; display: flex; justify-content: space-between; }
</style>

<ha-card id="card-root">
  <div class="glass">
    <div class="lc-ring" id="lc-ring">
      <div class="lc-dots"></div>
      <div class="lc-hot">HOT</div>
      <div class="lc-name">LatteCrema</div>
      <div class="lc-cool">COOL</div>
    </div>
    <div class="display" id="display">
      <div class="display-content">
        <div class="topbar">
          <div class="top-left"><button class="avatar" id="avatar" title="Profil wechseln">P1</button></div>
          <div class="status-pill"><span class="dot" id="dot"></span><span id="status-label">Bereit</span></div>
          <div class="top-right">
            <svg class="ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M2 9a15 15 0 0 1 20 0M5.5 12.5a10 10 0 0 1 13 0M9 16a5 5 0 0 1 6 0"/><circle cx="12" cy="19.5" r="1" fill="currentColor"/></svg>
            <span class="maint-dot" id="maint-dot"></span>
          </div>
        </div>
        <div class="stage-carousel" id="stage-carousel"><div class="drink-carousel" id="drink-carousel"></div></div>
        <div class="stage-brew" id="stage-brew"></div>
        <div class="stage-alarm" id="stage-alarm"></div>
      </div>
    </div>
    <div class="touch-zone">
      <button class="touch-btn" id="power-btn" title="Ein / Aus">${ICON_POWER}</button>
      <button class="touch-btn" id="brew-btn" title="Zubereiten">${ICON_CUP}</button>
    </div>
  </div>
  <div class="strip"></div>
  <div class="body" id="body-slot"></div>
</ha-card>`;

    // ── Event handlers ───────────────────────────────
    const carousel = this.shadowRoot.getElementById("drink-carousel");
    if (carousel) {
      let snapTimer = null;
      const handleSwipeStop = () => {
        if (this._carouselTouching || !this._isIdleRef) return;
        const mid = carousel.scrollLeft + carousel.clientWidth / 2;
        let bestTile = null, bestDist = Infinity;
        carousel.querySelectorAll(".drink-tile").forEach((tile) => {
          const dist = Math.abs(tile.offsetLeft + tile.offsetWidth / 2 - mid);
          if (dist < bestDist) { bestDist = dist; bestTile = tile; }
        });
        const picked = bestTile?.getAttribute("data-quick");
        if (picked && picked !== this._currentRecipeRef && this._config.recipe_entity) {
          this._pendingRecipe = picked;
          this._pendingUntil = Date.now() + 2500;
          this._skipNextCenter = true;
          this._lastCenteredRecipe = picked;
          this._callService("select", "select_option", { entity_id: this._config.recipe_entity, option: picked });
          this._render();
        }
      };
      carousel.addEventListener("touchstart",  () => { this._carouselTouching = true; clearTimeout(snapTimer); }, { passive: true });
      carousel.addEventListener("touchend",    () => { this._carouselTouching = false; clearTimeout(snapTimer); snapTimer = setTimeout(handleSwipeStop, 260); }, { passive: true });
      carousel.addEventListener("scroll",      () => { if (this._carouselTouching) return; clearTimeout(snapTimer); snapTimer = setTimeout(handleSwipeStop, 240); }, { passive: true });
      carousel.addEventListener("wheel", (ev) => { if (Math.abs(ev.deltaY) > Math.abs(ev.deltaX)) { ev.preventDefault(); carousel.scrollLeft += ev.deltaY; } }, { passive: false });
    }

    this.shadowRoot.getElementById("power-btn")?.addEventListener("click", () => {
      if (this._config.power_entity) this._callService("switch", "toggle", { entity_id: this._config.power_entity });
    });

    this.shadowRoot.getElementById("brew-btn")?.addEventListener("click", () => {
      const c = this._config;
      if (this._hass?.states[c.status_entity]?.state?.toLowerCase() === "brewing" && c.stop_entity) {
        this._callService("button", "press", { entity_id: c.stop_entity });
      } else if (c.brew_entity) {
        this._haBrewStartedAt = Date.now();
        this._callService("button", "press", { entity_id: c.brew_entity });
      }
    });

    this.shadowRoot.getElementById("avatar")?.addEventListener("click", () => {
      if (!this._isIdleRef || !this._config.profile_entity) return;
      const profileObj = this._stateObj(this._config.profile_entity);
      const options = profileObj?.attributes?.options || [];
      if (options.length < 2) return;
      const cur = profileObj?.state || options[0];
      const next = options[(options.indexOf(cur) + 1) % options.length];
      this._callService("select", "select_option", { entity_id: this._config.profile_entity, option: next });
    });
  }

  // ── Brew stage renderer (key-diffed to preserve animations) ─────────────────
  _renderBrewStage(isBrewing, isHeating, isRinsingOff, brewGlassRecipe, brewDisplayName, fillLevel, stepText, isDe) {
    const sb = this.shadowRoot.getElementById("stage-brew");
    if (!sb) return;
    const tr = (de, en) => (isDe ? de : en);
    const kind = classifyDrink(brewGlassRecipe);
    const hasMilkPhases = isBrewing && isMilkCoffeeKind(kind);
    const isColdDrink = /iced|cold|over ice/i.test(brewGlassRecipe);
    const milkByStep = /milk|milch|foam|schaum/i.test(stepText);
    const coffeeByStep = /coffee|kaffee|espresso/i.test(stepText);
    const isMilkPhase = hasMilkPhases && (milkByStep ? true : coffeeByStep ? false : fillLevel < 55);

    const mode = isHeating ? `heating:${isDe}` : (isBrewing ? `brew:${brewGlassRecipe}:${brewDisplayName}:${isDe}` : `${isRinsingOff ? "rinsing_off" : "warming"}:${isDe}`);
    if (sb.dataset.key !== mode) {
      sb.dataset.key = mode;
      if (isHeating) {
        sb.innerHTML = `
          <div class="bv-left">
            <svg class="heat-svg" viewBox="0 0 80 104" aria-hidden="true">
              <defs><radialGradient id="hg"><stop offset="0" stop-color="#fb923c" stop-opacity="0.6"/><stop offset="1" stop-color="#fb923c" stop-opacity="0"/></radialGradient></defs>
              <circle class="heat-glow" cx="40" cy="66" r="38" fill="url(#hg)"/>
              <rect x="21" y="46" width="38" height="50" rx="11" fill="#1a130f" stroke="#fb923c" stroke-width="1.6"/>
              <rect class="heat-water" x="23" y="70" width="34" height="24" rx="9" fill="#fb923c"/>
              <path class="heat-wave" d="M30 40 q-5 -6 0 -12 q5 -6 0 -12"/>
              <path class="heat-wave" d="M40 40 q-5 -6 0 -12 q5 -6 0 -12"/>
              <path class="heat-wave" d="M50 40 q-5 -6 0 -12 q5 -6 0 -12"/>
            </svg>
          </div>
          <div class="bv-right">
            <div class="bv-title">${tr("Initialisierung", "Initializing")}</div>
            <div class="bv-state heat">${tr("Aufheizen", "Heating")}<span class="dots"><span>.</span><span>.</span><span>.</span></span></div>
            <div class="bv-bar ind heat"><i></i></div>
          </div>`;
      } else if (!isBrewing) {
        const title = isRinsingOff ? tr("Ausschalten", "Shutting down") : tr("Initialisierung", "Initializing");
        sb.innerHTML = `
          <div class="bv-left" style="--s1:#e0f2fe;--s2:#7dd3fc;--sg:rgba(125,211,252,0.5)">
            <div class="bv-nozzle"><i></i><i></i></div>
            <div class="streams rv-streams"><span class="stream"></span><span class="stream"></span></div>
            <div class="rv-tray"><i></i><i></i><b style="--dx:-9px"></b><b style="--dx:8px;animation-delay:0.3s"></b><b style="--dx:-4px;animation-delay:0.55s"></b></div>
          </div>
          <div class="bv-right">
            <div class="bv-title">${escapeHtml(title)}</div>
            <div class="bv-state">${tr("Spülen", "Rinsing")}<span class="dots"><span>.</span><span>.</span><span>.</span></span></div>
            <div class="bv-bar ind"><i></i></div>
          </div>`;
      } else {
        const [c1, c2, cg] = streamColors(brewGlassRecipe, isMilkPhase);
        sb.innerHTML = `
          <div class="bv-left" id="bv-left" style="--s1:${c1};--s2:${c2};--sg:${cg}">
            <div class="bv-glass">
              <div class="steam-wrap"><div class="steam"></div><div class="steam"></div></div>
              <span id="bv-glass-svg"></span>
            </div>
            <div class="bv-nozzle"><i></i><i></i></div>
            <div class="streams" id="bv-streams"><span class="stream"></span><span class="stream"></span></div>
            <div class="splash" id="bv-splash"><i></i><i></i><b style="--dx:-9px"></b><b style="--dx:8px;animation-delay:0.25s"></b><b style="--dx:-4px;animation-delay:0.45s"></b></div>
          </div>
          <div class="bv-right">
            <div class="bv-name">${escapeHtml(brewDisplayName)}</div>
            <div class="bv-pct"><span id="bv-pct">0</span><small>%</small></div>
            <div class="bv-sub" id="bv-sub">${tr("Zubereitung", "Brewing")}</div>
            <div class="bv-bar"><i id="bv-bar" style="width:0%"></i></div>
          </div>`;
      }
    }

    if (isBrewing) {
      const p = Math.round(fillLevel);
      const [c1, c2, cg] = streamColors(brewGlassRecipe, isMilkPhase);
      const bvLeft = sb.querySelector("#bv-left");
      if (bvLeft) {
        bvLeft.style.setProperty("--s1", c1);
        bvLeft.style.setProperty("--s2", c2);
        bvLeft.style.setProperty("--sg", cg);
      }
      const pctEl = sb.querySelector("#bv-pct");
      const barEl = sb.querySelector("#bv-bar");
      const subEl = sb.querySelector("#bv-sub");
      const glEl  = sb.querySelector("#bv-glass-svg");
      const streamsEl = sb.querySelector("#bv-streams");
      const splashEl  = sb.querySelector("#bv-splash");
      if (pctEl) pctEl.textContent = p;
      if (barEl) barEl.style.width = p + "%";
      if (subEl) {
        if (p >= 100) {
          subEl.textContent = tr("Fertig", "Done");
        } else if (hasMilkPhases) {
          subEl.textContent = isMilkPhase
            ? (isColdDrink ? tr("Phase 1/2 · Kalte Milch", "Phase 1/2 · Cold milk") : tr("Phase 1/2 · Milchschaum", "Phase 1/2 · Milk foam"))
            : tr("Phase 2/2 · Espresso", "Phase 2/2 · Espresso");
        } else {
          subEl.textContent = tr("Zubereitung", "Brewing");
        }
      }
      sb.classList.toggle("done", p >= 100);
      if (glEl)  glEl.innerHTML = renderDrinkGlass(brewGlassRecipe, p, "stage");
      const len = Math.max(8, (BV.H - BV.G) + (surfaceY(brewGlassRecipe, p) - BV.Y0) * BV.SCALE - BV.N);
      if (streamsEl) streamsEl.style.height = len + "px";
      if (splashEl)  splashEl.style.top = (BV.N + len) + "px";
    } else {
      sb.classList.remove("done");
    }
  }

  // ── Main render ──────────────────────────────────────────────────────────────
  _render() {
    if (!this.shadowRoot) return;
    this._ensureShell();

    const c = this._config;
    const statusObj  = this._stateObj(c.status_entity);
    const powerObj   = this._stateObj(c.power_entity);
    const recipeObj  = this._stateObj(c.recipe_entity);
    const profileObj = this._stateObj(c.profile_entity);
    const brewObj    = this._stateObj(c.brew_entity);
    const descaleObj = this._stateObj(c.descale_entity);
    const filterObj  = this._stateObj(c.filter_entity);
    const groundsObj = this._stateObj(c.grounds_entity);
    const brewsObj   = this._stateObj(c.brews_entity);
    const hotFrotherObj  = this._stateObj(c.hot_frother_entity);
    const coldFrotherObj = this._stateObj(c.cold_frother_entity);

    const hasHotFrother  = hotFrotherObj?.state  === "on";
    const hasColdFrother = coldFrotherObj?.state === "on";

    const status    = statusObj?.state || "Unknown";
    const statusLow = status.toLowerCase();
    const isIdle    = statusLow === "idle";
    const isWarming = ["initialization", "rinsing"].includes(statusLow);
    const isOff     = ["standby", "off"].includes(statusLow);
    const isOn      = powerObj ? powerObj.state === "on" : !isOff;

    const stepText  = (() => { const s = statusObj?.attributes?.step_description; return s && s !== "Unknown" ? s : ""; })();
    const currMode  = Number(statusObj?.attributes?.current_mode ?? -1);
    const isPowerCycle = isWarming || currMode === 1 || currMode === 2 || /rins|init|warm|shut|descale/i.test(stepText);
    const isBrewing    = !isPowerCycle && (statusLow === "brewing" || statusLow === "busy");
    const isHeating    = isPowerCycle && currMode === 1;
    const isRinsingOff = isPowerCycle && currMode === 2;
    const isActive     = isBrewing || isPowerCycle;
    const isBusy       = isActive;
    this._isIdleRef    = isIdle;

    const dispPct  = Number(statusObj?.attributes?.beverage_dispensing_pct ?? 0);
    const funcPct  = Number(statusObj?.attributes?.function_progress ?? 0);
    const progress = dispPct > 0 ? dispPct : funcPct;
    const fillLevel = isBrewing ? Math.max(0, Math.min(100, progress)) : 0;

    const recipes = recipeObj?.attributes?.options || [];
    const entityRecipe = recipeObj?.state || "Espresso";
    if (this._pendingRecipe && (entityRecipe === this._pendingRecipe || Date.now() > this._pendingUntil)) {
      this._pendingRecipe = null;
    }
    const currentRecipe = this._pendingRecipe || entityRecipe;
    this._currentRecipeRef = currentRecipe;
    const isDe = isGermanLang(this._hass);
    const tr = (de, en) => (isDe ? de : en);
    const currentRecipeLabel = displayDrinkName(currentRecipe, isDe);

    if (isBrewing && !this._wasBrewing) {
      const recentClick = this._haBrewStartedAt > 0 && (Date.now() - this._haBrewStartedAt) < 45000;
      const brewTs = brewObj?.state && brewObj.state !== "unknown" && brewObj.state !== "unavailable"
        ? Date.parse(brewObj.state)
        : NaN;
      const recentEntityPress = Number.isFinite(brewTs) && (Date.now() - brewTs) < 45000;
      this._brewInitiatedByHa = recentClick || recentEntityPress;
      this._haBrewStartedAt = 0;
      if (this._brewInitiatedByHa) {
        this._pushRecentDrink(currentRecipe);
      }
    } else if (!isBrewing) {
      this._brewInitiatedByHa = false;
    }
    this._wasBrewing = isBrewing;

    const brewDisplayLabel = this._brewInitiatedByHa ? currentRecipeLabel : tr("Zubereitung", "Brewing");
    const brewGlassRecipe  = this._brewInitiatedByHa ? currentRecipe : "Kaffee";

    const profiles       = profileObj?.attributes?.options || [];
    const currentProfile = profileObj?.state || (profiles[0] || "");

    const activeAlarmEntries = this._hass
      ? Object.entries(this._hass.states).filter(([eid, st]) => isActiveDeLonghiAlarm(eid, st))
      : [];
    const activeAlarms = activeAlarmEntries.map(([, st]) =>
      (st.attributes?.friendly_name || "Alarm").replace(/^De'Longhi Coffee Lounge\s*/i, "")
    );
    const hasAlarm = activeAlarms.length > 0;
    const primaryAlarm = hasAlarm
      ? describeAlarm(activeAlarmEntries[0][0], activeAlarms[0], isDe)
      : null;

    // ── Status label + color ──────────────────────────
    const statusColor =
      hasAlarm     ? "#ef4444"  :
      isHeating    ? "#fb923c"  :
      isPowerCycle ? "#38bdf8"  :
      isBrewing    ? "#f59e0b"  :
      isIdle       ? "#22c55e"  : "#9ca3af";

    const statusLabel =
      hasAlarm       ? activeAlarms[0] :
      isHeating      ? tr("Initialisierung · Aufheizen…", "Initializing · Heating…") :
      isPowerCycle   ? (isRinsingOff ? tr("Ausschalten · Spülen…", "Shutting down · Rinsing…") : tr("Initialisierung · Spülen…", "Initializing · Rinsing…")) :
      isBrewing      ? `${brewDisplayLabel}${progress > 0 ? ` · ${Math.round(progress)}%` : ""}` :
      isIdle         ? `${tr("Bereit", "Ready")} · ${currentRecipeLabel}` :
      isOff          ? "Standby" : translateStatus(status, isDe);

    // ── CSS custom properties ─────────────────────────
    const root = this.shadowRoot.getElementById("card-root");
    if (!root) return;
    const set = (k, v) => root.style.setProperty(k, v);

    // Variant (silber / titan / schwarz)
    const variantMap = {
      silber:  { hi: "#d8dadd", base: "#b7b9bd", lo: "#8d9094" },
      titan:   { hi: "#aaa59e", base: "#8d8983", lo: "#66625d" },
      schwarz: { hi: "#55585d", base: "#3b3d41", lo: "#25272a" },
    };
    const v = variantMap[c.variant] || variantMap.silber;
    set("--m-hi", v.hi); set("--m-base", v.base); set("--m-lo", v.lo);

    // LC ring
    if (!isOn) {
      set("--lc-color", "rgba(255,255,255,0.08)"); set("--lc-text", "#4b4f57");
      set("--lc-glow", "none"); set("--lc-hot", "#3d4047"); set("--lc-cool", "#3d4047");
    } else if (hasHotFrother || hasColdFrother) {
      const frotherBlue = hasColdFrother && !hasHotFrother;
      const lcc = frotherBlue ? "#38bdf8" : "#ef4444";
      set("--lc-color", lcc); set("--lc-text", "#f8fafc"); set("--lc-glow", `0 0 10px ${lcc}aa`);
      set("--lc-hot",  hasHotFrother  ? "#fca5a5" : "#6b7079");
      set("--lc-cool", hasColdFrother ? "#7dd3fc" : "#6b7079");
    } else {
      set("--lc-color", "rgba(248,250,252,0.5)"); set("--lc-text", "#e5e7eb");
      set("--lc-glow", "none"); set("--lc-hot", "#8b909a"); set("--lc-cool", "#8b909a");
    }

    set("--status-color", statusColor);
    set("--tft-bg", isOff ? "#050608" : "radial-gradient(120% 90% at 50% 0%, #1c2433 0%, #0b0f16 72%)");

    // Power button
    const pwrLocked = isPowerCycle || isBrewing;
    set("--pwr-border", isOn ? "rgba(230,199,156,0.65)" : "rgba(255,255,255,0.18)");
    set("--pwr-bg",     isOn ? "rgba(218,178,130,0.14)" : "transparent");
    set("--pwr-color",  isOn ? "#e6c79c" : "#6b7079");
    const powerBtn = this.shadowRoot.getElementById("power-btn");
    if (powerBtn) { powerBtn.disabled = pwrLocked; powerBtn.style.opacity = pwrLocked ? "0.45" : "1"; }

    // Brew button
    const brewBtn = this.shadowRoot.getElementById("brew-btn");
    if (brewBtn) {
      brewBtn.innerHTML = isBrewing ? ICON_STOP : ICON_CUP;
      brewBtn.title     = isBrewing ? "Zubereitung stoppen" : "Zubereiten";
      brewBtn.disabled  = !(isIdle || isBrewing);
      if (isBrewing) {
        set("--brw-border", "rgba(239,68,68,0.8)"); set("--brw-bg", "rgba(239,68,68,0.18)");
        set("--brw-color", "#fca5a5"); set("--brw-glow", "0 0 12px rgba(239,68,68,0.35)");
      } else if (isIdle) {
        set("--brw-border", "rgba(230,199,156,0.9)");
        set("--brw-bg", "linear-gradient(135deg, rgba(199,154,99,0.95), rgba(161,113,59,0.95))");
        set("--brw-color", "#14110f"); set("--brw-glow", "0 0 14px rgba(199,154,99,0.35)");
      } else {
        set("--brw-border", "rgba(255,255,255,0.14)"); set("--brw-bg", "transparent");
        set("--brw-color", "#4b4f57"); set("--brw-glow", "none");
      }
      brewBtn.style.opacity = (isIdle || isBrewing) ? "1" : "0.5";
    }

    // LC ring animation
    const lcRing = this.shadowRoot.getElementById("lc-ring");
    if (lcRing) lcRing.className = "lc-ring" + (isBusy ? " busy" : "");

    // Status pill
    const dot = this.shadowRoot.getElementById("dot");
    if (dot) dot.className = "dot" + (isBusy ? " busy" : "");
    const slEl = this.shadowRoot.getElementById("status-label");
    if (slEl) slEl.textContent = statusLabel;

    // Display classes
    const showAlarmInDisplay = hasAlarm && !isActive && !isOff;
    const display = this.shadowRoot.getElementById("display");
    if (display) {
      display.classList.toggle("off",        isOff);
      display.classList.toggle("busy",       isBrewing);
      display.classList.toggle("rinse",      isPowerCycle && !isHeating);
      display.classList.toggle("heat",       isHeating);
      display.classList.toggle("alarm",      showAlarmInDisplay && primaryAlarm?.severity !== "warn");
      display.classList.toggle("alarm-warn", showAlarmInDisplay && primaryAlarm?.severity === "warn");
    }

    // Avatar (profile cycling)
    const avatar = this.shadowRoot.getElementById("avatar");
    if (avatar) {
      const pIdx = profiles.indexOf(currentProfile);
      avatar.textContent = pIdx >= 0 ? `P${pIdx + 1}` : (currentProfile ? `P${currentProfile}` : "P1");
      avatar.disabled = !isIdle || profiles.length < 2;
    }

    // Maintenance dot
    const nums = [descaleObj, filterObj, groundsObj].map(o =>
      o && o.state !== "unknown" && o.state !== "unavailable" ? Math.round(Number(o.state) || 0) : 0
    );
    const worstMaint = Math.max(...nums);
    const maintDot = this.shadowRoot.getElementById("maint-dot");
    if (maintDot) {
      maintDot.className = "maint-dot" + (worstMaint >= 95 ? " crit" : worstMaint >= 75 ? " warn" : "");
    }

    // ── Stage: Brew/Rinse/Heat vs. Alarm vs. Carousel ──
    const stageBrew     = this.shadowRoot.getElementById("stage-brew");
    const stageCarousel = this.shadowRoot.getElementById("stage-carousel");
    const stageAlarm    = this.shadowRoot.getElementById("stage-alarm");
    const carousel      = this.shadowRoot.getElementById("drink-carousel");

    if (isActive) {
      if (stageCarousel) stageCarousel.style.display = "none";
      if (stageAlarm)    stageAlarm.style.display = "none";
      if (stageBrew) {
        stageBrew.style.display = "flex";
        this._renderBrewStage(isBrewing, isHeating, isRinsingOff, brewGlassRecipe, brewDisplayLabel, fillLevel, stepText, isDe);
      }
    } else if (showAlarmInDisplay && primaryAlarm) {
      if (stageBrew)     { stageBrew.style.display = "none"; stageBrew.dataset.key = ""; stageBrew.innerHTML = ""; }
      if (stageCarousel) stageCarousel.style.display = "none";
      if (stageAlarm) {
        stageAlarm.style.display = "flex";
        stageAlarm.className = `stage-alarm${primaryAlarm.severity === "warn" ? " warn" : ""}`;
        stageAlarm.innerHTML = `
          <div class="alarm-icon">${primaryAlarm.icon}</div>
          <div class="alarm-title">${escapeHtml(primaryAlarm.title)}</div>
          <div class="alarm-hint">${escapeHtml(primaryAlarm.hint)}</div>
        `;
      }
    } else {
      if (stageAlarm)    stageAlarm.style.display = "none";
      if (stageBrew)     { stageBrew.style.display = "none"; stageBrew.dataset.key = ""; stageBrew.innerHTML = ""; }
      if (stageCarousel) {
        stageCarousel.style.display = "flex";
        stageCarousel.classList.toggle("locked", !isIdle);
      }
      // Carousel tiles (sorted by recently brewed, then brew count)
      if (carousel) {
        const orderedRecipes = this._sortRecipesForCarousel(recipes, brewsObj?.attributes?.recipe_counts);
        const rSig = `${orderedRecipes.join("|")}#${isDe ? "de" : "en"}`;
        if (rSig !== this._recipesSig) {
          this._recipesSig = rSig;
          carousel.innerHTML = orderedRecipes.map((d) => {
            const label = displayDrinkName(d, isDe);
            return `<button class="drink-tile ${d === currentRecipe ? "active" : ""}" data-quick="${escapeHtml(d)}" title="${escapeHtml(label)}">
               ${renderDrinkGlass(d, 100, "car")}
               <span class="drink-name">${escapeHtml(label)}</span>
               <span class="tile-meta">${tileMeta(d)}</span>
             </button>`;
          }).join("");
          carousel.querySelectorAll("[data-quick]").forEach((tile) => {
            tile.addEventListener("click", () => {
              if (!this._isIdleRef) return;
              const option = tile.getAttribute("data-quick");
              if (option && this._config.recipe_entity) {
                this._pendingRecipe = option;
                this._pendingUntil = Date.now() + 2500;
                this._skipNextCenter = false;
                this._lastCenteredRecipe = null;
                this._callService("select", "select_option", { entity_id: this._config.recipe_entity, option });
                this._render();
              }
            });
          });
        } else {
          carousel.querySelectorAll(".drink-tile").forEach((tile) => {
            tile.classList.toggle("active", tile.getAttribute("data-quick") === currentRecipe);
          });
        }

        if (!this._skipNextCenter) {
          if (this._lastCenteredRecipe !== currentRecipe && !this._carouselTouching) {
            this._lastCenteredRecipe = currentRecipe;
            requestAnimationFrame(() => {
              const tile = carousel.querySelector(".drink-tile.active");
              if (!tile) return;
              const target = tile.offsetLeft - (carousel.clientWidth - tile.offsetWidth) / 2;
              carousel.scrollTo({ left: Math.max(0, target), behavior: "smooth" });
            });
          }
        } else {
          this._skipNextCenter = false;
          this._lastCenteredRecipe = currentRecipe;
        }
      }
    }

    // ── Body (alarms + meters + footer) ──────────────
    const bodySlot = this.shadowRoot.getElementById("body-slot");
    if (bodySlot) {
      const meterHtml = (label, obj) => {
        if (!obj || obj.state === "unknown" || obj.state === "unavailable") return "";
        const val = Math.max(0, Math.min(100, Math.round(Number(obj.state) || 0)));
        const cls = val >= 95 ? "crit" : val >= 75 ? "warn" : "ok";
        return `<div class="meter"><div class="meter-head"><span>${escapeHtml(label)}</span><span class="meter-val">${val}%</span></div><div class="meter-track"><div class="meter-fill ${cls}" style="width:${val}%"></div></div></div>`;
      };
      const hasMeters  = descaleObj || filterObj || groundsObj;
      const hasBrews   = brewsObj && brewsObj.state !== "unknown" && brewsObj.state !== "unavailable";
      const hasAlarms  = activeAlarms.length > 0;

      bodySlot.innerHTML = `
        ${hasMeters ? `<div class="meters">${meterHtml(tr("Entkalkung", "Descaling"), descaleObj)}${meterHtml("Filter", filterObj)}${meterHtml(tr("Kaffeesatz", "Grounds"), groundsObj)}</div>` : ""}
        ${hasBrews  ? `<div class="footer"><span>${escapeHtml(c.title || "Eletta Ultra")}</span><span>${tr("Bezüge gesamt", "Total brews")}: ${escapeHtml(brewsObj.state)}</span></div>` : ""}
      `;
    }
  }
}

if (!customElements.get(CARD_TAG)) {
  customElements.define(CARD_TAG, DeLonghiCoffeeCard);
}

window.customCards = window.customCards || [];
if (!window.customCards.some((c) => c.type === CARD_TAG)) {
  window.customCards.push({
    type: CARD_TAG,
    name: "De'Longhi Coffee Lounge",
    description: "Animated Eletta Ultra control & status card",
    preview: true,
  });
}

console.info(`%c DELONGHI-COFFEE-CARD %c ${CARD_VERSION} `, "background:#6f4e37;color:#fff;font-weight:700", "background:#eee;color:#333");
