const CARD_VERSION = "1.6.2";
const CARD_TAG = "delonghi-coffee-card";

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
      return `${eid}:${st.state}:${attrs.step_description || ""}:${attrs.beverage_dispensing_pct || ""}:${attrs.function_progress || ""}:${(attrs.options || []).length}`;
    });
    const alarms = Object.entries(this._hass.states)
      .filter(
        ([eid, st]) =>
          eid.startsWith("binary_sensor.") &&
          /delonghi|de_longhi|ecam/i.test(eid) &&
          st.state === "on" &&
          /alarm|water_tank_low/i.test(eid)
      )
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

  _render() {
    if (!this.shadowRoot) return;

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
    const dispPct = Number(statusObj?.attributes?.beverage_dispensing_pct ?? 0);
    const funcPct = Number(statusObj?.attributes?.function_progress ?? 0);
    const progress = dispPct > 0 ? dispPct : funcPct;

    const recipes = recipeObj?.attributes?.options || [];
    const currentRecipe = recipeObj?.state || "Espresso";
    const profiles = profileObj?.attributes?.options || ["1", "2", "3", "4", "5", "6"];
    const currentProfile = profileObj?.state || "1";

    const quickDrinks = ["Espresso", "Cappuccino", "Latte Macchiato", "Long", "Americano"].filter(
      (d) => recipes.includes(d)
    );

    const activeAlarms = this._hass
      ? Object.entries(this._hass.states)
          .filter(
            ([eid, st]) =>
              eid.startsWith("binary_sensor.") &&
              /delonghi|de_longhi|ecam/i.test(eid) &&
              st.state === "on" &&
              /alarm|water_tank_low/i.test(eid) &&
              !/online/i.test(eid)
          )
          .map(([, st]) =>
            (st.attributes?.friendly_name || "Alarm").replace(/^De'Longhi Coffee Lounge\s*/i, "")
          )
      : [];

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

    const statusColor = isBusy
      ? "#f59e0b"
      : isIdle
      ? "#22c55e"
      : "#9ca3af";

    const statusLabel = isIdle
      ? "Bereit"
      : isOff
      ? "Standby"
      : stepText
      ? `${status} · ${stepText}`
      : status;

    const fillLevel = isBusy ? Math.max(18, Math.min(82, progress || 45)) : isIdle ? 25 : 0;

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

        /* Top Piano-Black Fascia (like Eletta Ultra) */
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
          border: 2px dotted ${lcColor};
          box-shadow: ${lcGlow};
          display: flex;
          align-items: center;
          justify-content: center;
          font-size: 9px;
          font-weight: 700;
          letter-spacing: 0.4px;
          color: ${lcTextColor};
          transition: all 0.3s ease;
        }
        .lattecrema-ring.busy {
          animation: spinGlow 4s linear infinite;
        }
        @keyframes spinGlow {
          from { transform: rotate(0deg); }
          to { transform: rotate(360deg); }
        }

        /* Center TFT Screen */
        .tft {
          background: ${isOff ? "#090b0e" : "linear-gradient(180deg, #171d26 0%, #0e131a 100%)"};
          border: 1px solid ${isBusy ? "rgba(245, 158, 11, 0.45)" : isIdle ? "rgba(34, 197, 94, 0.3)" : "rgba(255,255,255,0.08)"};
          border-radius: 10px;
          padding: 8px 12px;
          text-align: center;
          box-shadow: inset 0 0 12px rgba(0,0,0,0.6);
          transition: border-color 0.3s ease;
        }
        .tft-title {
          font-size: 13px;
          font-weight: 600;
          color: ${isOff ? "#6b7280" : "#f8fafc"};
          letter-spacing: 0.2px;
        }
        .tft-status {
          display: inline-flex;
          align-items: center;
          justify-content: center;
          gap: 6px;
          margin-top: 3px;
          font-size: 12px;
          color: ${isOff ? "#6b7280" : "#d1d5db"};
        }
        .dot {
          width: 7px;
          height: 7px;
          border-radius: 50%;
          background: ${statusColor};
          box-shadow: 0 0 6px ${statusColor};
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
          border: 1px solid ${isOn ? "rgba(218, 178, 130, 0.55)" : "rgba(255,255,255,0.15)"};
          background: ${isOn ? "rgba(218, 178, 130, 0.14)" : "rgba(255,255,255,0.03)"};
          color: ${isOn ? "#e6c79c" : "#6b7280"};
          cursor: pointer;
          display: flex;
          align-items: center;
          justify-content: center;
          justify-self: end;
          transition: transform 0.15s ease, background 0.2s ease;
        }
        .power-btn:active { transform: scale(0.92); }

        /* Chrome Trim + Spout Visual */
        .chrome-trim {
          height: 5px;
          background: linear-gradient(90deg, #5c5852 0%, #c8c3bc 25%, #f5f2ed 50%, #c8c3bc 75%, #5c5852 100%);
        }
        .spout-stage {
          position: relative;
          height: 86px;
          background: linear-gradient(180deg, #3c3834 0%, #2a2724 72%, #4a4641 72%, #2b2927 100%);
          display: flex;
          flex-direction: column;
          align-items: center;
          justify-content: flex-start;
          overflow: hidden;
        }
        .spout-head {
          width: 52px;
          height: 24px;
          background: linear-gradient(90deg, #6b6660 0%, #e5e0d8 42%, #8e8880 100%);
          border-radius: 0 0 8px 8px;
          box-shadow: 0 3px 8px rgba(0,0,0,0.45);
          display: flex;
          align-items: flex-end;
          justify-content: center;
          gap: 10px;
          padding-bottom: 2px;
          z-index: 2;
        }
        .nozzle {
          width: 5px;
          height: 5px;
          background: #18181b;
          border-radius: 0 0 3px 3px;
        }
        .streams {
          position: relative;
          display: flex;
          gap: 10px;
          height: 28px;
          opacity: ${isBusy && !isWarming ? 1 : 0};
          transition: opacity 0.25s ease;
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
          opacity: ${isWarming ? 1 : 0};
        }
        @keyframes pour {
          0% { transform: scaleY(0.85) translateY(-2px); opacity: 0.9; }
          50% { transform: scaleY(1.05) translateY(1px); opacity: 1; }
          100% { transform: scaleY(0.85) translateY(-2px); opacity: 0.9; }
        }
        .cup-wrap {
          position: absolute;
          bottom: 10px;
          display: flex;
          flex-direction: column;
          align-items: center;
        }
        .steam-wrap {
          display: flex;
          gap: 5px;
          height: 14px;
          margin-bottom: -2px;
          opacity: ${isBusy || isIdle ? 1 : 0};
          transition: opacity 0.4s ease;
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
        .cup {
          position: relative;
          width: 34px;
          height: 24px;
          border: 2px solid #e5e0d8;
          border-top: 2px solid #f5f2ed;
          border-radius: 3px 3px 12px 12px;
          background: rgba(255,255,255,0.06);
          overflow: hidden;
        }
        .cup-coffee {
          position: absolute;
          bottom: 0;
          left: 0;
          right: 0;
          height: ${fillLevel}%;
          background: linear-gradient(180deg, #d49b57 0%, #5a3214 35%, #3b1e0a 100%);
          transition: height 0.5s ease;
        }
        .drip-grate {
          position: absolute;
          bottom: 0;
          left: 0;
          right: 0;
          height: 8px;
          background: repeating-linear-gradient(
            90deg,
            #9c968e 0px,
            #9c968e 6px,
            #1e1c1a 6px,
            #1e1c1a 10px
          );
          border-top: 1px solid #d4cfc7;
        }

        /* Body Controls */
        .body {
          padding: 14px 16px 16px;
          display: flex;
          flex-direction: column;
          gap: 12px;
        }
        .alarms {
          display: flex;
          flex-wrap: wrap;
          gap: 6px;
        }
        .alarm-chip {
          font-size: 12px;
          padding: 4px 10px;
          border-radius: 999px;
          background: rgba(239, 68, 68, 0.2);
          color: #fca5a5;
          border: 1px solid rgba(239, 68, 68, 0.35);
          font-weight: 500;
        }
        .quick-chips {
          display: flex;
          flex-wrap: wrap;
          gap: 6px;
        }
        .quick-chip {
          padding: 5px 10px;
          border-radius: 999px;
          border: 1px solid rgba(255,255,255,0.12);
          background: rgba(255,255,255,0.04);
          color: #d6d3cd;
          font-size: 12px;
          cursor: pointer;
          transition: all 0.15s ease;
        }
        .quick-chip.active {
          background: rgba(218, 178, 130, 0.22);
          border-color: #dab282;
          color: #f8e5cc;
          font-weight: 600;
        }
        .selector-row {
          display: flex;
          gap: 8px;
          align-items: center;
        }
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

      <ha-card>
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
        </div>

        <div class="chrome-trim"></div>

        <div class="spout-stage">
          <div class="spout-head">
            <div class="nozzle"></div>
            <div class="nozzle"></div>
          </div>
          <div class="streams">
            <div class="stream ${isWarming ? "rinse" : ""}"></div>
            <div class="stream ${isWarming ? "rinse" : ""}"></div>
          </div>
          <div class="cup-wrap">
            <div class="steam-wrap">
              <div class="steam"></div>
              <div class="steam"></div>
              <div class="steam"></div>
            </div>
            <div class="cup">
              <div class="cup-coffee"></div>
            </div>
          </div>
          <div class="drip-grate"></div>
        </div>

        <div class="body">
          ${
            activeAlarms.length
              ? `<div class="alarms">${activeAlarms
                  .map((a) => `<span class="alarm-chip">⚠ ${escapeHtml(a)}</span>`)
                  .join("")}</div>`
              : ""
          }

          ${
            quickDrinks.length
              ? `<div class="quick-chips">
                   ${quickDrinks
                     .map(
                       (d) =>
                         `<button class="quick-chip ${
                           d === currentRecipe ? "active" : ""
                         }" data-quick="${escapeHtml(d)}">${escapeHtml(d)}</button>`
                     )
                     .join("")}
                 </div>`
              : ""
          }

          <div class="selector-row">
            ${
              recipes.length
                ? `<select class="recipe-select" id="recipe-select">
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
                ? `<select class="profile-select" id="profile-select" title="Profil">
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
            isBusy && c.stop_entity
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
        </div>
      </ha-card>
    `;

    this.shadowRoot.getElementById("power-btn")?.addEventListener("click", () => {
      this._callService("switch", "toggle", { entity_id: c.power_entity });
    });

    this.shadowRoot.getElementById("recipe-select")?.addEventListener("change", (ev) => {
      const option = ev.target.value;
      if (option && c.recipe_entity) {
        this._callService("select", "select_option", { entity_id: c.recipe_entity, option });
      }
    });

    this.shadowRoot.querySelectorAll("[data-quick]").forEach((chip) => {
      chip.addEventListener("click", () => {
        const option = chip.getAttribute("data-quick");
        if (option && c.recipe_entity) {
          this._callService("select", "select_option", { entity_id: c.recipe_entity, option });
        }
      });
    });

    this.shadowRoot.getElementById("profile-select")?.addEventListener("change", (ev) => {
      const option = ev.target.value;
      if (option && c.profile_entity) {
        this._callService("select", "select_option", { entity_id: c.profile_entity, option });
      }
    });

    this.shadowRoot.getElementById("brew-btn")?.addEventListener("click", () => {
      if (c.brew_entity) {
        this._callService("button", "press", { entity_id: c.brew_entity });
      }
    });

    this.shadowRoot.getElementById("stop-btn")?.addEventListener("click", () => {
      if (c.stop_entity) {
        this._callService("button", "press", { entity_id: c.stop_entity });
      }
    });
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
