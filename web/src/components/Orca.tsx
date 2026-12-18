import { useEffect, useState, useSyncExternalStore } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { api, orcaBridge } from "../api";
import { SharedPresets } from "../pages/Settings";
import { Icon, useToast } from "./ui";

/**
 * The web app inside the OrcaSlicer plugin's 3DVault tab. The plugin's Python side answers
 * messages over OrcaSlicer's window.orca bridge with the last slice's filament use against the
 * loaded spools, the 3DVault printers it sees and how preset sharing went. This keeps that in
 * one place for the OrcaSlicer page and the nav badge.
 */

type Spool = { title: string; printer: string; where: string; left_g: number; enough: boolean };
export type SliceRow = { number: number; type: string; grams: number; colour?: string; preset?: string; state: string; spools?: Spool[] };
type PluginPrinter = {
  name: string;
  state?: string;
  progress?: number | null;
  spools: { title: string; material: string; where: string; left_g: number; colour?: string }[];
};
type Sync = { text?: string; error?: string; restart?: boolean };
type State = {
  rows?: SliceRow[];
  when?: string;
  printer?: string;
  problem?: string;
  error?: string;
  printers?: PluginPrinter[];
  sync?: Sync;
  sharing: boolean;
  plate?: { text?: string; error?: string };
  placing: boolean;
  /** The plugin's own version; plugins before 1.6 don't say, so `aboutMissing` turns true. */
  pluginVersion?: string;
  aboutMissing?: boolean;
  pluginUpdate?: { text?: string; error?: string; done?: boolean };
  updating: boolean;
};
type Msg = Partial<State> & {
  only_sync?: boolean;
  opened?: boolean;
  open_error?: string;
  about?: { version?: string };
  plugin_update?: { text?: string; error?: string; done?: boolean };
};

/** Numeric parts, and a release is newer than its own beta. */
export function newerVersion(a: string, b: string): boolean {
  const key = (v: string) => {
    const [main, pre] = v.replace(/^v/, "").split("-", 2);
    const nums = main.split(".").map((x) => parseInt(x, 10) || 0);
    while (nums.length < 4) nums.push(0);
    return { nums, pre: pre ?? null };
  };
  const x = key(a);
  const y = key(b);
  for (let i = 0; i < 4; i++) if (x.nums[i] !== y.nums[i]) return x.nums[i] > y.nums[i];
  if (x.pre === y.pre) return false;
  if (x.pre === null) return true;
  if (y.pre === null) return false;
  return x.pre > y.pre;
}

let state: State = { sharing: false, placing: false, updating: false };
const subs = new Set<() => void>();
function set(patch: Partial<State>) {
  state = { ...state, ...patch };
  subs.forEach((f) => f());
}
const toasts = new Set<(text: string, error?: boolean) => void>();
let started = false;

function start() {
  const bridge = orcaBridge();
  if (!bridge || started) return;
  started = true;
  bridge.onMessage((raw) => {
    let d = raw as Msg | string;
    if (typeof d === "string") {
      try {
        d = JSON.parse(d) as Msg;
      } catch {
        return;
      }
    }
    if (!d || typeof d !== "object") return;
    const say = (text: string, error = false) => toasts.forEach((t) => t(text, error));
    if (d.opened === true) say("Sent to OrcaSlicer");
    if (d.open_error) say(d.open_error, true);
    if (d.sync) set({ sync: d.sync, sharing: false });
    if (d.plate) {
      set({ plate: d.plate, placing: false });
      return;
    }
    if (d.about) {
      set({ pluginVersion: d.about.version || "", aboutMissing: false });
      return;
    }
    if (d.plugin_update) {
      set({ pluginUpdate: d.plugin_update, updating: false });
      return;
    }
    if (d.opened !== undefined || d.only_sync) return;
    const fresh = !!d.when && d.when !== state.when;
    set({ rows: d.rows, when: d.when, printer: d.printer, problem: d.problem, error: d.error, printers: d.printers ?? state.printers });
    if (fresh && d.rows?.some((r) => r.state === "short")) say("Not enough filament loaded for the last slice. See the OrcaSlicer page.", true);
  });
  bridge.postMessage({ type: "about" });
  window.setTimeout(() => {
    if (state.pluginVersion === undefined) set({ aboutMissing: true });
  }, 4000);
  bridge.postMessage({ type: "refresh" });
  // Polling also lets the plugin share presets every few minutes.
  window.setInterval(() => bridge.postMessage({ type: "poll" }), 5000);
}

/** True inside the plugin's tab. OrcaSlicer may add its bridge after the page has started. */
export function useInOrca(): boolean {
  const [ok, setOk] = useState(() => !!orcaBridge());
  useEffect(() => {
    if (ok) return;
    let tries = 0;
    const t = window.setInterval(() => {
      tries += 1;
      if (orcaBridge()) setOk(true);
      if (orcaBridge() || tries > 20) window.clearInterval(t);
    }, 250);
    return () => window.clearInterval(t);
  }, [ok]);
  return ok;
}

/** The plugin's latest answers; starts listening the first time it's used inside OrcaSlicer. */
export function useOrca(): State {
  const inOrca = useInOrca();
  const toast = useToast();
  useEffect(() => {
    if (!inOrca) return;
    start();
    toasts.add(toast);
    return () => {
      toasts.delete(toast);
    };
  }, [inOrca, toast]);
  return useSyncExternalStore(
    (f) => {
      subs.add(f);
      return () => subs.delete(f);
    },
    () => state,
  );
}

/** The newer plugin this server carries, if the one running in OrcaSlicer is older. */
export function usePluginUpdate(s: State): string | null {
  const info = useQuery({
    queryKey: ["orca-plugin-info"],
    queryFn: () => api<{ version: string }>("/orca-plugin/info"),
    enabled: !!orcaBridge(),
    staleTime: 3600 * 1000,
    retry: false,
  });
  const server = info.data?.version;
  if (!server) return null;
  if (s.aboutMissing) return server;
  if (s.pluginVersion && newerVersion(server, s.pluginVersion)) return server;
  return null;
}

function PluginVersion({ s }: { s: State }) {
  const update = usePluginUpdate(s);
  const post = (d: unknown) => orcaBridge()?.postMessage(d);
  if (s.pluginUpdate?.done)
    return (
      <section className="panel" style={{ marginBottom: 16 }}>
        <div className="warn-text">{s.pluginUpdate.text}</div>
      </section>
    );
  if (!update) return null;
  return (
    <section className="panel" style={{ marginBottom: 16 }}>
      <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
        <span>
          <b>Plugin {update} is available</b>
          <span className="faint"> · this OrcaSlicer has {s.pluginVersion || "an older one"}</span>
        </span>
        <span className="spacer" />
        {s.aboutMissing ? (
          <Link to="/settings" className="btn small primary">
            Get it in Settings
          </Link>
        ) : (
          <button
            className="small primary"
            disabled={s.updating}
            onClick={() => {
              set({ updating: true, pluginUpdate: { text: "Installing…" } });
              post({ type: "update_plugin" });
            }}
          >
            Update plugin
          </button>
        )}
      </div>
      {s.aboutMissing && (
        <div className="faint" style={{ fontSize: 13 }}>
          This plugin can't update itself yet. Download it from Settings &gt; Get the apps and install it over this one; later versions update from here.
        </div>
      )}
      {s.pluginUpdate && !s.pluginUpdate.done && (
        <div className={s.pluginUpdate.error ? "danger-text" : "faint"} style={{ fontSize: 13 }}>
          {s.pluginUpdate.error || s.pluginUpdate.text}
        </div>
      )}
    </section>
  );
}

const STATE: Record<string, [string, string]> = {
  ok: ["Enough loaded", "ok"],
  short: ["Not enough left", "warn"],
  none: ["No matching spool loaded", ""],
};

export function OrcaPage() {
  const inOrca = useInOrca();
  const s = useOrca();
  if (!inOrca) {
    return (
      <div className="page narrow">
        <h1>OrcaSlicer</h1>
        <p className="dim">
          This page is for the 3DVault tab in OrcaSlicer, which the 3DVault plugin for OrcaSlicer adds. Get the plugin from the 3DVault release on
          GitHub (3dvault.py). In a browser, each model file's <b>Orca</b> button still opens it in OrcaSlicer.
        </p>
      </div>
    );
  }
  const post = (d: unknown) => orcaBridge()?.postMessage(d);
  return (
    <div className="page narrow orca-page">
      <h1 style={{ marginBottom: 16 }}>OrcaSlicer</h1>
      <PluginVersion s={s} />

      <section className="panel">
        <div className="row" style={{ marginBottom: 4 }}>
          <h2 style={{ margin: 0 }}>Filament for the last slice</h2>
          <span className="spacer" />
          <button className="small" onClick={() => post({ type: "refresh" })}>
            <Icon name="refresh" size={13} /> Refresh
          </button>
        </div>
        {s.when && (
          <div className="faint" style={{ fontSize: 13 }}>
            Sliced at {s.when}
            {s.printer ? ` for ${s.printer}` : ""}
          </div>
        )}
        {s.problem && <div className="danger-text">{s.problem}</div>}
        {!s.rows && !s.problem && <div className="faint">Slice a plate to see the filament it needs next to the spools loaded in your printers.</div>}
        {s.rows && s.rows.length === 0 && <div className="faint">No filament use found in the last slice.</div>}
        {s.rows?.map((r) => (
          <div key={r.number} className="orca-row">
            <div>
              <span className="dot" style={{ background: r.colour || "#888" }} /> <b>Filament {r.number}</b> · {r.type} · <b>{Math.round(r.grams)} g</b>{" "}
              {STATE[r.state] && <span className={`chip ${STATE[r.state][1]}`}>{STATE[r.state][0]}</span>}
            </div>
            {r.preset && <div className="faint" style={{ fontSize: 12 }}>{r.preset}</div>}
            {r.spools?.map((sp, i) => (
              <div key={i} className={sp.enough ? "" : "warn-text"} style={{ fontSize: 13 }}>
                {sp.title} — {sp.printer}, {sp.where}: {sp.left_g} g left
              </div>
            ))}
          </div>
        ))}
      </section>

      <section className="panel" style={{ marginTop: 16 }}>
        <div className="row" style={{ marginBottom: 4 }}>
          <h2 style={{ margin: 0 }}>Sharing presets with other OrcaSlicers</h2>
          <span className="spacer" />
          <button
            className="small primary"
            disabled={s.sharing}
            onClick={() => {
              set({ sharing: true, sync: { text: "Sharing…" } });
              post({ type: "sync" });
            }}
          >
            Share Now
          </button>
        </div>
        <div className={s.sync?.error ? "danger-text" : "faint"} style={{ fontSize: 13 }}>
          {s.sync?.error ||
            s.sync?.text ||
            "This OrcaSlicer's printer, process and filament presets are shared through 3DVault every few minutes while this tab is open. Choose which under Plugins > 3DVault > Config."}
        </div>
        {s.sync?.restart && <div className="warn-text" style={{ fontSize: 13 }}>Restart OrcaSlicer to see the presets brought in.</div>}
        <div style={{ marginTop: 12 }}>
          <SharedPresets />
        </div>
      </section>

      <section className="panel" style={{ marginTop: 16 }}>
        <div className="row" style={{ marginBottom: 4 }}>
          <h2 style={{ margin: 0 }}>Loaded spools</h2>
          <span className="spacer" />
          <Link to="/printers" className="btn small">
            <Icon name="printer" size={13} /> Printers
          </Link>
        </div>
        <div className="row" style={{ gap: 8, margin: "4px 0 2px", flexWrap: "wrap" }}>
          <button
            className="small primary"
            disabled={s.placing}
            onClick={() => {
              set({ placing: true, plate: { text: "Setting the plate's filaments…" } });
              post({ type: "load_spools" });
            }}
            title="Set the plate's filaments to the spools loaded in the printer your printer preset sends to"
          >
            Use loaded spools on the plate
          </button>
          <span className={s.plate?.error ? "danger-text" : "faint"} style={{ fontSize: 13 }}>
            {s.plate?.error ||
              s.plate?.text ||
              "Sets the plate's filaments to the 3DVault presets of the spools in the printer your printer preset sends to: AMS slot 1 becomes filament 1, and so on."}
          </span>
        </div>
        {s.error && <div className="danger-text">{s.error}</div>}
        {s.printers?.length === 0 && <div className="faint">No printers in 3DVault yet.</div>}
        {s.printers?.map((p) => (
          <div key={p.name} className="orca-row">
            <div>
              <b>{p.name}</b>{" "}
              {p.state && (
                <span className="faint">
                  {p.state}
                  {p.state === "printing" && p.progress != null ? ` ${Math.round(p.progress)}%` : ""}
                </span>
              )}
            </div>
            {p.spools.length === 0 && <div className="faint" style={{ fontSize: 13 }}>No spool loaded.</div>}
            {p.spools.map((sp, i) => (
              <div key={i} style={{ fontSize: 13 }}>
                <span className="dot" style={{ background: sp.colour || "#888" }} /> {sp.title} · {sp.material} · {sp.where} · {sp.left_g} g left
              </div>
            ))}
          </div>
        ))}
      </section>

      <p className="faint" style={{ fontSize: 13, marginTop: 16 }}>
        To put a model on the plate, open it in the Library and press <b>Orca</b> beside the file.
      </p>
    </div>
  );
}
