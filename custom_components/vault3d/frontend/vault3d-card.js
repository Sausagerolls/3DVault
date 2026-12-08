/*
 * 3DVault printer card for Home Assistant dashboards.
 *
 *   type: custom:vault3d-card
 *   device_id: <a 3DVault printer device>
 *   show_camera: true        # optional
 *
 * Served by the 3DVault integration, which adds it to every dashboard. No build step: plain
 * custom elements, so it works without HACS's frontend tooling.
 */

const CARD_VERSION = "1.0.0";

const STATE_LABELS = {
  offline: "Offline",
  idle: "Idle",
  preparing: "Preparing",
  printing: "Printing",
  paused: "Paused",
  finished: "Finished",
  failed: "Failed",
};

const STATE_COLOURS = {
  printing: "var(--info-color, #039be5)",
  preparing: "var(--info-color, #039be5)",
  paused: "var(--warning-color, #ffa600)",
  finished: "var(--success-color, #43a047)",
  failed: "var(--error-color, #db4437)",
  offline: "var(--disabled-text-color, #9e9e9e)",
  idle: "var(--secondary-text-color, #727272)",
};

const esc = (s) =>
  String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

function duration(seconds) {
  if (seconds == null || isNaN(seconds)) return null;
  const s = Math.max(0, Math.round(Number(seconds)));
  const h = Math.floor(s / 3600);
  const m = Math.round((s % 3600) / 60);
  return h ? `${h}h ${m}m` : `${m}m`;
}

function clock(iso) {
  if (!iso) return null;
  const d = new Date(iso);
  if (isNaN(d)) return null;
  const sameDay = d.toDateString() === new Date().toDateString();
  const time = d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  return sameDay ? time : `${d.toLocaleDateString([], { weekday: "short" })} ${time}`;
}

class Vault3dCard extends HTMLElement {
  static getConfigElement() {
    return document.createElement("vault3d-card-editor");
  }

  static getStubConfig(hass) {
    const entity = Object.values(hass.entities || {}).find((e) => e.platform === "vault3d" && e.device_id);
    return { device_id: entity ? entity.device_id : "", show_camera: true };
  }

  setConfig(config) {
    if (!config || !config.device_id) throw new Error("Choose a 3DVault printer");
    this._config = { show_camera: true, ...config };
    this._built = false;
    if (this._hass) this._render();
  }

  set hass(hass) {
    this._hass = hass;
    this._render();
  }

  getCardSize() {
    return this._config && this._config.show_camera ? 8 : 5;
  }

  // Entities of this printer, keyed by their translation key ("progress", "pause", …).
  _entities() {
    const out = { cameras: [] };
    for (const e of Object.values(this._hass.entities || {})) {
      if (e.device_id !== this._config.device_id || e.platform !== "vault3d") continue;
      const domain = e.entity_id.split(".")[0];
      if (domain === "camera") {
        if (e.translation_key === "printer_camera") out.cameras.unshift(e.entity_id);
        else out.cameras.push(e.entity_id);
      } else if (e.translation_key) {
        out[`${domain}.${e.translation_key}`] = e.entity_id;
      }
    }
    return out;
  }

  _state(id) {
    return id ? this._hass.states[id] : undefined;
  }

  _build() {
    if (!this.shadowRoot) this.attachShadow({ mode: "open" });
    this.shadowRoot.innerHTML = `
      <style>
        ha-card { overflow: hidden; }
        .head { display: flex; align-items: center; gap: 8px; padding: 12px 16px 8px; }
        .name { font-size: 1.15em; font-weight: 500; flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; cursor: pointer; }
        .chip { border-radius: 12px; padding: 2px 10px; font-size: 0.85em; color: #fff; white-space: nowrap; }
        .cam { position: relative; background: #000; aspect-ratio: 16 / 9; display: flex; align-items: center; justify-content: center; }
        .cam img { width: 100%; height: 100%; object-fit: contain; display: block; cursor: pointer; }
        .cam .none { color: #aaa; font-size: 0.9em; }
        .cam select { position: absolute; top: 6px; right: 6px; background: rgba(0,0,0,.55); color: #fff; border: 0; border-radius: 6px; padding: 2px 4px; }
        .body { padding: 8px 16px 12px; display: flex; flex-direction: column; gap: 10px; }
        .row { display: flex; align-items: center; gap: 8px; }
        .grow { flex: 1; min-width: 0; }
        .dim { color: var(--secondary-text-color); font-size: 0.9em; }
        .ellipsis { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
        .bar { height: 8px; border-radius: 4px; background: var(--divider-color, #e0e0e0); overflow: hidden; }
        .bar > div { height: 100%; background: var(--primary-color); transition: width .5s; }
        .stats { display: grid; grid-template-columns: repeat(auto-fit, minmax(80px, 1fr)); gap: 6px; }
        .stat { cursor: pointer; }
        .stat .v { font-weight: 500; }
        .stat .l { color: var(--secondary-text-color); font-size: 0.8em; }
        .swatch { width: 16px; height: 16px; border-radius: 50%; border: 1px solid var(--divider-color); flex: none; }
        .buttons { display: flex; flex-wrap: wrap; gap: 6px; }
        button { font: inherit; font-size: 0.9em; border: 1px solid var(--divider-color); border-radius: 18px; padding: 4px 12px; background: var(--card-background-color); color: var(--primary-text-color); cursor: pointer; }
        button.on { background: var(--primary-color); color: var(--text-primary-color, #fff); border-color: var(--primary-color); }
        button.danger { color: var(--error-color, #db4437); }
        button.warn { background: var(--warning-color, #ffa600); color: #fff; border-color: transparent; }
        button[disabled] { opacity: .5; cursor: default; }
        select.spool { font: inherit; font-size: 0.85em; max-width: 100%; background: var(--card-background-color); color: var(--primary-text-color); border: 1px solid var(--divider-color); border-radius: 6px; }
        .alert { color: var(--error-color, #db4437); font-size: 0.9em; }
        .hidden { display: none !important; }
      </style>
      <ha-card>
        <div class="head"><span class="name"></span><span class="chip"></span></div>
        <div class="cam hidden"><img alt="" /><span class="none hidden">No camera image</span><select class="camsel hidden"></select></div>
        <div class="body">
          <div class="alert hidden"></div>
          <div class="job">
            <div class="row"><span class="grow ellipsis print"></span><span class="pct"></span></div>
            <div class="bar"><div></div></div>
          </div>
          <div class="stats"></div>
          <div class="row spoolrow">
            <span class="swatch"></span>
            <div class="grow">
              <div class="row"><span class="grow ellipsis spoolname"></span><span class="dim spoolleft"></span></div>
              <div class="bar spoolbar"><div></div></div>
            </div>
          </div>
          <select class="spool"></select>
          <div class="buttons controls"></div>
          <div class="buttons switches"></div>
        </div>
      </ha-card>`;
    const $ = (s) => this.shadowRoot.querySelector(s);
    this._el = {
      name: $(".name"), chip: $(".chip"), cam: $(".cam"), img: $(".cam img"), none: $(".cam .none"), camsel: $(".camsel"),
      alert: $(".alert"), job: $(".job"), print: $(".print"), pct: $(".pct"), bar: $(".job .bar > div"), stats: $(".stats"),
      spoolrow: $(".spoolrow"), swatch: $(".swatch"), spoolname: $(".spoolname"), spoolleft: $(".spoolleft"), spoolbar: $(".spoolbar > div"),
      spool: $("select.spool"), controls: $(".controls"), switches: $(".switches"),
    };
    this._el.name.addEventListener("click", () => this._moreInfo(this._ids["sensor.state"]));
    this._el.img.addEventListener("click", () => this._moreInfo(this._camera));
    this._el.img.addEventListener("error", () => {
      this._el.none.classList.remove("hidden");
      // Try again with a fresh access token on the next update.
      this._streamFailed = true;
    });
    this._el.img.addEventListener("load", () => this._el.none.classList.add("hidden"));
    this._el.camsel.addEventListener("change", (e) => {
      this._camera = e.target.value;
      this._streamUrl = null;
      this._render();
    });
    this._el.spool.addEventListener("change", (e) => {
      const id = this._ids["select.spool"];
      if (id) this._hass.callService("select", "select_option", { entity_id: id, option: e.target.value });
    });
    this._built = true;
  }

  _money(value, currency) {
    try {
      return new Intl.NumberFormat((this._hass.locale && this._hass.locale.language) || undefined, { style: "currency", currency }).format(value);
    } catch (e) {
      return `${value.toFixed(2)} ${currency || ""}`.trim();
    }
  }

  _moreInfo(entityId) {
    if (!entityId) return;
    this.dispatchEvent(new CustomEvent("hass-more-info", { detail: { entityId }, bubbles: true, composed: true }));
  }

  _render() {
    if (!this._config || !this._hass) return;
    if (!this._built) this._build();
    const ids = (this._ids = this._entities());
    const st = (k) => this._state(ids[k]);
    const el = this._el;
    const stateObj = st("sensor.state");
    if (!stateObj) {
      el.name.textContent = "3DVault printer not found";
      el.chip.textContent = "";
      return;
    }
    const device = this._hass.devices && this._hass.devices[this._config.device_id];
    const state = stateObj.state;
    const active = ["preparing", "printing", "paused"].includes(state);
    el.name.textContent = (device && (device.name_by_user || device.name)) || "Printer";
    el.chip.textContent = STATE_LABELS[state] || state;
    el.chip.style.background = STATE_COLOURS[state] || STATE_COLOURS.idle;

    // Camera: a live MJPEG stream through Home Assistant's camera proxy. The <img> is reused
    // so the stream isn't restarted on every update.
    const cams = ids.cameras;
    if (!this._camera || !cams.includes(this._camera)) this._camera = cams[0];
    const showCam = this._config.show_camera !== false && this._camera;
    el.cam.classList.toggle("hidden", !showCam);
    el.camsel.classList.toggle("hidden", cams.length < 2);
    if (cams.length > 1) {
      el.camsel.innerHTML = cams
        .map((c) => `<option value="${esc(c)}" ${c === this._camera ? "selected" : ""}>${esc((this._state(c) || {}).attributes?.friendly_name || c)}</option>`)
        .join("");
    }
    if (showCam) {
      const cam = this._state(this._camera);
      const token = cam && cam.attributes.access_token;
      if (token) {
        const url = `/api/camera_proxy_stream/${this._camera}?token=${token}`;
        // The access token changes every few minutes; only restart the stream when the old one expires.
        if (!this._streamUrl || !this._streamUrl.startsWith(`/api/camera_proxy_stream/${this._camera}?`) || this._streamFailed) {
          this._streamUrl = url;
          this._streamFailed = false;
          el.img.src = url;
        }
      }
    }

    // Problems the printer reports.
    const alerts = stateObj.attributes.alerts || [];
    const message = stateObj.attributes.message;
    const alertText = alerts.length ? alerts.join(" · ") : state === "failed" || state === "offline" ? message : "";
    el.alert.textContent = alertText || "";
    el.alert.classList.toggle("hidden", !alertText);

    // The print.
    const progress = Number((st("sensor.progress") || {}).state) || 0;
    const printName = (st("sensor.current_print") || {}).state;
    el.job.classList.toggle("hidden", !active);
    el.print.textContent = printName && printName !== "unknown" ? printName : "Printing";
    el.pct.textContent = `${Math.round(progress)}%`;
    el.bar.style.width = `${Math.min(100, Math.max(0, progress))}%`;

    // Numbers.
    const stat = (key, label, value) => (value == null || value === "" ? "" : `<div class="stat" data-e="${esc(ids[key] || "")}"><div class="v">${esc(value)}</div><div class="l">${esc(label)}</div></div>`);
    const num = (k) => {
      const s = st(k);
      return s && !["unknown", "unavailable"].includes(s.state) ? s : null;
    };
    const layer = num("sensor.layer");
    const remaining = num("sensor.remaining");
    const finish = num("sensor.finish_time");
    const nozzle = num("sensor.nozzle_temperature");
    const bed = num("sensor.bed_temperature");
    const cost = num("sensor.print_cost");
    const queue = num("sensor.queue_length");
    const queueTime = num("sensor.queue_time");
    const temp = (s) => {
      if (!s) return null;
      const t = s.attributes.target;
      return `${Math.round(Number(s.state))}°${t ? ` / ${Math.round(t)}°` : ""}`;
    };
    const toSeconds = (s) => {
      if (!s) return null;
      const unit = s.attributes.unit_of_measurement;
      const v = Number(s.state);
      return unit === "min" ? v * 60 : unit === "h" ? v * 3600 : unit === "d" ? v * 86400 : v;
    };
    el.stats.innerHTML = [
      active ? stat("sensor.remaining", "Remaining", duration(toSeconds(remaining))) : "",
      active ? stat("sensor.finish_time", "Done at", finish ? clock(finish.state) : null) : "",
      active && layer ? stat("sensor.layer", "Layer", `${layer.state}${layer.attributes.total_layers ? ` / ${layer.attributes.total_layers}` : ""}`) : "",
      stat("sensor.nozzle_temperature", "Nozzle", temp(nozzle)),
      stat("sensor.bed_temperature", "Bed", temp(bed)),
      active && cost ? stat("sensor.print_cost", "Cost", this._money(Number(cost.state), cost.attributes.unit_of_measurement)) : "",
      queue && Number(queue.state) ? stat("sensor.queue_length", "Waiting", `${queue.state}${queueTime && Number(queueTime.state) ? ` · ${duration(toSeconds(queueTime))}` : ""}`) : "",
    ].join("");
    el.stats.querySelectorAll(".stat").forEach((n) => n.addEventListener("click", () => this._moreInfo(n.dataset.e)));

    // Spool.
    const spool = st("sensor.spool");
    const left = num("sensor.spool_left");
    const leftPct = num("sensor.spool_left_percent");
    const hasSpool = spool && !["unknown", "unavailable"].includes(spool.state);
    el.spoolrow.classList.toggle("hidden", !hasSpool);
    if (hasSpool) {
      const a = spool.attributes;
      el.swatch.style.background = a.colour || "var(--disabled-text-color)";
      el.spoolname.textContent = `${spool.state}${a.material ? ` · ${a.material}` : ""}`;
      el.spoolleft.textContent = left ? `${Math.round(Number(left.state))} g left` : "";
      const pct = leftPct ? Number(leftPct.state) : 0;
      el.spoolbar.style.width = `${pct}%`;
      el.spoolbar.style.background = pct < 10 ? "var(--warning-color, #ffa600)" : a.colour || "var(--primary-color)";
    }
    const spoolSelect = st("select.spool");
    el.spool.classList.toggle("hidden", !spoolSelect);
    if (spoolSelect && this.shadowRoot.activeElement !== el.spool) {
      el.spool.innerHTML = (spoolSelect.attributes.options || [])
        .map((o) => `<option ${o === spoolSelect.state ? "selected" : ""}>${esc(o === "None" ? "No spool loaded" : o)}</option>`)
        .join("");
      // Option text differs for None; keep values as the select's real options.
      [...el.spool.options].forEach((opt, i) => (opt.value = spoolSelect.attributes.options[i]));
    }

    // Printer controls that apply now.
    const controls = [
      ["button.pause", "Pause", ""],
      ["button.resume", "Resume", "on"],
      ["button.stop", "Stop", "danger"],
      ["light.light", st("light.light")?.state === "on" ? "Light on" : "Light off", st("light.light")?.state === "on" ? "on" : ""],
      ["button.bed_cleared", "Bed cleared", "warn"],
      ["switch.power_off_after", st("switch.power_off_after")?.state === "on" ? "Powering off after print" : "Power off after print", st("switch.power_off_after")?.state === "on" ? "on" : ""],
    ].filter(([k]) => st(k) && st(k).state !== "unavailable" && st(k).attributes.usable);
    const ctrlKey = controls.map((c) => c[0] + c[1]).join();
    if (ctrlKey !== this._ctrlKey) {
      this._ctrlKey = ctrlKey;
      el.controls.innerHTML = controls.map(([k, label, cls]) => `<button class="${cls}" data-k="${k}">${esc(label)}</button>`).join("");
      el.controls.querySelectorAll("button").forEach((b) =>
        b.addEventListener("click", () => {
          const k = b.dataset.k;
          if (k === "switch.power_off_after") {
            const on = this._state(ids[k])?.state === "on";
            const queued = Number(this._state(ids["sensor.queue_length"])?.state) || 0;
            if (!on && !confirm(`Turn the printer off when this print ends?${queued ? ` The ${queued} waiting in the queue won't start until it's back on.` : ""}`)) return;
            this._hass.callService("switch", on ? "turn_off" : "turn_on", { entity_id: ids[k] });
            return;
          }
          if (k === "light.light") {
            this._hass.callService("light", "toggle", { entity_id: ids[k] });
            return;
          }
          if (k === "button.pause" && !confirm("Pause this print?")) return;
          if (k === "button.stop" && !confirm("Stop this print? It can't be resumed.")) return;
          this._hass.callService("button", "press", { entity_id: ids[k] });
        }),
      );
    }

    // Home Assistant switches attached to the printer in 3DVault (power, lights, fans).
    const switches = (stateObj.attributes.switches || []).map((id) => this._state(id)).filter(Boolean);
    el.switches.innerHTML = switches
      .map((s) => `<button class="${s.state === "on" ? "on" : ""}" data-e="${esc(s.entity_id)}" ${["unavailable", "unknown"].includes(s.state) ? "disabled" : ""}>${esc(s.attributes.friendly_name || s.entity_id)}: ${s.state === "on" ? "On" : s.state === "off" ? "Off" : "?"}</button>`)
      .join("");
    el.switches.querySelectorAll("button").forEach((b) =>
      b.addEventListener("click", () => {
        const s = this._state(b.dataset.e);
        // Ask before cutting the printer's power, so it isn't switched off by accident.
        const power = (stateObj.attributes.power_switches || []).includes(b.dataset.e);
        const name = s?.attributes.friendly_name || b.dataset.e;
        if (s && s.state === "on" && power && !confirm(active ? `The printer is printing. Turn ${name} off anyway? The print will be ruined.` : `Turn ${name} off?`)) return;
        this._hass.callService("homeassistant", s && s.state === "on" ? "turn_off" : "turn_on", { entity_id: b.dataset.e });
      }),
    );
  }
}

class Vault3dCardEditor extends HTMLElement {
  setConfig(config) {
    this._config = { ...config };
    this._render();
  }

  set hass(hass) {
    this._hass = hass;
    this._render();
  }

  _render() {
    if (!this._hass || !this._config) return;
    if (!this._form) {
      this._form = document.createElement("ha-form");
      this._form.schema = [
        { name: "device_id", required: true, selector: { device: { filter: { integration: "vault3d" } } } },
        { name: "show_camera", selector: { boolean: {} } },
      ];
      this._form.computeLabel = (s) => ({ device_id: "Printer", show_camera: "Show camera" })[s.name] || s.name;
      this._form.addEventListener("value-changed", (e) => {
        this._config = { ...this._config, ...e.detail.value };
        this.dispatchEvent(new CustomEvent("config-changed", { detail: { config: this._config }, bubbles: true, composed: true }));
      });
      this.appendChild(this._form);
    }
    this._form.hass = this._hass;
    this._form.data = { show_camera: true, ...this._config };
  }
}

if (!customElements.get("vault3d-card")) customElements.define("vault3d-card", Vault3dCard);
if (!customElements.get("vault3d-card-editor")) customElements.define("vault3d-card-editor", Vault3dCardEditor);

window.customCards = window.customCards || [];
if (!window.customCards.some((c) => c.type === "vault3d-card")) {
  window.customCards.push({
    type: "vault3d-card",
    name: "3DVault printer",
    description: "A 3DVault printer: camera, progress, spool, controls and switches.",
    preview: false,
    documentationURL: "https://github.com/Sausagerolls/3DVault/blob/main/custom_components/vault3d/README.md",
  });
}

console.info(`%c 3DVAULT-CARD %c ${CARD_VERSION} `, "color:#fff;background:#1e88e5;font-weight:700", "color:#1e88e5");
