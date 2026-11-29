const CARD_VERSION = "1.6.0";
const CARD_TAG = "delonghi-coffee-card";
const EDITOR_TAG = "delonghi-coffee-card-editor";

function findEntity(states, suffixRegex, domain) {
  return Object.keys(states).find(
    (eid) => eid.startsWith(`${domain}.`) && suffixRegex.test(eid)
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
      power_entity: findEntity(states, /(ein_aus|power)$/, "switch") || "",
      status_entity: findEntity(states, /_status$/, "sensor") || "",
      recipe_entity: findEntity(states, /_(getrank|recipe)$/, "select") || "",
      profile_entity: findEntity(states, /_(profil|profile)$/, "select") || "",
      brew_entity: findEntity(states, /_(zubereiten|brew)$/, "button") || "",
      stop_entity: findEntity(states, /_(zubereitung_stoppen|stop_brew)$/, "button") || "",
      descale_entity: findEntity(states, /_(entkalkungsstand|descale_pct)$/, "sensor") || "",
      filter_entity: findEntity(states, /_(wasserfilter_stand|filter_pct)$/, "sensor") || "",
      grounds_entity: findEntity(states, /_(kaffeesatz_behalter|grounds_pct)$/, "sensor") || "",
      brews_entity: findEntity(states, /_(bezuge_gesamt|brew_count)$/, "sensor") || "",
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
    return 4;
  }

  set hass(hass) {
    this._hass = hass;
    if (!this._config || Object.keys(this._config).length === 0) return;
    if (!this._config.status_entity && hass?.states) {
      this._config = { ...DeLonghiCoffeeCard.getStubConfig(hass), ...this._config };
    }
    const sig = this._buildSignature();
    if (sig !== this._lastSig) {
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
      .filter(([eid, st]) => eid.startsWith("binary_sensor.") && st.state === "on" && /alarm/i.test(eid))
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

    const status = statusObj?.state || "Unknown";
    const statusLow = status.toLowerCase();
    const isIdle = statusLow === "idle";
    const isBusy = ["busy", "rinsing", "initialization", "descaling", "brewing"].includes(statusLow);
    const isOff = ["standby", "off"].includes(statusLow);
    const isOn = powerObj ? powerObj.state === "on" : !isOff;

    const step = statusObj?.attributes?.step_description;
    const stepText = step && step !== "Unknown" ? step : "";
    const dispPct = Number(statusObj?.attributes?.beverage_dispensing_pct ?? 0);
    const funcPct = Number(statusObj?.attributes?.function_progress ?? 0);
    const progress = dispPct > 0 ? dispPct : funcPct;

    const recipes = recipeObj?.attributes?.options || [];
    const currentRecipe = recipeObj?.state || "";
    const profiles = profileObj?.attributes?.options || ["1", "2", "3", "4", "5", "6"];
    const currentProfile = profileObj?.state || "1";

    const activeAlarms = this._hass
      ? Object.entries(this._hass.states)
          .filter(
            ([eid, st]) =>
              eid.startsWith("binary_sensor.") &&
              st.state === "on" &&
              /alarm|water_tank_low/i.test(eid) &&
              !/online/i.test(eid)
          )
          .map(([, st]) => st.attributes?.friendly_name?.replace(/^De'Longhi Coffee Lounge\s*/i, "") || "Alarm")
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
      ? "var(--warning-color, #ff9800)"
      : isIdle
      ? "var(--success-color, #4caf50)"
      : "var(--secondary-text-color)";

    this.shadowRoot.innerHTML = `
      <style>
        :host { display: block; }
        ha-card {
          padding: 16px;
          display: flex;
          flex-direction: column;
          gap: 14px;
        }
        .header {
          display: flex;
          align-items: center;
          justify-content: space-between;
          gap: 12px;
        }
        .title-wrap {
          display: flex;
          align-items: center;
          gap: 12px;
          min-width: 0;
        }
        .avatar {
          width: 42px;
          height: 42px;
          border-radius: 50%;
          display: flex;
          align-items: center;
          justify-content: center;
          background: color-mix(in srgb, ${statusColor} 16%, transparent);
          color: ${statusColor};
          flex-shrink: 0;
        }
        .titles { min-width: 0; }
        .title {
          font-size: 16px;
          font-weight: 600;
          white-space: nowrap;
          overflow: hidden;
          text-overflow: ellipsis;
        }
        .subtitle {
          font-size: 13px;
          color: var(--secondary-text-color);
          display: flex;
          align-items: center;
          gap: 6px;
          margin-top: 2px;
        }
        .dot {
          width: 8px;
          height: 8px;
          border-radius: 50%;
          background: ${statusColor};
          display: inline-block;
        }
        .power-btn {
          width: 40px;
          height: 40px;
          border-radius: 50%;
          border: 1px solid var(--divider-color, rgba(255,255,255,0.12));
          background: ${isOn ? "color-mix(in srgb, var(--primary-color) 18%, transparent)" : "transparent"};
          color: ${isOn ? "var(--primary-color)" : "var(--secondary-text-color)"};
          cursor: pointer;
          display: flex;
          align-items: center;
          justify-content: center;
          flex-shrink: 0;
        }
        .power-btn:hover { filter: brightness(1.15); }
        .progress-box {
          display: flex;
          flex-direction: column;
          gap: 6px;
        }
        .progress-track {
          height: 8px;
          border-radius: 999px;
          background: var(--divider-color, rgba(128,128,128,0.2));
          overflow: hidden;
        }
        .progress-fill {
          height: 100%;
          border-radius: 999px;
          background: var(--warning-color, #ff9800);
          transition: width 0.35s ease;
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
          background: color-mix(in srgb, var(--error-color, #f44336) 18%, transparent);
          color: var(--error-color, #f44336);
          font-weight: 500;
        }
        .controls {
          display: flex;
          flex-direction: column;
          gap: 10px;
        }
        .row {
          display: flex;
          align-items: center;
          gap: 10px;
        }
        select.recipe-select {
          flex: 1;
          min-width: 0;
          padding: 10px 12px;
          border-radius: 10px;
          border: 1px solid var(--divider-color, rgba(128,128,128,0.3));
          background: var(--secondary-background-color, rgba(128,128,128,0.1));
          color: var(--primary-text-color);
          font-size: 14px;
          font-family: inherit;
        }
        .profiles {
          display: flex;
          gap: 6px;
          flex-wrap: wrap;
        }
        .profile-btn {
          min-width: 34px;
          height: 34px;
          padding: 0 8px;
          border-radius: 10px;
          border: 1px solid var(--divider-color, rgba(128,128,128,0.25));
          background: transparent;
          color: var(--secondary-text-color);
          font-size: 13px;
          font-weight: 600;
          cursor: pointer;
        }
        .profile-btn.active {
          background: var(--primary-color);
          border-color: var(--primary-color);
          color: var(--text-primary-color, #fff);
        }
        .action-btn {
          width: 100%;
          padding: 11px 16px;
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
        }
        .action-btn.brew {
          background: var(--primary-color);
          color: var(--text-primary-color, #fff);
        }
        .action-btn.stop {
          background: var(--error-color, #f44336);
          color: #fff;
        }
        .action-btn:disabled {
          opacity: 0.45;
          cursor: not-allowed;
        }
        .meters {
          display: grid;
          grid-template-columns: repeat(3, 1fr);
          gap: 10px;
          padding-top: 6px;
          border-top: 1px solid var(--divider-color, rgba(128,128,128,0.18));
        }
        .meter-head {
          display: flex;
          justify-content: space-between;
          font-size: 11px;
          color: var(--secondary-text-color);
          margin-bottom: 4px;
        }
        .meter-val { font-weight: 600; color: var(--primary-text-color); }
        .meter-track {
          height: 5px;
          border-radius: 999px;
          background: var(--divider-color, rgba(128,128,128,0.2));
          overflow: hidden;
        }
        .meter-fill { height: 100%; border-radius: 999px; }
        .meter-fill.ok { background: var(--success-color, #4caf50); }
        .meter-fill.warn { background: var(--warning-color, #ff9800); }
        .meter-fill.crit { background: var(--error-color, #f44336); }
        .footer {
          font-size: 11px;
          color: var(--secondary-text-color);
          display: flex;
          justify-content: flex-end;
        }
      </style>
      <ha-card>
        <div class="header">
          <div class="title-wrap">
            <div class="avatar"><ha-icon icon="mdi:coffee-maker"></ha-icon></div>
            <div class="titles">
              <div class="title">${escapeHtml(c.title || "De'Longhi Coffee Lounge")}</div>
              <div class="subtitle">
                <span class="dot"></span>
                <span>${escapeHtml(status)}${stepText ? ` · ${escapeHtml(stepText)}` : ""}</span>
              </div>
            </div>
          </div>
          ${
            c.power_entity
              ? `<button class="power-btn" id="power-btn" title="Ein / Aus">
                   <ha-icon icon="mdi:power"></ha-icon>
                 </button>`
              : ""
          }
        </div>

        ${
          isBusy
            ? `<div class="progress-box">
                 <div class="progress-track">
                   <div class="progress-fill" style="width:${Math.max(4, Math.min(100, progress))}%"></div>
                 </div>
               </div>`
            : ""
        }

        ${
          activeAlarms.length
            ? `<div class="alarms">${activeAlarms
                .map((a) => `<span class="alarm-chip">⚠ ${escapeHtml(a)}</span>`)
                .join("")}</div>`
            : ""
        }

        <div class="controls">
          ${
            recipes.length
              ? `<div class="row">
                   <select class="recipe-select" id="recipe-select">
                     ${recipes
                       .map(
                         (opt) =>
                           `<option value="${escapeHtml(opt)}" ${
                             opt === currentRecipe ? "selected" : ""
                           }>${escapeHtml(opt)}</option>`
                       )
                       .join("")}
                   </select>
                 </div>`
              : ""
          }

          ${
            c.profile_entity
              ? `<div class="profiles">
                   ${profiles
                     .map(
                       (p) =>
                         `<button class="profile-btn ${
                           p === currentProfile ? "active" : ""
                         }" data-profile="${escapeHtml(p)}">P${escapeHtml(p)}</button>`
                     )
                     .join("")}
                 </div>`
              : ""
          }

          ${
            isBusy && c.stop_entity
              ? `<button class="action-btn stop" id="stop-btn">
                   <ha-icon icon="mdi:stop-circle-outline"></ha-icon>
                   <span>Zubereitung stoppen</span>
                 </button>`
              : c.brew_entity
              ? `<button class="action-btn brew" id="brew-btn" ${!isIdle ? "disabled" : ""}>
                   <ha-icon icon="mdi:coffee"></ha-icon>
                   <span>${isIdle ? `Zubereiten (${escapeHtml(currentRecipe || "Espresso")})` : escapeHtml(status)}</span>
                 </button>`
              : ""
          }
        </div>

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
            ? `<div class="footer">Bezüge gesamt: ${escapeHtml(brewsObj.state)}</div>`
            : ""
        }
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

    this.shadowRoot.querySelectorAll("[data-profile]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const option = btn.getAttribute("data-profile");
        if (option && c.profile_entity) {
          this._callService("select", "select_option", { entity_id: c.profile_entity, option });
        }
      });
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
    description: "Compact control & status card for De'Longhi Coffee Lounge machines",
    preview: true,
  });
}

console.info(`%c DELONGHI-COFFEE-CARD %c ${CARD_VERSION} `, "background:#6f4e37;color:#fff;font-weight:700", "background:#eee;color:#333");
