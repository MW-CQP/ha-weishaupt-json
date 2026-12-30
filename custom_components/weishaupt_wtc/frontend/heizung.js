// Dashboard der Weishaupt-Heizung: ein eigenes Panel in der Seitenleiste.
// Alle Änderungen sind zunächst Entwürfe. Geschrieben wird erst mit "Speichern".

const DAYS = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"];
const QUARTERS = 96;
const MAX_POINTS = 15;
const SVG = "http://www.w3.org/2000/svg";

const HEATING = ["Absenk", "Normal", "Komfort"];
const PROGRAMS = {
  mod_hc_roomtimeprogramm_1_03: ["Heizung 1", HEATING],
  mod_hc_roomtimeprogramm_2_03: ["Heizung 2", HEATING],
  mod_hc_roomtimeprogramm_3_03: ["Heizung 3", HEATING],
  mod_dhw_ww_prog_1_03: ["Warmwasser", ["Absenk", "Normal"]],
  mod_dhw_zirk_prog_1_03: ["Zirkulation", ["Aus", "Ein"]],
};
const LEVEL_COLOR = {
  Absenk: "var(--low)", Normal: "var(--mid)", Komfort: "var(--high)",
  Aus: "var(--low)", Ein: "var(--high)",
};

const SLOPE = "mod_hc_heat_slope_02";
const SHIFT = "mod_hc_heat_slope_parallel_shift_02";
const NORMAL = "mod_hc_room_des_level_2_02";
const COMFORT = "mod_hc_room_des_level_3_02";
const SUMMER = "mod_hc_heating_limit_outside_02";
const FLOW_MIN = "mod_hc_temp_flow_heat_min_02";
const FLOW_MAX = "mod_hc_temp_flow_heat_max_02";
const OUTSIDE = "mod_hc_temperature_array_01";
const OUTSIDE_MIXED = "mod_hc_temp_outside_mixed_02";
const FLOW_TARGET = "mod_hc_act_temp_flow_des_02";
const MODE = "mod_hc_prog_switch_user_02";
const FLOW = "vpt2_flow_temperature_02";
const RETURN = "return_temperature_02";
const WATER = "mod_dhw_temperature_dhw_02";
const VACATION_START = "mod_hc_vacation_date_start_02";
const VACATION_END = "mod_hc_vacation_date_end_02";

const HISTORY = [
  [RETURN, "Rücklauf", "var(--series-1)"],
  [FLOW, "Vorlauf", "var(--series-2)"],
  [OUTSIDE, "Außen", "var(--series-3)"],
  [WATER, "Warmwasser", "var(--series-4)"],
];

// Wärmestatistik: Schlüssel, Beschriftung und Farbe
const HEAT = [
  ["heizung", "Heizung", "var(--series-2)"],
  ["warmwasser", "Warmwasser", "var(--series-4)"],
];

/** Element bauen. Texte kommen immer als Textknoten hinein, nie als HTML. */
function h(tag, props = {}, ...children) {
  const svg = ["svg", "g", "path", "line", "rect", "circle", "text", "polyline"].includes(tag);
  const element = svg ? document.createElementNS(SVG, tag) : document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (key.startsWith("on")) element.addEventListener(key.slice(2), value);
    else if (value === true) element.setAttribute(key, "");
    else if (value !== false && value != null) element.setAttribute(key, value);
  }
  element.append(...children.flat().filter((child) => child != null));
  return element;
}

const number = (value) => value.toLocaleString("de-DE", { maximumFractionDigits: 1 });
/** Runde Achsenwerte ab 0, der letzte liegt nicht unter high. */
function niceTicks(high) {
  const power = 10 ** Math.floor(Math.log10(Math.max(high, 1)));
  const step = [0.2, 0.5, 1, 2].map((factor) => factor * power).find((size) => high / size <= 6);
  return Array.from({ length: Math.max(1, Math.ceil(high / step)) + 1 }, (_, i) => i * step);
}

const clock = (quarter) =>
  `${String(Math.floor(quarter / 4)).padStart(2, "0")}:${String((quarter % 4) * 15).padStart(2, "0")}`;

/** "00:00 Absenk, 05:30 Komfort" -> 96 Niveaus, eines je Viertelstunde. */
function parseDay(text) {
  const day = [];
  for (const [, hour, minute, level] of text.matchAll(/(\d+):(\d+) (\S+?)(?:,|$)/g)) {
    day.length = Math.ceil((hour * 60 + Number(minute)) / 15);
    day.push(...Array(QUARTERS - day.length).fill(level));
  }
  return day;
}

const switchPoints = (day) => day.flatMap((level, i) => (level === day[i - 1] ? [] : [[i, level]]));
const formatDay = (day) => switchPoints(day).map(([i, level]) => `${clock(i)} ${level}`).join(", ");

/**
 * Vorlaufsolltemperatur, Näherung. Weishaupt veröffentlicht keine Formel. Die beiden Faktoren
 * sind an das Diagramm "Werkseinstellung Heizkurve" der Anleitung 83309301 angepasst
 * (Abweichung im Mittel 0,6 K, höchstens 1,7 K).
 */
function flowTarget(outside, room, slope, shift, low, high) {
  const difference = room - outside;
  const flow = room + shift + (slope / 10) * (1.1135 * difference - 0.00762 * difference ** 2);
  return Math.min(high, Math.max(low, flow));
}

const STYLE = `
:host { display: block; min-height: 100%; background: var(--primary-background-color);
  color: var(--primary-text-color); font-size: 14px;
  --low: #f8d4a0; --mid: #f0953a; --high: #b9460f;
  --series-1: #257de0; --series-2: #f47230; --series-3: #00b894; --series-4: #f2a600;
  --panel: var(--ha-card-background, var(--card-background-color, #fff)); }
:host([dark]) { color-scheme: dark;
  --series-1: #338ced; --series-2: #e76624; --series-3: #00a888; --series-4: #d28e05; }
header { display: flex; align-items: center; gap: 8px; min-height: 56px; padding: 0 12px;
  background: var(--app-header-background-color, var(--primary-color));
  color: var(--app-header-text-color, #fff); position: sticky; top: 0; z-index: 3; }
h1 { font-size: 20px; font-weight: 400; margin: 0; }
h2 { font-size: 16px; font-weight: 500; margin: 0 0 12px; }
nav { display: flex; flex-wrap: wrap; gap: 4px; padding: 8px 12px 0; }
button { font: inherit; color: inherit; cursor: pointer; border-radius: 8px;
  border: 1px solid var(--divider-color); background: var(--panel); padding: 8px 14px; }
button:disabled { opacity: .5; cursor: default; }
button:focus-visible, input:focus-visible, select:focus-visible
  { outline: 2px solid var(--primary-color); outline-offset: 1px; }
button[aria-pressed=true], button[aria-selected=true]
  { border-color: var(--primary-color); box-shadow: inset 0 0 0 1px var(--primary-color); }
button.primary:not(:disabled) { background: var(--primary-color);
  color: var(--text-primary-color, #fff); border-color: transparent; }
main, footer { padding: 12px; display: grid; gap: 12px; max-width: 1280px; margin: auto;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 340px), 1fr)); align-items: start; }
footer { padding-top: 0; }
dl { display: flex; flex-wrap: wrap; gap: 8px 24px; margin: 0; }
dt { color: var(--secondary-text-color); font-size: 12px; }
dd { margin: 0; }
main[hidden] { display: none; }
section { background: var(--panel); border: 1px solid var(--divider-color); border-radius: 12px;
  padding: 16px; min-width: 0; }
section.wide { grid-column: 1 / -1; }
.muted, small { color: var(--secondary-text-color); }
.tiles { display: grid; gap: 12px; grid-template-columns: repeat(auto-fit, minmax(140px, 1fr)); }
.tile { text-align: left; padding: 14px; border-radius: 12px; }
.tile b { display: block; font-size: 26px; font-weight: 500; margin-top: 4px; }
.row { display: flex; justify-content: space-between; align-items: center; gap: 12px; width: 100%;
  padding: 8px 0; border: 0; border-radius: 0; background: none; text-align: left;
  border-top: 1px solid var(--divider-color); }
.row:first-of-type { border-top: 0; }
.row > :last-child { text-align: right; }
input, select { font: inherit; color: inherit; background: var(--primary-background-color);
  border: 1px solid var(--divider-color); border-radius: 8px; padding: 6px 8px; max-width: 170px; }
.changed input, .changed select { border-color: var(--primary-color);
  box-shadow: 0 0 0 1px var(--primary-color); }
.bar { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin-top: 12px; }
.message { flex: 1 1 200px; }
.error { color: var(--error-color, #db4437); }
.alert { border-color: var(--error-color, #db4437); }
.legend { display: flex; flex-wrap: wrap; gap: 4px 16px; margin-bottom: 8px; }
.key { display: inline-block; width: 12px; height: 12px; border-radius: 3px; margin-right: 6px;
  vertical-align: -1px; border: 1px solid rgba(0, 0, 0, .25); box-sizing: border-box; }
svg { display: block; width: 100%; overflow: visible; }
svg text { fill: var(--secondary-text-color); font-size: 12px; }
.grid { stroke: var(--divider-color); }
.scroll { overflow-x: auto; }
table { border-collapse: collapse; width: 100%; font-variant-numeric: tabular-nums; }
th { font-weight: 500; vertical-align: bottom; min-width: 74px; }
th, td { padding: 6px 10px; text-align: right; border-bottom: 1px solid var(--divider-color); }
th.text, td.text { text-align: left; white-space: nowrap; }
.errors th:first-child, .errors td:first-child { position: sticky; left: 0; background: var(--panel); }
.share { display: flex; gap: 2px; height: 14px; margin: 4px 0; }
.share i { border-radius: 4px; min-width: 2px; }
summary { cursor: pointer; margin-top: 8px; }
.count { display: grid; grid-template-columns: minmax(120px, 2fr) 3fr 48px; gap: 10px;
  align-items: center; padding: 4px 0; }
.count i { height: 12px; border-radius: 0 4px 4px 0; background: var(--series-1); }
.count span:last-child { text-align: right; font-variant-numeric: tabular-nums; }
.week { display: grid; grid-template-columns: 28px 1fr; gap: 8px; align-items: center;
  user-select: none; -webkit-user-select: none; margin-top: 16px; }
.hours { position: relative; height: 16px; }
.hours span { position: absolute; transform: translateX(-50%); font-size: 12px; }
.day { position: relative; height: 36px; border: 1px solid #8a8a8a; overflow: hidden;
  cursor: crosshair; touch-action: pan-y; }
.day i { position: absolute; top: 0; bottom: 0; }
.day::after { content: ""; position: absolute; inset: 0; pointer-events: none; background:
  repeating-linear-gradient(90deg, rgba(0,0,0,.38) 0 1px, transparent 1px calc(100% / 24)),
  repeating-linear-gradient(90deg, rgba(0,0,0,.28) 0 1px, transparent 1px calc(100% / 96))
    bottom / 100% 25% no-repeat; }
.day.changed { outline: 2px solid var(--primary-color); outline-offset: 1px; }
fieldset { border: 1px solid var(--divider-color); border-radius: 8px; margin: 12px 0 0; padding: 12px;
  display: flex; flex-wrap: wrap; gap: 10px 16px; align-items: center; }
fieldset[hidden] { display: none; }
@media (max-width: 500px) { .hours span:nth-child(even) { display: none; } }
`;

class WeishauptPanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._ids = {}; // Variablenname -> entity_id
    this._drafts = new Map(); // entity_id -> neuer Wert
    this._updaters = [];
    this._program = null;
    this._week = null; // Entwurf des gewählten Zeitprogramms
    this._level = null;
  }

  set panel(panel) {
    this._panel = panel;
  }

  set narrow(narrow) {
    this._narrow = narrow;
    if (this._menu) this._menu.narrow = narrow;
  }

  set hass(hass) {
    const old = this._hass;
    this._hass = hass;
    this.toggleAttribute("dark", !!hass.themes?.darkMode);
    if (this._menu) this._menu.hass = hass;
    if (!old) this._start();
    else if (Object.values(this._ids).some((id) => old.states[id] !== hass.states[id])) this._update();
  }

  connectedCallback() {
    this._resize = new ResizeObserver(() => this._update());
    this._resize.observe(this);
    this._timer = setInterval(() => this._loadHistory(), 300000);
  }

  disconnectedCallback() {
    this._resize.disconnect();
    clearInterval(this._timer);
  }

  async _start() {
    const entry = this._panel.config.entry_id;
    try {
      const entities = await this._hass.callWS({ type: "config/entity_registry/list" });
      for (const { config_entry_id, unique_id, entity_id } of entities) {
        // unique_id = Eintrag _ zehnstellige Adresse _ Variable
        if (config_entry_id === entry) this._ids[unique_id.slice(entry.length + 12)] = entity_id;
      }
      this._program = Object.keys(PROGRAMS).find((name) => this._ids[`${name}_0`]);
      this._build();
    } catch (err) {
      this.shadowRoot.replaceChildren(h("p", {}, `Das Dashboard konnte nicht geladen werden: ${err.message}`));
      return;
    }
    this._update();
    this._loadHistory();
  }

  _update() {
    for (const update of this._updaters) update();
  }

  // --- Werte -------------------------------------------------------------

  _state(name) {
    const state = this._hass.states[this._ids[name]];
    return state && !["unavailable", "unknown"].includes(state.state) ? state : null;
  }

  /** Zahl aus dem Entwurf oder von der Heizung, NaN wenn nicht vorhanden. */
  _number(name, draft = false) {
    const value = (draft ? this._drafts.get(this._ids[name]) : null) ?? this._state(name)?.state;
    return value == null || value === "" ? NaN : Number(value);
  }

  _text(name) {
    const state = this._state(name);
    return state ? this._hass.formatEntityState(state) : "–";
  }

  _moreInfo(name) {
    this.dispatchEvent(new CustomEvent("hass-more-info", {
      bubbles: true, composed: true, detail: { entityId: this._ids[name] },
    }));
  }

  // --- Aufbau ------------------------------------------------------------

  _build() {
    this._menu = document.createElement("ha-menu-button");
    this._menu.hass = this._hass;
    this._menu.narrow = this._narrow;
    const pages = {
      Übersicht: this._overview(),
      Statistik: this._statisticPage(),
      Heizkurve: this._curvePage(),
      Zeitprogramme: this._programPage(),
      Einstellungen: this._settingsPage(),
      Fehler: this._errorPage(),
    };
    const tabs = Object.entries(pages).map(([title, page], index) => {
      page.hidden = index > 0;
      return h("button", {
        role: "tab", "aria-selected": String(index === 0),
        onclick: (event) => {
          for (const other of Object.values(pages)) other.hidden = other !== page;
          for (const tab of tabs) tab.setAttribute("aria-selected", String(tab === event.target));
          this._update(); // Diagramme brauchen die sichtbare Breite
        },
      }, title);
    });
    this.shadowRoot.replaceChildren(
      h("style", {}, STYLE),
      h("header", {}, this._menu, h("h1", {}, "Heizung")),
      h("nav", { role: "tablist" }, tabs),
      ...Object.values(pages),
      this._idData(),
    );
  }

  /** ID-Daten aller Geräte, unter jeder Seite. Was ein Gerät nicht meldet, fehlt. */
  _idData() {
    const format = (value) => (typeof value === "number" ? value.toLocaleString("de-DE") : value);
    return h("footer", {}, this._panel.config.devices.map((device) => h("section", {},
      h("dl", {}, Object.entries(device).filter(([, value]) => value).map(([label, value]) =>
        h("div", {}, h("dt", {}, label), h("dd", {}, format(value))))))));
  }

  _row(name, label) {
    if (!this._ids[name]) return null;
    const value = h("span");
    this._updaters.push(() => { value.textContent = this._text(name); });
    return h("button", { class: "row", onclick: () => this._moreInfo(name) }, h("span", {}, label), value);
  }

  _tile(name, label) {
    if (!this._ids[name]) return null;
    const value = h("b");
    this._updaters.push(() => { value.textContent = this._text(name); });
    return h("button", { class: "tile", onclick: () => this._moreInfo(name) }, label, value);
  }

  _overview() {
    const fault = h("section", { class: "wide alert" });
    this._updaters.push(() => {
      const kind = this._state("module_1_u8_0c");
      fault.hidden = !kind || kind.state === "kein Fehler";
      fault.textContent = `⚠ ${this._text("module_1_u8_0c")}: ${this._text("module_1_u16_0c")}`;
    });
    fault.hidden = true;
    return h("main", {},
      fault,
      h("div", { class: "tiles", style: "grid-column: 1 / -1" },
        this._tile(OUTSIDE, "Außentemperatur"),
        this._tile(FLOW, "Vorlauf"),
        this._tile(WATER, "Warmwasser"),
        this._tile("vpt2_actual_power_02", "Wärmeleistung"),
        this._tile("hs_operation_mode_status_00_b1", "Flamme"),
        this._tile("vpt2_pressure_02", "Anlagendruck")),
      this._historyCard(),
      h("section", {}, h("h2", {}, "Kessel"),
        this._row("hs_act_operation_mode_00", "Betriebsart"),
        this._row("burner_operation_phase_00", "Brenner"),
        this._row("we_monitor_status_00", "Betriebsphase"),
        this._row("hs_capacity_rel_00", "Brennerleistung"),
        this._row(RETURN, "Rücklauf"),
        this._row("flue_temperature_00", "Abgas"),
        this._row("vpt2_flow_volume_02", "Volumenstrom"),
        this._row("setpoint_boiler_pump_02", "Pumpe"),
        this._row("eea_n_burner_on_00", "Brennerstarts"),
        this._row("eea_h_burner_on_00", "Betriebsstunden")),
      h("section", {}, h("h2", {}, "Heizkreis"),
        this._row("mod_hc_act_fct_status_04", "Betriebsart"),
        this._row("mod_hc_act_fct_status_03", "Status"),
        this._row("mod_hc_act_temp_room_des_02", "Raum-Soll"),
        this._row(FLOW_TARGET, "Vorlauf-Soll"),
        this._row(OUTSIDE_MIXED, "Außentemperatur gemittelt")),
      h("section", {}, h("h2", {}, "Warmwasser"),
        this._row("mod_dhw_dhw_actual_status_02", "Status"),
        this._row(WATER, "Ist"),
        this._row("mod_dhw_actual_setpoint_dhw_02", "Soll")),
      this._energyCard(),
    );
  }

  _energyCard() {
    const body = h("div");
    this._updaters.push(() => body.replaceChildren(
      ...[["Gestern", "1a"], ["Laufender Monat", "26"], ["Laufendes Jahr", "32"]].map(([label, sub]) => {
        const heating = this._number(`dev_stat_hs_qntyheat_hc_${sub}`);
        const water = this._number(`dev_stat_hs_qntyheat_dhw_${sub}`);
        if (Number.isNaN(heating + water)) return h("p", { class: "muted" }, `${label}: –`);
        return h("div", { style: "margin-bottom: 12px" },
          h("div", { class: "row", style: "padding: 0" }, label, h("b", {}, `${number(heating + water)} kWh`)),
          h("div", { class: "share" },
            h("i", { style: `flex: ${heating}; background: var(--series-2)` }),
            h("i", { style: `flex: ${water}; background: var(--series-4)` })),
          h("small", {}, `Heizung ${number(heating)} kWh, Warmwasser ${number(water)} kWh`));
      })));
    return h("section", {}, h("h2", {}, "Erzeugte Wärme"), this._legend([
      ["Heizung", "var(--series-2)"], ["Warmwasser", "var(--series-4)"]]), body);
  }

  _legend(items) {
    return h("div", { class: "legend" }, items.map(([label, color]) =>
      h("span", {}, h("span", { class: "key", style: `background: ${color}` }), label)));
  }

  /** Achsen und Gitter. Liefert die Umrechnung von Werten in Bildpunkte. */
  _axes(svg, height, [x0, x1], [y0, y1], xTicks, yTicks) {
    const width = Math.max(260, svg.parentElement?.clientWidth || 0);
    const x = (value) => 34 + ((value - x0) / (x1 - x0)) * (width - 44);
    const y = (value) => 8 + ((y1 - value) / (y1 - y0)) * (height - 32);
    svg.setAttribute("viewBox", `0 0 ${width} ${height}`);
    svg.replaceChildren(
      ...yTicks.flatMap((tick) => [
        h("line", { class: "grid", x1: x(x0), x2: x(x1), y1: y(tick), y2: y(tick) }),
        h("text", { x: 28, y: y(tick) + 4, "text-anchor": "end" }, String(tick))]),
      ...xTicks.map(([tick, label]) =>
        h("text", { x: x(tick), y: height - 6, "text-anchor": "middle" }, label)),
    );
    return { x, y, width };
  }

  // --- Temperaturverlauf ---------------------------------------------------

  async _loadHistory() {
    const ids = HISTORY.map(([name]) => this._ids[name]).filter(Boolean);
    if (!ids.length || !this.isConnected) return;
    const end = Date.now();
    const start = end - 86400000;
    try {
      const data = await this._hass.callWS({
        type: "history/history_during_period", entity_ids: ids,
        start_time: new Date(start).toISOString(), end_time: new Date(end).toISOString(),
        minimal_response: true, no_attributes: true, significant_changes_only: false,
      });
      this._history = { start, end, data };
    } catch (err) {
      this._history = { error: err.message };
    }
    this._drawHistory();
  }

  _historyCard() {
    const svg = h("svg", { role: "img", "aria-label": "Temperaturen der letzten 24 Stunden" });
    const readout = h("p", { class: "muted", style: "min-height: 1.4em; margin: 4px 0 0" });
    const hint = "Zeiger auf das Diagramm halten, um Werte abzulesen.";
    let pick = () => {};
    this._drawHistory = () => {
      if (!this._history) return;
      const { start, end, data, error } = this._history;
      if (error) {
        readout.textContent = `Verlauf nicht verfügbar: ${error}`;
        return;
      }
      const series = HISTORY.map(([name, label, color]) => ({
        label, color,
        points: (data[this._ids[name]] ?? [])
          .map((point) => [point.lu * 1000, point.s === "" ? NaN : Number(point.s)])
          .filter(([, value]) => Number.isFinite(value))
          .map(([time, value]) => [Math.max(time, start), value]),
      })).filter(({ points }) => points.length);
      const values = series.flatMap(({ points }) => points.map(([, value]) => value));
      const low = Math.floor(values.reduce((a, b) => Math.min(a, b), 0) / 10) * 10;
      const high = Math.ceil(values.reduce((a, b) => Math.max(a, b), 60) / 10) * 10;
      const yTicks = [];
      for (let tick = low; tick <= high; tick += 10) yTicks.push(tick);
      const xTicks = [];
      const hour = new Date(start);
      for (hour.setHours(hour.getHours() + 1, 0, 0, 0); hour < end; hour.setHours(hour.getHours() + 1)) {
        if (hour.getHours() % 4 === 0) xTicks.push([hour.getTime(), `${hour.getHours()} Uhr`]);
      }
      const { x, y, width } = this._axes(svg, 260, [start, end], [low, high], xTicks, yTicks);
      for (const { points, color } of series) {
        // Der letzte Wert gilt bis jetzt weiter.
        const line = [...points, [end, points.at(-1)[1]]];
        svg.append(h("polyline", {
          points: line.map(([time, value]) => `${x(time).toFixed(1)},${y(value).toFixed(1)}`).join(" "),
          fill: "none", stroke: color, "stroke-width": 2, "stroke-linejoin": "round",
        }));
      }
      const cursor = h("line", { y1: 8, y2: 236, stroke: "var(--secondary-text-color)", visibility: "hidden" });
      svg.append(cursor);
      readout.textContent = series.length ? hint : "Noch keine Aufzeichnung vorhanden.";
      pick = (event) => {
        const box = svg.getBoundingClientRect();
        const position = ((event.clientX - box.left) / box.width) * width;
        const time = Math.min(end, Math.max(start, start + ((position - 34) / (width - 44)) * (end - start)));
        cursor.setAttribute("x1", x(time));
        cursor.setAttribute("x2", x(time));
        cursor.setAttribute("visibility", "visible");
        const at = new Date(time).toLocaleTimeString("de-DE", { hour: "2-digit", minute: "2-digit" });
        readout.textContent = `${at} Uhr: ` + series.map(({ label, points }) => {
          const point = points.findLast(([t]) => t <= time);
          return `${label} ${point ? number(point[1]) : "–"} °C`;
        }).join(", ");
      };
    };
    this._updaters.push(() => this._drawHistory());
    svg.addEventListener("pointermove", (event) => pick(event));
    svg.addEventListener("pointerdown", (event) => pick(event));
    svg.addEventListener("pointerleave", () => this._drawHistory());
    return h("section", { class: "wide" }, h("h2", {}, "Temperaturen in °C, letzte 24 Stunden"),
      this._legend(HISTORY.filter(([name]) => this._ids[name]).map(([, label, color]) => [label, color])),
      h("div", {}, svg), readout);
  }

  // --- Einstellungen -------------------------------------------------------

  /** Eingabefeld für einen Wert. Eingaben landen im Entwurf. */
  _field(name, label) {
    const id = this._ids[name];
    if (!id) return null;
    const domain = id.split(".")[0];
    const input = domain === "select" ? h("select")
      : h("input", { type: domain, required: true, step: domain === "time" ? 900 : null });
    const unit = h("small");
    const row = h("label", { class: "row" }, h("span", {}, label), h("span", {}, input, " ", unit));
    // Zahlen kommen als "10.0", Uhrzeiten als "22:30:00".
    const normalize = (value) =>
      domain === "number" ? String(Number(value)) : domain === "time" ? value.slice(0, 5) : value;
    const update = () => {
      const state = this._state(name);
      input.disabled = !state || this._saving;
      if (!state) return;
      if (domain === "select" && input.options.length !== state.attributes.options.length) {
        input.replaceChildren(...state.attributes.options.map((option) => h("option", { value: option }, option)));
      }
      if (domain === "number") {
        const { min, max, step, unit_of_measurement } = state.attributes;
        Object.assign(input, { min, max, step });
        unit.textContent = unit_of_measurement ?? "";
        input.title = `${number(min)} bis ${number(max)}`;
      }
      const draft = this._drafts.get(id);
      if (draft === undefined && this.shadowRoot.activeElement !== input) input.value = normalize(state.state);
      row.classList.toggle("changed", draft !== undefined);
    };
    input.addEventListener("input", () => {
      if (input.value === normalize(this._state(name)?.state ?? "")) this._drafts.delete(id);
      else this._drafts.set(id, input.value);
      this._update();
    });
    this._updaters.push(update);
    row.field = { id, name, label, input, domain };
    return row;
  }

  async _saveField({ id, domain, input }) {
    const [service, key] = {
      number: ["set_value", "value"], select: ["select_option", "option"],
      time: ["set_value", "time"], date: ["set_value", "date"],
    }[domain];
    const value = domain === "number" ? Number(input.value) : input.value;
    await this._hass.callService(domain, service, { entity_id: id, [key]: value }, undefined, false);
    this._drafts.delete(id);
  }

  /** Karte mit Feldern, die gemeinsam gespeichert werden, in der angegebenen Reihenfolge. */
  _settingsCard(title, fields, note, ...before) {
    const rows = fields.map(([name, label]) => this._field(name, label)).filter(Boolean);
    const changed = () => rows.map((row) => row.field).filter(({ id }) => this._drafts.has(id));
    return h("section", {}, h("h2", {}, title), ...before, rows,
      note ? h("p", { class: "muted" }, note) : null,
      this._saveBar(() => changed().length > 0,
        async () => {
          const invalid = changed().find(({ input }) => !input.checkValidity());
          if (invalid) throw new Error(`${invalid.label}: ${invalid.input.validationMessage}`);
          const dates = Object.fromEntries(rows.map(({ field }) => [field.name, field.input.value]));
          if (dates[VACATION_START] > dates[VACATION_END]) throw new Error("Das Ende liegt vor dem Beginn.");
          for (const field of changed()) await this._saveField(field);
        },
        () => {
          for (const { id } of changed()) this._drafts.delete(id);
        }));
  }

  _saveBar(isChanged, save, discard) {
    const message = h("span", { class: "message", role: "status" });
    const run = async () => {
      // save prüft zuerst die Eingaben. Gesperrte Felder gelten im Browser immer als gültig.
      const task = save();
      this._saving = true;
      message.className = "message";
      message.textContent = "Wird gespeichert …";
      this._update();
      try {
        await task;
        message.textContent = "Gespeichert.";
      } catch (err) {
        message.className = "message error";
        message.textContent = `Speichern abgebrochen: ${err.message}`;
      }
      this._saving = false;
      this._update();
    };
    const saveButton = h("button", { class: "primary", onclick: run }, "Speichern");
    const discardButton = h("button", {
      onclick: () => {
        discard();
        message.textContent = "";
        this._update();
      },
    }, "Verwerfen");
    this._updaters.push(() => {
      saveButton.disabled = discardButton.disabled = this._saving || !isChanged();
    });
    return h("div", { class: "bar" }, saveButton, discardButton, message);
  }

  _settingsPage() {
    return h("main", { hidden: true },
      this._settingsCard("Betriebsart", [[MODE, "Heizkreis"]]),
      this._settingsCard("Warmwasser", [
        ["mod_dhw_dhw_setpoint_standard_02", "Temperatur Normal"],
        ["mod_dhw_dhw_setpoint_reduced_02", "Temperatur Absenk"],
        ["mod_dhw_status_1x_dhw_02", "Warmwasser-Push"]]),
      this._settingsCard("Party/Heizpause", [
        ["mod_hc_party_temp_index_02", "Niveau"],
        ["mod_hc_party_starttime_02", "Beginn"],
        ["mod_hc_party_endtime_02", "Ende"],
        ["mod_hc_party_modus_active_02", "Party/Heizpause"]], "Uhrzeiten nur in Viertelstunden."),
      this._settingsCard("Urlaub", [
        ["mod_hc_vacation_temp_index_02", "Niveau"],
        [VACATION_START, "Beginn"],
        [VACATION_END, "Ende"],
        ["mod_hc_vacation_modus_active_02", "Urlaub"]]),
    );
  }

  // --- Heizkurve -----------------------------------------------------------

  _curvePage() {
    const svg = h("svg", { role: "img", "aria-label": "Heizkurve: Vorlauftemperatur über Außentemperatur" });
    const table = h("table");
    const now = h("p", { class: "muted" });
    const levels = [["Normal", NORMAL, "var(--mid)"], ["Komfort", COMFORT, "var(--high)"]];
    this._updaters.push(() => {
      const low = this._number(FLOW_MIN);
      const high = this._number(FLOW_MAX);
      const curve = (room, draft) => (outside) => flowTarget(
        outside, this._number(room, draft), this._number(SLOPE, draft), this._number(SHIFT, draft),
        Number.isNaN(low) ? 0 : low, Number.isNaN(high) ? 80 : high);
      const { x, y } = this._axes(svg, 320, [25, -20], [20, 80],
        [20, 15, 10, 5, 0, -5, -10, -15, -20].map((tick) => [tick, `${tick}°`]),
        [20, 30, 40, 50, 60, 70, 80]);
      const summer = this._number(SUMMER, true);
      if (summer < 25) {
        svg.append(
          h("rect", { x: x(25), y: y(80), width: x(summer) - x(25), height: y(20) - y(80),
            fill: "var(--secondary-text-color)", opacity: 0.12 }),
          h("text", { x: x(25) + 6, y: y(80) + 16 }, "Sommer"));
      }
      const draw = (flow, color, dashed) => {
        const points = [];
        for (let outside = 25; outside >= -20; outside--) {
          if (Number.isFinite(flow(outside))) points.push(`${x(outside)},${y(flow(outside))}`);
        }
        svg.append(h("polyline", { points: points.join(" "), fill: "none", stroke: color,
          "stroke-width": 2, "stroke-dasharray": dashed ? "5 5" : null }));
      };
      const changed = [SLOPE, SHIFT, NORMAL, COMFORT].some((name) => this._drafts.has(this._ids[name]));
      for (const [, room, color] of levels) {
        if (changed) draw(curve(room, false), color, true);
        draw(curve(room, true), color, false);
      }
      const outside = this._number(OUTSIDE_MIXED);
      const target = this._number(FLOW_TARGET);
      if (outside >= -20 && outside <= 25 && target >= 20 && target <= 80) {
        svg.append(h("circle", { cx: x(outside), cy: y(target), r: 6, fill: "var(--series-1)",
          stroke: "var(--panel)", "stroke-width": 2 }));
      }
      now.textContent = `Jetzt: Vorlauf-Soll ${this._text(FLOW_TARGET)} bei ${this._text(OUTSIDE_MIXED)} `
        + "gemittelter Außentemperatur (blauer Punkt)."
        + (changed ? " Gestrichelt: bisherige Einstellung." : "");
      const temperatures = [15, 10, 5, 0, -5, -10, -15];
      table.replaceChildren(
        h("tr", {}, h("th", { class: "text" }, "Außen"), temperatures.map((t) => h("th", { style: "min-width: 0" }, `${t}°`))),
        ...levels.map(([label, room]) => h("tr", {}, h("td", { class: "text" }, label), temperatures.map((t) => {
          const flow = curve(room, true)(t);
          return h("td", {}, Number.isFinite(flow) ? `${Math.round(flow)}°` : "–");
        }))));
    });
    return h("main", { hidden: true },
      h("section", { class: "wide" }, h("h2", {}, "Vorlauftemperatur in °C über Außentemperatur"),
        this._legend(levels.map(([label, , color]) => [label, color])),
        h("div", {}, svg), now, h("div", { class: "scroll" }, table),
        h("p", { class: "muted" }, "Die Kurve ist nach dem Diagramm in der Weishaupt-Anleitung angenähert "
          + "und kann um etwa 2 K abweichen.")),
      this._settingsCard("Heizkurve einstellen", [[SLOPE, "Steilheit"], [SHIFT, "Parallelverschiebung"]],
        "Kalt bei Frost: Steilheit erhöhen. Kalt bei mildem Wetter: Parallelverschiebung erhöhen."),
      this._settingsCard("Raumtemperaturen", [
        [COMFORT, "Komfort"], [NORMAL, "Normal"], ["mod_hc_room_des_level_1_02", "Absenk"],
        [SUMMER, "Sommer/Winter-Umschaltung"]]));
  }

  // --- Zeitprogramme -------------------------------------------------------

  /** Woche von der Heizung, null solange sie nicht vollständig gelesen ist. */
  _storedWeek() {
    const week = DAYS.map((_, day) => parseDay(this._state(`${this._program}_${day}`)?.state ?? ""));
    return week.every((day) => day.length === QUARTERS && !day.includes(undefined)) ? week : null;
  }

  _changedDays() {
    const stored = this._week && this._storedWeek();
    return stored ? DAYS.map((_, i) => i).filter((i) => formatDay(this._week[i]) !== formatDay(stored[i])) : [];
  }

  _programPage() {
    if (!this._program) return h("main", { hidden: true }, h("section", {}, "Keine Zeitprogramme gefunden."));
    const tools = h("div", { class: "bar" });
    const readout = h("p", { class: "muted", role: "status", style: "min-height: 1.4em" });
    const level = h("select", { "aria-label": "Niveau" });

    const choose = (name) => {
      this._program = name;
      this._week = null;
      const [, levels] = PROGRAMS[name];
      this._level = levels.at(-1);
      level.replaceChildren(...levels.map((item) => h("option", { value: item }, item)));
      tools.replaceChildren(...levels.map((item) => h("button", {
        "aria-pressed": String(item === this._level),
        onclick: (event) => {
          this._level = item;
          for (const tool of tools.children) tool.setAttribute("aria-pressed", String(tool === event.currentTarget));
        },
      }, h("span", { class: "key", style: `background: ${LEVEL_COLOR[item]}` }), `${item} ✎`)));
      readout.textContent = "";
      this._update();
    };

    const names = Object.keys(PROGRAMS).filter((name) => this._ids[`${name}_0`]);
    const programs = names.map((name) => h("button", {
      onclick: () => {
        if (this._changedDays().length && !confirm("Die Änderungen sind nicht gespeichert. Verwerfen?")) return;
        choose(name);
      },
    }));
    this._updaters.push(() => programs.forEach((button, i) => {
      const [title] = PROGRAMS[names[i]];
      const active = this._state(MODE)?.state === title.replace("Heizung", "Zeitprogramm");
      button.textContent = active ? `${title} (aktiv)` : title;
      button.setAttribute("aria-pressed", String(names[i] === this._program));
      button.disabled = !!this._saving;
    }));

    // Malen: Rechteck aus Tagen und Viertelstunden zwischen Start und Zeiger
    const bars = DAYS.map((day) => h("div", { class: "day", role: "img" }));
    let stroke = null;
    const locate = (event) => {
      const box = bars[0].getBoundingClientRect();
      const quarter = Math.floor(((event.clientX - box.left) / box.width) * QUARTERS);
      const day = bars.findIndex((bar) => event.clientY <= bar.getBoundingClientRect().bottom);
      return { quarter: Math.min(QUARTERS - 1, Math.max(0, quarter)), day: day < 0 ? 6 : day };
    };
    const paint = (event) => {
      const { quarter, day } = locate(event);
      const [from, to] = [Math.min(quarter, stroke.quarter), Math.max(quarter, stroke.quarter) + 1];
      const [first, last] = [Math.min(day, stroke.day), Math.max(day, stroke.day)];
      this._week = stroke.week.map((levels, i) =>
        i >= first && i <= last ? levels.with(from, this._level).fill(this._level, from, to) : levels);
      readout.textContent = `${DAYS[first]}${last > first ? ` bis ${DAYS[last]}` : ""}, `
        + `${clock(from)} bis ${clock(to)}: ${this._level}`;
      this._update();
    };
    const grid = h("div", { class: "week",
      onpointerdown: (event) => {
        const week = this._week ?? this._storedWeek();
        if (!event.target.closest(".day") || event.button || this._saving || !week) return;
        stroke = { ...locate(event), week };
        grid.setPointerCapture(event.pointerId);
        paint(event);
      },
      onpointermove: (event) => stroke && paint(event),
      onpointerup: () => { stroke = null; },
      // Auf dem Handy wurde daraus ein Scrollen.
      onpointercancel: () => {
        if (!stroke) return;
        this._week = stroke.week;
        stroke = null;
        readout.textContent = "";
        this._update();
      },
    },
    h("span"), this._hours(), DAYS.flatMap((day, i) => [h("b", {}, day.slice(0, 2)), bars[i]]),
    h("span"), this._hours());

    this._updaters.push(() => {
      const week = this._week ?? this._storedWeek();
      const changed = this._changedDays();
      bars.forEach((bar, i) => {
        const points = week ? switchPoints(week[i]) : [];
        bar.replaceChildren(...points.map(([start, name], n) => h("i", {
          style: `left: ${(start / QUARTERS) * 100}%; right: ${100 - ((points[n + 1]?.[0] ?? QUARTERS) / QUARTERS) * 100}%;`
            + `background: ${LEVEL_COLOR[name] ?? "gray"}`,
        })));
        bar.setAttribute("aria-label", `${DAYS[i]}: ${week ? formatDay(week[i]) : "wird gelesen"}`);
        bar.title = week ? formatDay(week[i]) : "";
        bar.classList.toggle("changed", changed.includes(i));
      });
      if (!week) readout.textContent = "Das Zeitprogramm wird noch von der Heizung gelesen.";
      else if (readout.textContent.startsWith("Das Zeitprogramm")) readout.textContent = "";
    });

    // Zeitraum eintragen, auch ohne Maus bedienbar
    const boxes = DAYS.map((day) => h("input", { type: "checkbox", "aria-label": day }));
    const times = (from) => Array.from({ length: QUARTERS }, (_, i) => clock(i + from))
      .map((time) => h("option", { value: time }, time));
    const start = h("select", { "aria-label": "von" }, times(0));
    const end = h("select", { "aria-label": "bis" }, times(1));
    const form = h("fieldset", { hidden: true },
      DAYS.map((day, i) => h("label", {}, boxes[i], day.slice(0, 2))),
      h("label", {}, "von ", start), h("label", {}, "bis ", end), level,
      h("button", {
        onclick: () => {
          const week = this._week ?? this._storedWeek();
          const [from, to] = [start.selectedIndex, end.selectedIndex + 1];
          if (!week || this._saving) return;
          if (to <= from || !boxes.some((box) => box.checked)) {
            readout.textContent = "Bitte mindestens einen Tag wählen, und „bis“ muss nach „von“ liegen.";
            return;
          }
          this._week = week.map((levels, i) =>
            boxes[i].checked ? levels.slice().fill(level.value, from, to) : levels);
          readout.textContent = `Eingetragen: ${clock(from)} bis ${clock(to)} ${level.value}`;
          this._update();
        },
      }, "Eintragen"));

    const save = async () => {
      const days = this._changedDays();
      const full = days.find((i) => switchPoints(this._week[i]).length > MAX_POINTS);
      if (full !== undefined) {
        throw new Error(`${DAYS[full]}: höchstens ${MAX_POINTS} Schaltpunkte je Tag möglich.`);
      }
      await this._hass.callService("weishaupt_wtc", "set_time_program", {
        entity_id: this._ids[`${this._program}_0`],
        days: Object.fromEntries(days.map((i) => [DAYS[i], formatDay(this._week[i])])),
      }, undefined, false);
      this._week = null;
      readout.textContent = "";
    };
    const page = h("main", { hidden: true }, h("section", { class: "wide" },
      h("h2", {}, "Zeitprogramme"),
      h("div", { class: "bar" }, programs),
      h("p", { class: "muted" }, "Niveau wählen und den Zeitraum mit Maus oder Finger in den Zeitplan ziehen, "
        + "auch über mehrere Tage."),
      tools, grid, readout,
      h("button", { onclick: () => { form.hidden = !form.hidden; } }, "⌨ Zeitraum eintragen"), form,
      this._saveBar(() => this._changedDays().length > 0, save, () => {
        this._week = null;
        readout.textContent = "";
      })));
    choose(this._program);
    return page;
  }

  _hours() {
    return h("div", { class: "hours", "aria-hidden": "true" }, Array.from({ length: 13 }, (_, i) =>
      h("span", { style: `left: ${(i / 12) * 100}%` }, String(i * 2))));
  }

  // --- Statistik -----------------------------------------------------------

  _statisticPage() {
    const date = (time, options) => new Date(`${time}T00:00`).toLocaleDateString("de-DE", options);
    return h("main", { hidden: true },
      h("section", { class: "wide" }, h("h2", {}, "Erzeugte Wärme"),
        h("p", { class: "muted" }, "Wärme, die der Kessel abgegeben hat, in kWh. "
          + "Das ist nicht der Gasverbrauch."),
        this._legend(HEAT.map(([, label, color]) => [label, color]))),
      this._heatCard("Tage", "tage",
        (time) => `${Number(time.slice(8))}.`,
        (time) => date(time, { weekday: "long", day: "numeric", month: "long" })),
      this._heatCard("Monate", "monate",
        (time) => date(`${time}-01`, { month: "short" }),
        (time) => date(`${time}-01`, { month: "long", year: "numeric" })),
      this._heatCard("Jahre", "jahre", (time) => time, (time) => time),
      h("section", {}, h("h2", {}, "Brenner und Wartung"),
        this._row("eea_n_burner_on_00", "Brennerstarts"),
        this._row("eea_h_burner_on_00", "Betriebsstunden"),
        this._row("service_interval_00", "Wartungsintervall"),
        this._row("service_interval_timer_00", "Zeit bis zur nächsten Wartung")));
  }

  /** Gestapelte Säulen und Tabelle. short beschriftet die Achse, long die Tabelle. */
  _heatCard(title, kind, short, long) {
    const svg = h("svg", { role: "img", "aria-label": `Erzeugte Wärme, ${title}` });
    const readout = h("p", { class: "muted", style: "min-height: 1.4em; margin: 4px 0 0" });
    const table = h("table");
    const kwh = (value) => value.toLocaleString("de-DE", { maximumFractionDigits: 0 });
    const total = (values) => HEAT.reduce((sum, [use]) => sum + (values[use] ?? 0), 0);
    let drawn;
    this._updaters.push(() => {
      const data = this._state("waermestatistik")?.attributes[kind];
      const width = svg.parentElement.clientWidth;
      // Sonst verschwände der abgelesene Wert bei jeder neuen Messung.
      if (data && drawn?.data === data && drawn.width === width) return;
      drawn = { data, width };
      const rows = Object.entries(data ?? {}).sort();
      if (!rows.length) {
        readout.textContent = "Wird noch von der Heizung gelesen.";
        return;
      }
      // Der letzte Monat und das letzte Jahr laufen noch.
      const name = ([time], index) =>
        long(time) + (kind !== "tage" && index === rows.length - 1 ? " bis gestern" : "");
      const ticks = niceTicks(Math.max(...rows.map(([, values]) => total(values))));
      const { x, y } = this._axes(svg, 220, [0, rows.length], [0, ticks.at(-1)],
        rows.map(([time], index) => [index + 0.5, short(time)]), ticks);
      const size = Math.min(48, (x(1) - x(0)) * 0.7);
      rows.forEach(([, values], index) => {
        let sum = 0;
        for (const [use, , color] of HEAT) {
          const top = y(sum + (values[use] ?? 0));
          const height = y(sum) - top - (sum ? 2 : 0); // kleine Lücke zwischen den Teilen
          sum += values[use] ?? 0;
          if (height > 0) svg.append(h("rect", { x: x(index + 0.5) - size / 2, y: top, width: size, height, fill: color }));
        }
        const show = () => {
          readout.textContent = `${name(rows[index], index)}: ${kwh(sum)} kWh (${HEAT.map(([use, label]) =>
            `${label} ${kwh(values[use] ?? 0)}`).join(", ")})`;
        };
        svg.append(h("rect", {
          x: x(index), y: 0, width: x(1) - x(0), height: 220, fill: "transparent",
          onpointerenter: show, onpointerdown: show,
        }));
        if (index === rows.length - 1) show();
      });
      table.replaceChildren(
        h("thead", {}, h("tr", {}, h("th", { class: "text" }, "Zeitraum"),
          HEAT.map(([, label]) => h("th", {}, label)), h("th", {}, "Gesamt"))),
        h("tbody", {}, rows.map((row, index) => h("tr", {}, h("td", { class: "text" }, name(row, index)),
          HEAT.map(([use]) => h("td", {}, row[1][use] == null ? "–" : kwh(row[1][use]))),
          h("td", {}, kwh(total(row[1]))))).reverse()));
    });
    return h("section", {}, h("h2", {}, title), h("div", {}, svg), readout,
      h("details", {}, h("summary", {}, "Tabelle"), h("div", { class: "scroll" }, table)));
  }

  // --- Fehler --------------------------------------------------------------

  _errorPage() {
    return h("main", { hidden: true },
      this._errorTable("elster_history_1a_03", "Fehlerliste Feuerungsautomat"),
      this._errorTable("mod_sm_elster_history_1a_03", "Fehlerliste Systemgerät"),
      this._statisticCard());
  }

  _errorTable(name, title) {
    if (!this._ids[name]) return null;
    const table = h("table", { class: "errors" });
    let shown;
    this._updaters.push(() => {
      const errors = this._state(name)?.attributes.fehler;
      if (errors === shown && shown) return;
      shown = errors;
      if (!errors?.length) {
        table.replaceChildren(h("caption", {}, errors ? "Keine Einträge" : "Wird noch von der Heizung gelesen."));
        return;
      }
      const columns = Object.keys(errors[0].umgebung ?? {});
      const format = (value) => (typeof value === "number" ? number(value) : value ?? "–");
      table.replaceChildren(
        h("thead", {}, h("tr", {},
          ["Zeit", "Art", "Meldung", "Modul"].map((label) => h("th", { class: "text" }, label)),
          columns.map((label) => h("th", {}, label)))),
        h("tbody", {}, errors.map((error) => h("tr", {},
          h("td", { class: "text" }, error.zeit
            ? error.zeit.replace(/(\d+)-(\d+)-(\d+)/, "$3.$2.$1") : "Uhr nicht gestellt"),
          h("td", { class: "text" }, `${error.art === "Fehler" ? "⛔" : "⚠"} ${error.art}`),
          h("td", { class: "text" }, error.fehler),
          h("td", { class: "text" }, error.modul),
          columns.map((label) => h("td", {}, format(error.umgebung[label])))))));
    });
    return h("section", { class: "wide" }, h("h2", {}, title), h("div", { class: "scroll", tabindex: 0 }, table));
  }

  _statisticCard() {
    const name = Object.keys(this._ids).find((key) => key.startsWith("statistic_error_"));
    if (!name) return null;
    const body = h("div");
    this._updaters.push(() => {
      const counts = Object.entries(this._state(name)?.attributes ?? {})
        .filter(([key]) => /^[WF]\d/.test(key)).sort((a, b) => b[1] - a[1]);
      body.replaceChildren(...(counts.length ? counts.map(([label, count]) => h("div", { class: "count" },
        h("span", {}, label), h("i", { style: `width: ${(count / counts[0][1]) * 100}%` }),
        h("span", {}, count.toLocaleString("de-DE")))) : [h("p", { class: "muted" }, "Keine Daten.")]));
    });
    return h("section", { class: "wide" }, h("h2", {}, "Fehlerstatistik: Anzahl seit Inbetriebnahme"),
      h("p", { class: "muted" }, "W = Warnung, F = Fehler"), body);
  }
}

customElements.define("weishaupt-panel", WeishauptPanel);
