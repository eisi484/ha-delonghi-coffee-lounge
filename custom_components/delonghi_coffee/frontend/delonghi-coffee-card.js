const CARD_VERSION = "1.6.8";
const CARD_TAG = "delonghi-coffee-card";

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

function classifyDrink(name) {
  const n = String(name || "").toLowerCase();
  if (/hot water|tea/.test(n)) return /tea/.test(n) ? "tea" : "water";
  const isCold = /iced|cold|over ice/.test(n);
  const isMilkOnly = /(hot milk|cold milk|babyccino)/.test(n);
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

function renderDrinkGlass(name, fillPct = 100, prefix = "g") {
  const kind = classifyDrink(name);
  const smallCup = kind === "espresso";
  const tallGlass = ["layered_milk", "cold_milk_coffee", "cold_coffee", "cold_milk", "tea"].includes(kind);

  const cupPath = smallCup
    ? "M 16 24 L 44 24 L 40 46 Q 39 51 30 51 Q 21 51 20 46 Z"
    : tallGlass
    ? "M 15 10 L 45 10 L 41 48 Q 40 53 30 53 Q 20 53 19 48 Z"
    : "M 14 14 L 46 14 L 42 47 Q 40 52 30 52 Q 20 52 18 47 Z";

  const innerClip = smallCup
    ? "M 18 26 L 42 26 L 38.5 45 Q 37.5 48.5 30 48.5 Q 22.5 48.5 21.5 45 Z"
    : tallGlass
    ? "M 17 12 L 43 12 L 39.5 46.5 Q 38.5 50 30 50 Q 21.5 50 20.5 46.5 Z"
    : "M 16 16 L 44 16 L 40.5 46 Q 38.5 49.5 30 49.5 Q 21.5 49.5 19.5 46 Z";

  const liqTop = smallCup ? 34 : tallGlass ? 13 : 17;
  const liqBottom = smallCup ? 49 : 50;
  const clamped = Math.max(0, Math.min(100, Number(fillPct) || 0));
  const fillH = ((liqBottom - liqTop) * clamped) / 100;
  const fillY = liqBottom - fillH;

  let layers = "";
  if (kind === "espresso") {
    layers = `
      <rect x="16" y="34" width="28" height="16" fill="#3a1e0c"/>
      <ellipse cx="30" cy="34" rx="11" ry="2.6" fill="#d49b57"/>`;
  } else if (kind === "coffee") {
    layers = `
      <rect x="14" y="22" width="32" height="30" fill="#462511"/>
      <ellipse cx="30" cy="22" rx="13.5" ry="3" fill="#d9a15b"/>`;
  } else if (kind === "cappuccino") {
    layers = `
      <rect x="14" y="36" width="32" height="16" fill="#e8dfd3"/>
      <rect x="14" y="27" width="32" height="9" fill="#6f3e1d"/>
      <rect x="14" y="17" width="32" height="10" fill="#faf6f0"/>
      <ellipse cx="30" cy="17" rx="13.5" ry="3.2" fill="#ffffff"/>`;
  } else if (kind === "layered_milk") {
    layers = `
      <rect x="15" y="34" width="30" height="18" fill="#efe7dc"/>
      <rect x="15" y="24" width="30" height="10" fill="#6d3b1a"/>
      <rect x="15" y="13" width="30" height="11" fill="#fcfaf7"/>
      <ellipse cx="30" cy="13" rx="12.5" ry="3" fill="#ffffff"/>`;
  } else if (kind === "hot_milk") {
    layers = `
      <rect x="14" y="21" width="32" height="31" fill="#f3ece2"/>
      <ellipse cx="30" cy="21" rx="13.5" ry="3" fill="#ffffff"/>`;
  } else if (kind === "cold_milk") {
    layers = `
      <rect x="15" y="19" width="30" height="33" fill="#e0f2fe"/>
      <rect x="21" y="22" width="7" height="7" rx="1.5" fill="rgba(255,255,255,0.65)" transform="rotate(-12 24 25)"/>
      <rect x="31" y="25" width="7" height="7" rx="1.5" fill="rgba(255,255,255,0.55)" transform="rotate(14 34 28)"/>`;
  } else if (kind === "cold_milk_coffee") {
    layers = `
      <rect x="15" y="33" width="30" height="19" fill="#dbeafe"/>
      <rect x="15" y="23" width="30" height="10" fill="#7c4723"/>
      <rect x="15" y="14" width="30" height="9" fill="#f0f9ff"/>
      <rect x="21" y="16" width="6" height="6" rx="1.2" fill="rgba(255,255,255,0.7)" transform="rotate(-10 24 19)"/>`;
  } else if (kind === "cold_coffee") {
    layers = `
      <rect x="15" y="20" width="30" height="32" fill="#472612"/>
      <rect x="20" y="21" width="7" height="7" rx="1.5" fill="rgba(186,230,253,0.55)" transform="rotate(-15 23 24)"/>
      <rect x="31" y="23" width="7" height="7" rx="1.5" fill="rgba(186,230,253,0.45)" transform="rotate(16 34 26)"/>`;
  } else if (kind === "tea") {
    layers = `
      <rect x="15" y="20" width="30" height="32" fill="#b45309" fill-opacity="0.78"/>
      <ellipse cx="30" cy="20" rx="12.5" ry="2.5" fill="#f59e0b" fill-opacity="0.65"/>`;
  } else {
    layers = `
      <rect x="14" y="22" width="32" height="30" fill="#bae6fd" fill-opacity="0.4"/>
      <ellipse cx="30" cy="22" rx="13" ry="2.5" fill="#e0f2fe" fill-opacity="0.65"/>`;
  }

  const clipId = `${prefix}-${kind}-${smallCup ? "s" : tallGlass ? "t" : "m"}`;
  const fillClipId = `${clipId}-fill`;
  return `
    <svg viewBox="0 0 60 58" class="drink-svg" aria-hidden="true">
      <defs>
        <clipPath id="${clipId}"><path d="${innerClip}"/></clipPath>
        <clipPath id="${fillClipId}"><rect x="10" y="${fillY.toFixed(1)}" width="40" height="${fillH.toFixed(1)}"/></clipPath>
      </defs>
      <path d="${cupPath}" fill="rgba(255,255,255,0.08)" stroke="rgba(226,232,240,0.65)" stroke-width="1.6"/>
      <g clip-path="url(#${clipId})">
        <g clip-path="url(#${fillClipId})">${layers}</g>
      </g>
      <path d="${innerClip}" fill="none" stroke="rgba(255,255,255,0.28)" stroke-width="0.9"/>
      <path d="${cupPath}" fill="none" stroke="rgba(241,245,249,0.75)" stroke-width="1.4"/>
    </svg>`;
}

class DeLonghiCoffeeCard extends HTMLElement {
  static getStubConfig(hass) {
    const states = hass?.states || {};
    return {
      title: "De'Longhi Eletta Ultra",
      power_entity: findDeLonghiEntity(states, /(ein_aus|power)$/, "switch"),
      status_entity: findDeLonghiEntity(states, /_status$/, "sensor"),
      recipe_entity: findDeLonghiEntity(states, /_(getrank|recipe)$/, "select"),
      profile_entity: findDeLonghiEntity(states, /_(profil|profile)$/, "select"),
      brew_entity: findDeLonghiEntity(states, /_(zubereiten|brew)$/, "button"),
      stop_entity: findDeLonghiEntity(states, /_(zubereitung_stoppen|stop_brew)$/, "button"),
      descale_entity: findDeLonghiEntity(states, /_(entkalkungsstand|descale_pct)$/, "sensor"),
      filter_entity: findDeLonghiEntity(states, /_(wasserfilter_stand|filter_pct)$/, "sensor"),
      grounds_entity: findDeLonghiEntity(states, /_(kaffeesatz_behalter|grounds_pct)$/, "sensor"),
      brews_entity: findDeLonghiEntity(states, /_(bezuge_gesamt|brew_count)$/, "sensor"),
      hot_frother_entity: findDeLonghiEntity(
        states,
        /_(warmer_milchaufschaumer_angeschlossen|hot_frother)$/,
        "binary_sensor"
      ),
      cold_frother_entity: findDeLonghiEntity(
        states,
        /_(kalter_milchaufschaumer_angeschlossen|cold_frother)$/,
        "binary_sensor"
      ),
    };
  }

  static getConfigForm() {
    return {
      schema: [
        { name: "title", selector: { text: {} } },
        { name: "power_entity", selector: { entity: { domain: "switch" } } },
        { name: "status_entity", selector: { entity: { domain: "sensor" } } },
        { name: "recipe_entity", selector: { entity: { domain: "select" } } },
        { name: "profile_entity", selector: { entity: { domain: "select" } } },
        { name: "brew_entity", selector: { entity: { domain: "button" } } },
        { name: "stop_entity", selector: { entity: { domain: "button" } } },
        { name: "descale_entity", selector: { entity: { domain: "sensor" } } },
        { name: "filter_entity", selector: { entity: { domain: "sensor" } } },
        { name: "grounds_entity", selector: { entity: { domain: "sensor" } } },
        { name: "brews_entity", selector: { entity: { domain: "sensor" } } },
        { name: "hot_frother_entity", selector: { entity: { domain: "binary_sensor" } } },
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
  }

  setConfig(config) {
    if (!config) {
      throw new Error("Invalid configuration");
    }
    this._config = { ...config };
    this._lastSig = "";
    this._render();
  }

  getCardSize() {
    return 5;
  }

  set hass(hass) {
    this._hass = hass;
    if (!this._config || !hass?.states) return;
    const stub = DeLonghiCoffeeCard.getStubConfig(hass);
    let patched = false;
    for (const [k, v] of Object.entries(stub)) {
      if (!this._config[k] && v) {
        this._config[k] = v;
        patched = true;
      }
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
      c.power_entity,
      c.status_entity,
      c.recipe_entity,
      c.profile_entity,
      c.brew_entity,
      c.stop_entity,
      c.descale_entity,
      c.filter_entity,
      c.grounds_entity,
      c.brews_entity,
      c.hot_frother_entity,
      c.cold_frother_entity,
    ].filter(Boolean);
  }

  _buildSignature() {
    if (!this._hass) return "";
    const parts = this._watchedEntities().map((eid) => {
      const st = this._hass.states[eid];
      if (!st) return `${eid}:missing`;
      const attrs = st.attributes || {};
      return `${eid}:${st.state}:${attrs.current_mode ?? ""}:${attrs.step_description || ""}:${attrs.beverage_dispensing_pct || ""}:${attrs.function_progress || ""}:${(attrs.options || []).length}`;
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

  _ensureShell() {
    if (this._shellBuilt || !this.shadowRoot) return;
    this._shellBuilt = true;
    this.shadowRoot.innerHTML = `
      <style>
        :host { display: block; }
        ha-card {
          overflow: hidden;
          border-radius: 18px;
          padding: 0;
          background: linear-gradient(180deg, #2b2927 0%, #211f1d 100%);
          color: #f3f1ee;
          border: 1px solid rgba(255, 255, 255, 0.08);
          box-shadow: 0 8px 24px rgba(0, 0, 0, 0.35);
        }
        .fascia {
          background: linear-gradient(180deg, #101215 0%, #191c21 100%);
          padding: 14px 16px 12px;
          display: grid;
          grid-template-columns: 44px 1fr 44px;
          align-items: center;
          gap: 10px;
        }
        .lattecrema-ring {
          width: 38px;
          height: 38px;
          border-radius: 50%;
          border: 2px dotted var(--lc-color, rgba(255,255,255,0.16));
          box-shadow: var(--lc-glow, none);
          display: flex;
          align-items: center;
          justify-content: center;
          font-size: 9px;
          font-weight: 700;
          letter-spacing: 0.4px;
          color: var(--lc-text, #6b7280);
          transition: all 0.3s ease;
        }
        .lattecrema-ring.busy { animation: spinGlow 4s linear infinite; }
        @keyframes spinGlow {
          from { transform: rotate(0deg); }
          to { transform: rotate(360deg); }
        }
        .tft {
          background: var(--tft-bg, #090b0e);
          border: 1px solid var(--tft-border, rgba(255,255,255,0.08));
          border-radius: 10px;
          padding: 8px 12px;
          text-align: center;
          box-shadow: inset 0 0 12px rgba(0,0,0,0.6);
          transition: border-color 0.3s ease;
        }
        .tft-title {
          font-size: 13px;
          font-weight: 600;
          color: var(--tft-title-color, #f8fafc);
          letter-spacing: 0.2px;
        }
        .tft-status {
          display: inline-flex;
          align-items: center;
          justify-content: center;
          gap: 6px;
          margin-top: 3px;
          font-size: 12px;
          color: var(--tft-status-color, #d1d5db);
        }
        .dot {
          width: 7px;
          height: 7px;
          border-radius: 50%;
          background: var(--status-color, #9ca3af);
          box-shadow: 0 0 6px var(--status-color, #9ca3af);
        }
        .dot.busy { animation: pulse 1.2s ease-in-out infinite; }
        @keyframes pulse {
          0%, 100% { opacity: 1; transform: scale(1); }
          50% { opacity: 0.45; transform: scale(0.8); }
        }
        .tft-bar {
          margin-top: 6px;
          height: 4px;
          border-radius: 999px;
          background: rgba(255,255,255,0.1);
          overflow: hidden;
        }
        .tft-bar-fill {
          height: 100%;
          border-radius: 999px;
          background: linear-gradient(90deg, #d97706, #fbbf24);
          transition: width 0.35s ease;
        }
        .power-btn {
          width: 38px;
          height: 38px;
          border-radius: 50%;
          border: 1px solid var(--pwr-border, rgba(255,255,255,0.15));
          background: var(--pwr-bg, rgba(255,255,255,0.03));
          color: var(--pwr-color, #6b7280);
          cursor: pointer;
          display: flex;
          align-items: center;
          justify-content: center;
          justify-self: end;
          transition: transform 0.15s ease, background 0.2s ease;
        }
        .power-btn:active { transform: scale(0.92); }
        .chrome-trim {
          height: 5px;
          background: linear-gradient(90deg, #5c5852 0%, #c8c3bc 25%, #f5f2ed 50%, #c8c3bc 75%, #5c5852 100%);
        }
        .machine-front {
          position: relative;
          background: linear-gradient(90deg, #75706a 0%, #8f8982 22%, #9a948d 50%, #8b857e 78%, #6c6761 100%);
          padding-bottom: 18px;
          overflow: hidden;
        }
        .front-seam-right {
          position: absolute;
          top: 32px;
          bottom: 18px;
          right: 22%;
          width: 1px;
          background: rgba(0, 0, 0, 0.28);
          box-shadow: 1px 0 0 rgba(255, 255, 255, 0.14);
          pointer-events: none;
        }
        .spout-head {
          position: relative;
          width: 72px;
          height: 44px;
          margin: 0 auto;
          background: linear-gradient(90deg, #4b4743 0%, #e5e0d8 32%, #ffffff 50%, #b4aea6 72%, #4b4743 100%);
          border-radius: 0 0 10px 10px;
          box-shadow: 0 4px 10px rgba(0,0,0,0.45);
          display: flex;
          flex-direction: column;
          align-items: center;
          justify-content: space-between;
          padding: 5px 4px 3px;
          z-index: 4;
        }
        .spout-brand {
          font-size: 7px;
          font-weight: 800;
          letter-spacing: 0.5px;
          color: #18181b;
          background: rgba(255,255,255,0.55);
          padding: 1px 5px;
          border-radius: 3px;
          text-transform: uppercase;
        }
        .spout-sub { font-size: 6px; font-weight: 700; letter-spacing: 0.7px; color: #27272a; }
        .spout-nozzles { display: flex; gap: 12px; }
        .nozzle { width: 5px; height: 4px; background: #18181b; border-radius: 0 0 3px 3px; }
        .carafe {
          position: absolute;
          left: 14px;
          top: 12px;
          width: 44px;
          height: 112px;
          z-index: 3;
          pointer-events: none;
          animation: carafeIn 0.25s ease-out;
        }
        @keyframes carafeIn {
          from { opacity: 0; transform: translateX(-8px); }
          to { opacity: 1; transform: translateX(0); }
        }
        .carafe-lid {
          height: 22px;
          border-radius: 6px 6px 2px 2px;
          background: linear-gradient(90deg, #18181b 0%, #3f3f46 50%, #18181b 100%);
          border-top: 2px solid var(--carafe-accent, #38bdf8);
          position: relative;
        }
        .carafe-tube {
          position: absolute;
          right: -13px;
          top: 12px;
          width: 15px;
          height: 24px;
          border-right: 4px solid #d4d4d8;
          border-top: 4px solid #3f3f46;
          border-radius: 0 8px 0 0;
          transform: rotate(12deg);
        }
        .carafe-body {
          height: 88px;
          border-radius: 2px 2px 6px 6px;
          background: linear-gradient(180deg, rgba(255,255,255,0.22) 0%, rgba(255,255,255,0.12) 45%, rgba(248,250,252,0.72) 45%, rgba(226,232,240,0.85) 100%);
          border: 1px solid rgba(255,255,255,0.45);
          box-shadow: inset 0 0 6px rgba(0,0,0,0.2);
        }
        .zone-warn {
          position: absolute;
          z-index: 5;
          font-size: 10px;
          font-weight: 700;
          padding: 3px 7px;
          border-radius: 8px;
          background: rgba(185, 28, 28, 0.92);
          color: #fff;
          border: 1px solid rgba(254, 202, 202, 0.7);
          box-shadow: 0 2px 8px rgba(0,0,0,0.45);
          display: inline-flex;
          align-items: center;
          gap: 3px;
          animation: pulse 1.3s ease-in-out infinite;
        }
        .zone-water { right: 10px; top: 54px; }
        .zone-grounds { left: 50%; transform: translateX(-50%); bottom: 24px; }
        .zone-tray { left: 10px; bottom: 2px; font-size: 9px; padding: 2px 6px; }
        .spout-stage {
          position: relative;
          min-height: 98px;
          display: flex;
          flex-direction: column;
          align-items: center;
          justify-content: center;
        }
        .stage-carousel {
          width: 100%;
          padding: 6px 0 4px;
          box-sizing: border-box;
          transition: opacity 0.25s ease, filter 0.25s ease;
        }
        .stage-carousel.locked {
          opacity: 0.42;
          filter: grayscale(0.35);
          pointer-events: none;
        }
        .rinse-label {
          margin-top: 10px;
          font-size: 11px;
          font-weight: 600;
          color: #bae6fd;
          background: rgba(14, 116, 144, 0.45);
          border: 1px solid rgba(125, 211, 252, 0.35);
          padding: 3px 10px;
          border-radius: 999px;
        }
        .stage-brew {
          position: relative;
          display: flex;
          flex-direction: column;
          align-items: center;
          justify-content: flex-end;
        }
        .streams {
          position: relative;
          display: flex;
          gap: 10px;
          height: 24px;
        }
        .stream {
          width: 3px;
          height: 100%;
          background: linear-gradient(180deg, #d99b52 0%, #6f3e19 100%);
          border-radius: 2px;
          animation: pour 0.55s linear infinite;
        }
        .stream.rinse {
          background: linear-gradient(180deg, rgba(186,230,253,0.9) 0%, rgba(125,211,252,0.4) 100%);
        }
        @keyframes pour {
          0% { transform: scaleY(0.85) translateY(-2px); opacity: 0.9; }
          50% { transform: scaleY(1.05) translateY(1px); opacity: 1; }
          100% { transform: scaleY(0.85) translateY(-2px); opacity: 0.9; }
        }
        .stage-glass {
          position: relative;
          display: flex;
          flex-direction: column;
          align-items: center;
        }
        .steam-wrap {
          display: flex;
          gap: 5px;
          height: 14px;
          margin-bottom: -2px;
        }
        .steam {
          width: 3px;
          height: 12px;
          border-radius: 50%;
          background: rgba(255, 255, 255, 0.35);
          filter: blur(1px);
          animation: steamRise 2.2s ease-in-out infinite;
        }
        .steam:nth-child(2) { animation-delay: 0.6s; }
        .steam:nth-child(3) { animation-delay: 1.2s; }
        @keyframes steamRise {
          0% { transform: translateY(4px) scaleX(1); opacity: 0; }
          40% { opacity: 0.55; }
          100% { transform: translateY(-9px) scaleX(1.5); opacity: 0; }
        }
        .stage-glass .drink-svg {
          width: 54px;
          height: 54px;
          filter: drop-shadow(0 3px 6px rgba(0,0,0,0.55));
        }
        .drip-grate {
          position: absolute;
          bottom: 0;
          left: 0;
          right: 0;
          height: 16px;
          background: repeating-linear-gradient(90deg, #a8a29e 0px, #a8a29e 5px, #18181b 5px, #18181b 9px);
          border-top: 2px solid #e7e5e4;
          box-shadow: inset 0 -6px 0 #141416;
        }
        .drink-carousel {
          display: flex;
          gap: 8px;
          overflow-x: auto;
          scroll-snap-type: x mandatory;
          -webkit-overflow-scrolling: touch;
          scrollbar-width: none;
          padding: 4px calc(50% - 39px) 6px;
          width: 100%;
          box-sizing: border-box;
        }
        .drink-carousel::-webkit-scrollbar { display: none; }
        .drink-tile {
          flex: 0 0 78px;
          scroll-snap-align: center;
          display: flex;
          flex-direction: column;
          align-items: center;
          justify-content: flex-start;
          gap: 5px;
          padding: 8px 6px 7px;
          border-radius: 12px;
          border: 1px solid rgba(255,255,255,0.08);
          background: rgba(15, 17, 22, 0.55);
          color: #d6d3cd;
          cursor: pointer;
          transition: transform 0.14s ease, border-color 0.2s ease, background 0.2s ease;
        }
        .drink-tile:active { transform: scale(0.95); }
        .drink-tile.active {
          border-color: #c79a63;
          background: linear-gradient(180deg, rgba(199,154,99,0.22) 0%, rgba(30,24,18,0.85) 100%);
          box-shadow: 0 0 12px rgba(199,154,99,0.25);
          color: #fff7ed;
        }
        .drink-svg {
          width: 44px;
          height: 44px;
          display: block;
          filter: drop-shadow(0 2px 4px rgba(0,0,0,0.45));
        }
        .drink-name {
          font-size: 11px;
          line-height: 1.15;
          text-align: center;
          font-weight: 500;
          display: -webkit-box;
          -webkit-line-clamp: 2;
          -webkit-box-orient: vertical;
          overflow: hidden;
          word-break: break-word;
        }
        .body {
          padding: 14px 16px 16px;
          display: flex;
          flex-direction: column;
          gap: 12px;
        }
        .alarms { display: flex; flex-wrap: wrap; gap: 6px; }
        .alarm-chip {
          font-size: 12px;
          padding: 4px 10px;
          border-radius: 999px;
          background: rgba(239, 68, 68, 0.2);
          color: #fca5a5;
          border: 1px solid rgba(239, 68, 68, 0.35);
          font-weight: 500;
        }
        .selector-row { display: flex; gap: 8px; align-items: center; }
        select.recipe-select {
          flex: 1;
          min-width: 0;
          padding: 10px 12px;
          border-radius: 10px;
          border: 1px solid rgba(255,255,255,0.14);
          background: #171615;
          color: #f3f1ee;
          font-size: 14px;
          font-family: inherit;
        }
        select.profile-select {
          width: 72px;
          flex-shrink: 0;
          padding: 10px 8px;
          border-radius: 10px;
          border: 1px solid rgba(255,255,255,0.14);
          background: #171615;
          color: #e6c79c;
          font-size: 14px;
          font-weight: 600;
          font-family: inherit;
          text-align: center;
        }
        select.recipe-select:disabled,
        select.profile-select:disabled {
          opacity: 0.45;
          cursor: not-allowed;
        }
        .action-btn {
          width: 100%;
          padding: 12px 16px;
          border-radius: 12px;
          border: none;
          font-size: 14px;
          font-weight: 600;
          cursor: pointer;
          display: flex;
          align-items: center;
          justify-content: center;
          gap: 8px;
          font-family: inherit;
          transition: transform 0.12s ease, filter 0.15s ease;
        }
        .action-btn:active:not(:disabled) { transform: scale(0.985); }
        .action-btn.brew {
          background: linear-gradient(135deg, #c79a63 0%, #a1713b 100%);
          color: #14110f;
          box-shadow: 0 4px 14px rgba(199, 154, 99, 0.25);
        }
        .action-btn.stop {
          background: linear-gradient(135deg, #ef4444 0%, #b91c1c 100%);
          color: #fff;
        }
        .action-btn:disabled {
          background: rgba(255,255,255,0.08);
          color: #78716c;
          cursor: not-allowed;
        }
        .meters {
          display: grid;
          grid-template-columns: repeat(3, 1fr);
          gap: 10px;
          padding-top: 10px;
          border-top: 1px solid rgba(255,255,255,0.08);
        }
        .meter-head {
          display: flex;
          justify-content: space-between;
          font-size: 11px;
          color: #a8a29e;
          margin-bottom: 4px;
        }
        .meter-val { font-weight: 600; color: #f3f1ee; }
        .meter-track {
          height: 5px;
          border-radius: 999px;
          background: rgba(255,255,255,0.1);
          overflow: hidden;
        }
        .meter-fill { height: 100%; border-radius: 999px; }
        .meter-fill.ok { background: #4ade80; }
        .meter-fill.warn { background: #fbbf24; }
        .meter-fill.crit { background: #f87171; }
        .footer {
          font-size: 11px;
          color: #a8a29e;
          display: flex;
          justify-content: space-between;
        }
      </style>
      <ha-card id="card-root">
        <div id="fascia-slot"></div>
        <div class="chrome-trim"></div>
        <div class="machine-front">
          <div class="front-seam-right"></div>
          <div id="front-overlays"></div>
          <div class="spout-head">
            <div class="spout-brand">De'Longhi</div>
            <div class="spout-sub">ELETTA ULTRA</div>
            <div class="spout-nozzles">
              <div class="nozzle"></div>
              <div class="nozzle"></div>
            </div>
          </div>
          <div class="spout-stage">
            <div class="stage-brew" id="stage-brew" style="display:none"></div>
            <div class="stage-carousel" id="stage-carousel">
              <div class="drink-carousel" id="drink-carousel"></div>
            </div>
          </div>
          <div class="drip-grate"></div>
        </div>
        <div class="body" id="body-slot"></div>
      </ha-card>
    `;

    const carousel = this.shadowRoot.getElementById("drink-carousel");
    if (carousel) {
      let snapTimer = null;
      const handleSwipeStop = () => {
        if (this._carouselTouching || !this._isIdleRef) return;
        const mid = carousel.scrollLeft + carousel.clientWidth / 2;
        let bestTile = null;
        let bestDist = Infinity;
        carousel.querySelectorAll(".drink-tile").forEach((tile) => {
          const tileMid = tile.offsetLeft + tile.offsetWidth / 2;
          const dist = Math.abs(tileMid - mid);
          if (dist < bestDist) {
            bestDist = dist;
            bestTile = tile;
          }
        });
        const picked = bestTile?.getAttribute("data-quick");
        if (picked && picked !== this._currentRecipeRef && this._config.recipe_entity) {
          this._pendingRecipe = picked;
          this._pendingUntil = Date.now() + 2500;
          this._skipNextCenter = true;
          this._lastCenteredRecipe = picked;
          this._callService("select", "select_option", {
            entity_id: this._config.recipe_entity,
            option: picked,
          });
          this._render();
        }
      };

      carousel.addEventListener("touchstart", () => {
        this._carouselTouching = true;
        clearTimeout(snapTimer);
      }, { passive: true });
      carousel.addEventListener("touchend", () => {
        this._carouselTouching = false;
        clearTimeout(snapTimer);
        snapTimer = setTimeout(handleSwipeStop, 260);
      }, { passive: true });
      carousel.addEventListener("scroll", () => {
        if (this._carouselTouching) return;
        clearTimeout(snapTimer);
        snapTimer = setTimeout(handleSwipeStop, 240);
      }, { passive: true });
      carousel.addEventListener("wheel", (ev) => {
        if (Math.abs(ev.deltaY) > Math.abs(ev.deltaX)) {
          ev.preventDefault();
          carousel.scrollLeft += ev.deltaY;
        }
      }, { passive: false });
    }
  }

  _render() {
    if (!this.shadowRoot) return;
    this._ensureShell();

    const c = this._config;
    const statusObj = this._stateObj(c.status_entity);
    const powerObj = this._stateObj(c.power_entity);
    const recipeObj = this._stateObj(c.recipe_entity);
    const profileObj = this._stateObj(c.profile_entity);
    const descaleObj = this._stateObj(c.descale_entity);
    const filterObj = this._stateObj(c.filter_entity);
    const groundsObj = this._stateObj(c.grounds_entity);
    const brewsObj = this._stateObj(c.brews_entity);
    const hotFrotherObj = this._stateObj(c.hot_frother_entity);
    const coldFrotherObj = this._stateObj(c.cold_frother_entity);

    const hasHotFrother = hotFrotherObj?.state === "on";
    const hasColdFrother = coldFrotherObj?.state === "on";

    const status = statusObj?.state || "Unknown";
    const statusLow = status.toLowerCase();
    const isIdle = statusLow === "idle";
    const isWarming = ["initialization", "rinsing"].includes(statusLow);
    const isBusy = ["busy", "rinsing", "initialization", "descaling", "brewing"].includes(statusLow);
    const isOff = ["standby", "off"].includes(statusLow);
    const isOn = powerObj ? powerObj.state === "on" : !isOff;

    const step = statusObj?.attributes?.step_description;
    const stepText = step && step !== "Unknown" ? step : "";
    const currMode = Number(statusObj?.attributes?.current_mode ?? -1);
    const isPowerCycle =
      isWarming ||
      currMode === 1 ||
      currMode === 2 ||
      /rins|init|warm|shut|descale/i.test(stepText);
    const isBrewing = !isPowerCycle && (statusLow === "brewing" || statusLow === "busy");
    const isActive = isBrewing || isPowerCycle;
    this._isIdleRef = isIdle;

    const dispPct = Number(statusObj?.attributes?.beverage_dispensing_pct ?? 0);
    const funcPct = Number(statusObj?.attributes?.function_progress ?? 0);
    const progress = dispPct > 0 ? dispPct : funcPct;

    const recipes = recipeObj?.attributes?.options || [];
    const entityRecipe = recipeObj?.state || "Espresso";
    if (this._pendingRecipe && (entityRecipe === this._pendingRecipe || Date.now() > this._pendingUntil)) {
      this._pendingRecipe = null;
    }
    const currentRecipe = this._pendingRecipe || entityRecipe;
    this._currentRecipeRef = currentRecipe;
    const profiles = profileObj?.attributes?.options || ["1", "2", "3", "4", "5", "6"];
    const currentProfile = profileObj?.state || "1";

    const activeAlarmEntries = this._hass
      ? Object.entries(this._hass.states).filter(([eid, st]) => isActiveDeLonghiAlarm(eid, st))
      : [];
    const activeAlarms = activeAlarmEntries.map(([, st]) =>
      (st.attributes?.friendly_name || "Alarm").replace(/^De'Longhi Coffee Lounge\s*/i, "")
    );
    const hasWaterWarn = activeAlarmEntries.some(([eid]) => WATER_ALARM_RE.test(eid));
    const hasWasteWarn = activeAlarmEntries.some(([eid]) => WASTE_ALARM_RE.test(eid));
    const hasMilkCarafe = isOn && (hasHotFrother || hasColdFrother);

    const meter = (label, obj) => {
      if (!obj || obj.state === "unknown" || obj.state === "unavailable") return "";
      const val = Math.max(0, Math.min(100, Math.round(Number(obj.state) || 0)));
      const cls = val >= 95 ? "crit" : val >= 75 ? "warn" : "ok";
      return `
        <div class="meter">
          <div class="meter-head">
            <span>${escapeHtml(label)}</span>
            <span class="meter-val">${val}%</span>
          </div>
          <div class="meter-track"><div class="meter-fill ${cls}" style="width:${val}%"></div></div>
        </div>`;
    };

    const hasAlarm = activeAlarms.length > 0;
    const statusColor = hasAlarm
      ? "#ef4444"
      : isPowerCycle
      ? "#38bdf8"
      : isBrewing
      ? "#f59e0b"
      : isIdle
      ? "#22c55e"
      : "#9ca3af";

    const statusLabel = hasAlarm
      ? activeAlarms[0]
      : isPowerCycle
      ? currMode === 2
        ? "Ausschalten · Spülen…"
        : "Initialisierung / Spülen…"
      : isBrewing
      ? `${currentRecipe} · ${stepText || "Zubereitung"}${progress > 0 ? ` · ${progress}%` : ""}`
      : isIdle
      ? `Bereit · ${currentRecipe}`
      : isOff
      ? "Standby"
      : status;

    const fillLevel = isBrewing ? Math.max(0, Math.min(100, progress)) : 0;

    let lcColor = "rgba(255, 255, 255, 0.16)";
    let lcTextColor = "#6b7280";
    let lcGlow = "none";
    if (isOn) {
      if (hasHotFrother) {
        lcColor = "#ef4444";
        lcTextColor = "#fca5a5";
        lcGlow = "0 0 10px rgba(239, 68, 68, 0.65)";
      } else if (hasColdFrother) {
        lcColor = "#38bdf8";
        lcTextColor = "#bae6fd";
        lcGlow = "0 0 10px rgba(56, 189, 248, 0.65)";
      } else {
        lcColor = "rgba(248, 250, 252, 0.88)";
        lcTextColor = "#f8fafc";
        lcGlow = "0 0 8px rgba(248, 250, 252, 0.45)";
      }
    }

    const root = this.shadowRoot.getElementById("card-root");
    if (root) {
      root.style.setProperty("--lc-color", lcColor);
      root.style.setProperty("--lc-text", lcTextColor);
      root.style.setProperty("--lc-glow", lcGlow);
      root.style.setProperty("--status-color", statusColor);
      root.style.setProperty("--tft-bg", isOff ? "#090b0e" : "linear-gradient(180deg, #171d26 0%, #0e131a 100%)");
      root.style.setProperty("--tft-border", isBusy ? "rgba(245, 158, 11, 0.45)" : isIdle ? "rgba(34, 197, 94, 0.3)" : "rgba(255,255,255,0.08)");
      root.style.setProperty("--tft-title-color", isOff ? "#6b7280" : "#f8fafc");
      root.style.setProperty("--tft-status-color", isOff ? "#6b7280" : "#d1d5db");
      root.style.setProperty("--pwr-border", isOn ? "rgba(218, 178, 130, 0.55)" : "rgba(255,255,255,0.15)");
      root.style.setProperty("--pwr-bg", isOn ? "rgba(218, 178, 130, 0.14)" : "rgba(255,255,255,0.03)");
      root.style.setProperty("--pwr-color", isOn ? "#e6c79c" : "#6b7280");
      root.style.setProperty("--carafe-accent", hasHotFrother ? "#ef4444" : "#38bdf8");
    }

    const fasciaSlot = this.shadowRoot.getElementById("fascia-slot");
    if (fasciaSlot) {
      fasciaSlot.innerHTML = `
        <div class="fascia">
          <div class="lattecrema-ring ${isBusy ? "busy" : ""}" title="LatteCrema">LC</div>
          <div class="tft">
            <div class="tft-title">${escapeHtml(c.title || "De'Longhi Eletta Ultra")}</div>
            <div class="tft-status">
              <span class="dot ${isBusy ? "busy" : ""}"></span>
              <span>${escapeHtml(statusLabel)}</span>
            </div>
            ${
              isBusy
                ? `<div class="tft-bar"><div class="tft-bar-fill" style="width:${Math.max(6, Math.min(100, progress || 15))}%"></div></div>`
                : ""
            }
          </div>
          ${
            c.power_entity
              ? `<button class="power-btn" id="power-btn" title="Ein / Aus">
                   <ha-icon icon="mdi:power"></ha-icon>
                 </button>`
              : `<div></div>`
          }
        </div>`;
      fasciaSlot.querySelector("#power-btn")?.addEventListener("click", () => {
        this._callService("switch", "toggle", { entity_id: c.power_entity });
      });
    }

    const frontOverlays = this.shadowRoot.getElementById("front-overlays");
    if (frontOverlays) {
      frontOverlays.innerHTML = `
        ${
          hasMilkCarafe
            ? `<div class="carafe" title="${hasHotFrother ? "LatteCrema Hot" : "LatteCrema Cool"}">
                 <div class="carafe-lid"><div class="carafe-tube"></div></div>
                 <div class="carafe-body"></div>
               </div>`
            : ""
        }
        ${hasWaterWarn ? `<div class="zone-warn zone-water">💧 Wasser</div>` : ""}
        ${hasWasteWarn ? `<div class="zone-warn zone-grounds">☕ Kaffeesatz</div>` : ""}
        ${hasWasteWarn ? `<div class="zone-warn zone-tray">⚠ Trester</div>` : ""}
      `;
    }

    const stageBrew = this.shadowRoot.getElementById("stage-brew");
    const stageCarousel = this.shadowRoot.getElementById("stage-carousel");
    const carousel = this.shadowRoot.getElementById("drink-carousel");

    if (stageBrew && stageCarousel) {
      if (isBrewing) {
        stageCarousel.style.display = "none";
        stageBrew.style.display = "flex";
        stageBrew.innerHTML = `
          <div class="streams">
            <div class="stream"></div>
            <div class="stream"></div>
          </div>
          <div class="stage-glass">
            <div class="steam-wrap">
              <div class="steam"></div>
              <div class="steam"></div>
              <div class="steam"></div>
            </div>
            ${renderDrinkGlass(currentRecipe, fillLevel, "stage")}
          </div>`;
      } else if (isPowerCycle) {
        stageCarousel.style.display = "none";
        stageBrew.style.display = "flex";
        stageBrew.innerHTML = `
          <div class="streams">
            <div class="stream rinse"></div>
            <div class="stream rinse"></div>
          </div>
          <div class="rinse-label">${escapeHtml(statusLabel)}</div>`;
      } else {
        stageBrew.style.display = "none";
        stageCarousel.style.display = recipes.length ? "block" : "none";
        stageCarousel.classList.toggle("locked", !isIdle);
      }
    }

    if (carousel) {
      const rSig = recipes.join("|");
      if (rSig !== this._recipesSig) {
        this._recipesSig = rSig;
        carousel.innerHTML = recipes
          .map(
            (d) =>
              `<button class="drink-tile ${d === currentRecipe ? "active" : ""}" data-quick="${escapeHtml(d)}" title="${escapeHtml(d)}">
                 ${renderDrinkGlass(d, 100, "car")}
                 <span class="drink-name">${escapeHtml(d)}</span>
               </button>`
          )
          .join("");
        carousel.querySelectorAll("[data-quick]").forEach((tile) => {
          tile.addEventListener("click", () => {
            if (!this._isIdleRef) return;
            const option = tile.getAttribute("data-quick");
            if (option && this._config.recipe_entity) {
              this._pendingRecipe = option;
              this._pendingUntil = Date.now() + 2500;
              this._skipNextCenter = false;
              this._lastCenteredRecipe = null;
              this._callService("select", "select_option", {
                entity_id: this._config.recipe_entity,
                option,
              });
              this._render();
            }
          });
        });
      } else {
        carousel.querySelectorAll(".drink-tile").forEach((tile) => {
          tile.classList.toggle("active", tile.getAttribute("data-quick") === currentRecipe);
        });
      }

      if (!isActive) {
        if (this._skipNextCenter) {
          this._skipNextCenter = false;
          this._lastCenteredRecipe = currentRecipe;
        } else if (this._lastCenteredRecipe !== currentRecipe && !this._carouselTouching) {
          this._lastCenteredRecipe = currentRecipe;
          requestAnimationFrame(() => {
            const tile = carousel.querySelector(".drink-tile.active");
            if (!tile) return;
            const targetLeft = tile.offsetLeft - (carousel.clientWidth - tile.offsetWidth) / 2;
            carousel.scrollTo({ left: Math.max(0, targetLeft), behavior: "smooth" });
          });
        }
      }
    }

    const bodySlot = this.shadowRoot.getElementById("body-slot");
    if (bodySlot) {
      bodySlot.innerHTML = `
        ${
          activeAlarms.length
            ? `<div class="alarms">${activeAlarms
                .map((a) => `<span class="alarm-chip">⚠ ${escapeHtml(a)}</span>`)
                .join("")}</div>`
            : ""
        }
        <div class="selector-row">
          ${
            recipes.length
              ? `<select class="recipe-select" id="recipe-select" ${!isIdle ? "disabled" : ""}>
                   ${recipes
                     .map(
                       (opt) =>
                         `<option value="${escapeHtml(opt)}" ${
                           opt === currentRecipe ? "selected" : ""
                         }>${escapeHtml(opt)}</option>`
                     )
                     .join("")}
                 </select>`
              : ""
          }
          ${
            c.profile_entity
              ? `<select class="profile-select" id="profile-select" title="Profil" ${!isIdle ? "disabled" : ""}>
                   ${profiles
                     .map(
                       (p) =>
                         `<option value="${escapeHtml(p)}" ${
                           p === currentProfile ? "selected" : ""
                         }>P${escapeHtml(p)}</option>`
                     )
                     .join("")}
                 </select>`
              : ""
          }
        </div>
        ${
          isBrewing && c.stop_entity
            ? `<button class="action-btn stop" id="stop-btn">
                 <ha-icon icon="mdi:stop-circle-outline"></ha-icon>
                 <span>Zubereitung stoppen</span>
               </button>`
            : c.brew_entity
            ? `<button class="action-btn brew" id="brew-btn" ${!isIdle ? "disabled" : ""}>
                 <ha-icon icon="mdi:coffee"></ha-icon>
                 <span>${isIdle ? `Zubereiten · ${escapeHtml(currentRecipe)}` : escapeHtml(statusLabel)}</span>
               </button>`
            : ""
        }
        ${
          descaleObj || filterObj || groundsObj
            ? `<div class="meters">
                 ${meter("Entkalkung", descaleObj)}
                 ${meter("Filter", filterObj)}
                 ${meter("Kaffeesatz", groundsObj)}
               </div>`
            : ""
        }
        ${
          brewsObj && brewsObj.state !== "unknown" && brewsObj.state !== "unavailable"
            ? `<div class="footer"><span>Eletta Ultra</span><span>Bezüge gesamt: ${escapeHtml(brewsObj.state)}</span></div>`
            : ""
        }
      `;

      bodySlot.querySelector("#recipe-select")?.addEventListener("change", (ev) => {
        const option = ev.target.value;
        if (option && c.recipe_entity) {
          this._pendingRecipe = option;
          this._pendingUntil = Date.now() + 2500;
          this._skipNextCenter = false;
          this._lastCenteredRecipe = null;
          this._callService("select", "select_option", { entity_id: c.recipe_entity, option });
          this._render();
        }
      });

      bodySlot.querySelector("#profile-select")?.addEventListener("change", (ev) => {
        const option = ev.target.value;
        if (option && c.profile_entity) {
          this._callService("select", "select_option", { entity_id: c.profile_entity, option });
        }
      });

      bodySlot.querySelector("#brew-btn")?.addEventListener("click", () => {
        if (c.brew_entity) {
          this._callService("button", "press", { entity_id: c.brew_entity });
        }
      });

      bodySlot.querySelector("#stop-btn")?.addEventListener("click", () => {
        if (c.stop_entity) {
          this._callService("button", "press", { entity_id: c.stop_entity });
        }
      });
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
