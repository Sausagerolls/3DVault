import { useEffect, useState } from "react";
import { orcaBridge } from "../api";
import { Icon, useToast } from "./ui";

/**
 * Inside the OrcaSlicer plugin's tab: the plugin's check of the last slice's filament against
 * the loaded spools, and its preset sharing, which the plugin's own page showed before the tab
 * showed 3DVault.
 */

type Spool = { title: string; printer: string; where: string; left_g: number; enough: boolean };
type Row = { number: number; type: string; grams: number; colour?: string; preset?: string; state: string; spools?: Spool[] };
type SliceData = { rows?: Row[]; when?: string; printer?: string; problem?: string; error?: string };
type Msg = SliceData & {
  sync?: { text?: string; error?: string; restart?: boolean };
  only_sync?: boolean;
  opened?: boolean;
  open_error?: string;
};

// The bridge can't remove a handler, so one handler passes every message on as an event.
let listening = false;
function listen() {
  const bridge = orcaBridge();
  if (!bridge || listening) return;
  listening = true;
  bridge.onMessage((d) => {
    let msg = d;
    if (typeof msg === "string") {
      try {
        msg = JSON.parse(msg);
      } catch {
        return;
      }
    }
    window.dispatchEvent(new CustomEvent("vault:orca", { detail: msg }));
  });
}

function useBridge(): boolean {
  const [ok, setOk] = useState(() => !!orcaBridge());
  useEffect(() => {
    if (ok) return;
    // OrcaSlicer may add its bridge after the page has started.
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

const STATE: Record<string, [string, string]> = {
  ok: ["Enough loaded", "var(--ok, #2e9e5b)"],
  short: ["Not enough left", "var(--warning, #d9822b)"],
  none: ["No matching spool loaded", "var(--text-faint, #999)"],
};

export function OrcaPanel() {
  const has = useBridge();
  const toast = useToast();
  const [open, setOpen] = useState(false);
  const [slice, setSlice] = useState<SliceData | null>(null);
  const [sync, setSync] = useState<Msg["sync"]>();

  useEffect(() => {
    if (!has) return;
    listen();
    const onMsg = (e: Event) => {
      const d = (e as CustomEvent<Msg>).detail;
      if (!d || typeof d !== "object") return;
      if (d.opened === true) toast("Sent to OrcaSlicer");
      if (d.open_error) toast(d.open_error, true);
      if (d.sync) setSync(d.sync);
      if (d.opened !== undefined || d.only_sync) return;
      setSlice(d);
    };
    window.addEventListener("vault:orca", onMsg);
    const bridge = orcaBridge()!;
    bridge.postMessage({ type: "refresh" });
    // Polling also lets the plugin share presets every few minutes.
    const t = window.setInterval(() => bridge.postMessage({ type: "poll" }), 5000);
    return () => {
      window.removeEventListener("vault:orca", onMsg);
      window.clearInterval(t);
    };
  }, [has, toast]);

  if (!has) return null;
  const rows = slice?.rows;
  const short = rows?.some((r) => r.state === "short");
  return (
    <>
      <button className="orca-fab" onClick={() => setOpen(!open)} title="Filament for the last slice">
        <Icon name={short ? "warning" : "cube"} size={14} /> Slice
      </button>
      {open && (
        <div className="orca-panel panel">
          <div className="row" style={{ marginBottom: 6 }}>
            <h2 style={{ margin: 0 }}>Filament for the last slice</h2>
            <span className="spacer" />
            <button className="small ghost" onClick={() => setOpen(false)} title="Close">
              <Icon name="close" size={13} />
            </button>
          </div>
          {slice?.when && (
            <div className="faint" style={{ fontSize: 12 }}>
              Sliced {slice.when}
              {slice.printer ? ` for ${slice.printer}` : ""}
            </div>
          )}
          {(slice?.problem || slice?.error) && <div className="danger-text">{slice.problem || slice.error}</div>}
          {!rows && <div className="faint">Slice a plate to see the filament it needs.</div>}
          {rows && rows.length === 0 && <div className="faint">No filament use found in the last slice.</div>}
          {rows?.map((r) => (
            <div key={r.number} className="orca-row">
              <div>
                <span className="dot" style={{ background: r.colour || "#888" }} /> <b>Filament {r.number}</b> · {r.type} · <b>{Math.round(r.grams)} g</b> ·{" "}
                <span style={{ color: STATE[r.state]?.[1] }}>{STATE[r.state]?.[0]}</span>
              </div>
              {r.preset && <div className="faint" style={{ fontSize: 12 }}>{r.preset}</div>}
              {r.spools?.map((s, i) => (
                <div key={i} style={{ fontSize: 12, color: s.enough ? undefined : STATE.short[1] }}>
                  {s.title} — {s.printer}, {s.where}: {s.left_g} g left
                </div>
              ))}
            </div>
          ))}
          <div className="row" style={{ marginTop: 14 }}>
            <h2 style={{ margin: 0 }}>Shared presets</h2>
            <span className="spacer" />
            <button
              className="small"
              onClick={() => {
                setSync({ text: "Sharing…" });
                orcaBridge()?.postMessage({ type: "sync" });
              }}
            >
              Share Now
            </button>
          </div>
          <div className={sync?.error ? "danger-text" : "faint"} style={{ fontSize: 12, marginTop: 4 }}>
            {sync?.error || sync?.text || "Your printer, process and filament presets, shared with other OrcaSlicers through 3DVault."}
          </div>
          {sync?.restart && <div style={{ fontSize: 12, color: STATE.short[1] }}>Restart OrcaSlicer to see the presets brought in.</div>}
        </div>
      )}
    </>
  );
}
