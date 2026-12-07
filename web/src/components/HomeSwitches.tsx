import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ApiError, api, type HomeSwitch, type Machine } from "../api";
import { useToast } from "./ui";

type Connection = { mode: "addon" | "manual"; url: string; has_token: boolean; configured: boolean };
type Entity = { entity_id: string; name: string; state: string };

const ROLES: { value: HomeSwitch["role"]; label: string }[] = [
  { value: "power", label: "Power" },
  { value: "light", label: "Light" },
  { value: "fan", label: "Fan" },
  { value: "other", label: "Other" },
];

const minutesUntil = (iso: string) => Math.max(0, Math.ceil((new Date(iso).getTime() - Date.now()) / 60000));

/** On/off buttons for the Home Assistant switches attached to a printer, on its card. */
export function SwitchToggles({ m }: { m: Machine }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [busy, setBusy] = useState<number | null>(null);
  if (!m.switches?.length) return null;
  const flip = async (w: HomeSwitch) => {
    const on = !w.on;
    // Ask before cutting a printer's power, so it isn't switched off by accident.
    let force = false;
    if (!on && w.role === "power") {
      const printing = ["preparing", "printing", "paused"].includes(m.status.state);
      if (!window.confirm(printing ? `${m.name} is printing. Turn ${w.name} off anyway? The print will be ruined.` : `Turn ${w.name} off?`)) return;
      force = true;
    }
    setBusy(w.id);
    try {
      await api(`/switches/${w.id}/state`, { method: "PUT", json: { on, force } });
    } catch (e) {
      if (e instanceof ApiError && e.status === 409 && window.confirm(`${e.message}\n\nTurn ${w.name} off anyway?`)) {
        try {
          await api(`/switches/${w.id}/state`, { method: "PUT", json: { on, force: true } });
        } catch (e2) {
          toast((e2 as Error).message, true);
        }
      } else if (!(e instanceof ApiError && e.status === 409)) {
        toast((e as Error).message, true);
      }
    }
    setBusy(null);
    qc.invalidateQueries({ queryKey: ["machines"] });
  };
  const pending = m.switches.filter((w) => w.off_at);
  return (
    <div className="col" style={{ gap: 4 }}>
      <div className="row wrap" style={{ gap: 6 }}>
        {m.switches.map((w) => (
          <button
            key={w.id}
            className={`small ${w.on ? "primary" : ""}`}
            disabled={busy === w.id || (w.on == null && !!w.error)}
            title={w.error || `${w.name} is ${w.on ? "on" : w.on === false ? "off" : "unknown"}. Click to turn it ${w.on ? "off" : "on"}.`}
            onClick={() => flip(w)}
          >
            {w.name}: {w.on == null ? "?" : w.on ? "On" : "Off"}
          </button>
        ))}
      </div>
      {pending.map((w) => (
        <span key={w.id} className="dim" style={{ fontSize: 12 }}>
          {w.name} turns off {minutesUntil(w.off_at!) ? `in ${minutesUntil(w.off_at!)} min` : "once the nozzle has cooled"}.
        </span>
      ))}
    </div>
  );
}

/** Settings > Printers: how 3DVault reaches Home Assistant. */
export function HomeAssistantSettings() {
  const qc = useQueryClient();
  const toast = useToast();
  const conn = useQuery({ queryKey: ["home-assistant"], queryFn: () => api<Connection>("/home-assistant") });
  const [url, setUrl] = useState<string | null>(null);
  const [token, setToken] = useState("");
  const [testing, setTesting] = useState<{ ok: boolean; text: string } | null>(null);
  const c = conn.data;
  // Check the connection whenever settings load or change, so it's clear whether it works.
  useEffect(() => {
    if (c?.configured) test();
    else setTesting(null);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [c?.configured, c?.url]);
  if (!c) return null;
  const save = async () => {
    try {
      await api("/home-assistant", { method: "PUT", json: { url: url ?? c.url, token: token || null } });
      setToken("");
      setUrl(null);
      qc.invalidateQueries({ queryKey: ["home-assistant"] });
      toast("Home Assistant saved");
    } catch (e) {
      toast((e as Error).message, true);
    }
  };
  async function test() {
    setTesting({ ok: true, text: "Checking…" });
    try {
      const found = await api<Entity[]>("/home-assistant/entities");
      setTesting({ ok: true, text: `Connected. ${found.length} switches, lights and fans found. Attach them to a printer with Edit in Connected printers above.` });
    } catch (e) {
      setTesting({ ok: false, text: (e as Error).message });
    }
  }
  return (
    <section className="panel col" style={{ marginBottom: 16 }}>
      <h2>Home Assistant</h2>
      <p className="dim" style={{ margin: 0 }}>
        Switch printer power, lights and fans from the printer cards, and turn them off after a print. Attach switches to a printer when you edit it above.
      </p>
      {c.mode === "addon" ? (
        <p style={{ margin: 0 }}>Connected through the Home Assistant add-on. Nothing to set up.</p>
      ) : (
        <div className="col" style={{ gap: 8, maxWidth: 460 }}>
          <label>
            Address
            <input placeholder="For example http://192.168.1.20:8123" value={url ?? c.url} onChange={(e) => setUrl(e.target.value)} />
          </label>
          <label>
            Long-lived access token
            <input
              type="password"
              autoComplete="off"
              value={token}
              placeholder={c.has_token ? "Unchanged" : ""}
              onChange={(e) => setToken(e.target.value)}
            />
            <span className="faint" style={{ fontSize: 12 }}>
              In Home Assistant, open your profile, then Security, and create a long-lived access token.
            </span>
          </label>
          <div className="row" style={{ gap: 8 }}>
            <button className="primary" onClick={save}>
              Save
            </button>
          </div>
        </div>
      )}
      {c.configured ? (
        <div className="row" style={{ gap: 8 }}>
          <button className="small" onClick={test}>
            Test connection
          </button>
          {testing && <span style={{ color: testing.ok ? undefined : "var(--danger)" }} className={testing.ok ? "dim" : ""}>{testing.text}</span>}
        </div>
      ) : (
        c.mode === "manual" && (
          <p style={{ margin: 0, color: "#d9822b" }}>
            Not connected yet: {c.url ? "enter an access token" : c.has_token ? "enter Home Assistant's address" : "enter the address and an access token"}, then Save.
          </p>
        )
      )}
    </section>
  );
}

type SwitchForm = { id?: number; entity_id: string; name: string; role: HomeSwitch["role"]; auto_off: boolean; auto_off_minutes: number };

/** In a printer's settings: the Home Assistant switches attached to it. */
export function MachineSwitches({ machineId }: { machineId: number }) {
  const qc = useQueryClient();
  const toast = useToast();
  const key = ["machine-switches", machineId];
  const conn = useQuery({ queryKey: ["home-assistant"], queryFn: () => api<Connection>("/home-assistant") });
  const switches = useQuery({ queryKey: key, queryFn: () => api<HomeSwitch[]>(`/machines/${machineId}/switches`) });
  const [form, setForm] = useState<SwitchForm | null>(null);
  const entities = useQuery({
    queryKey: ["home-assistant-entities"],
    queryFn: () => api<Entity[]>("/home-assistant/entities"),
    enabled: !!form,
    retry: false,
  });
  if (!conn.data?.configured) {
    return (
      <p className="faint" style={{ margin: 0, fontSize: 12 }}>
        Connect Home Assistant below to attach power, light and fan switches to this printer.
      </p>
    );
  }
  const changed = () => {
    qc.invalidateQueries({ queryKey: key });
    qc.invalidateQueries({ queryKey: ["machines"] });
  };
  const save = async () => {
    if (!form) return;
    try {
      await api(form.id ? `/switches/${form.id}` : `/machines/${machineId}/switches`, { method: form.id ? "PATCH" : "POST", json: form });
      setForm(null);
      changed();
      toast(form.id ? "Switch saved" : "Switch added. It shows on the printer's card on the Printers page.");
    } catch (e) {
      toast((e as Error).message, true);
    }
  };
  const remove = async (w: HomeSwitch) => {
    if (!window.confirm(`Remove ${w.name} from this printer? It stays in Home Assistant.`)) return;
    try {
      await api(`/switches/${w.id}`, { method: "DELETE" });
      changed();
    } catch (e) {
      toast((e as Error).message, true);
    }
  };
  return (
    <div className="col" style={{ gap: 8 }}>
      <div className="row">
        <strong>Home Assistant switches</strong>
        <span className="spacer" />
        {!form && (
          <button className="small" onClick={() => setForm({ entity_id: "", name: "", role: "power", auto_off: false, auto_off_minutes: 10 })}>
            Add switch
          </button>
        )}
      </div>
      {switches.data?.map((w) => (
        <div key={w.id} className="row" style={{ gap: 8 }}>
          <span className="grow ellipsis">
            {w.name} <span className="dim">{[ROLES.find((r) => r.value === w.role)?.label, w.entity_id, w.auto_off ? `off ${w.auto_off_minutes} min after a print` : ""].filter(Boolean).join(" · ")}</span>
          </span>
          <button className="small" onClick={() => setForm({ ...w })}>
            Edit
          </button>
          <button className="small danger" onClick={() => remove(w)}>
            Remove
          </button>
        </div>
      ))}
      {form && (
        <div className="col" style={{ gap: 8 }}>
          <label>
            Entity
            {entities.isError ? (
              <span style={{ color: "var(--danger)" }}>{(entities.error as Error).message}</span>
            ) : (
              <select value={form.entity_id} onChange={(e) => setForm({ ...form, entity_id: e.target.value })}>
                <option value="">{entities.isLoading ? "Loading…" : "Choose…"}</option>
                {entities.data?.map((e) => (
                  <option key={e.entity_id} value={e.entity_id}>
                    {e.name} ({e.entity_id})
                  </option>
                ))}
              </select>
            )}
          </label>
          <label>
            Name
            <input placeholder="Shown on the printer card; Home Assistant's name if empty" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
          </label>
          <label>
            Kind
            <select value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value as HomeSwitch["role"] })}>
              {ROLES.map((r) => (
                <option key={r.value} value={r.value}>
                  {r.label}
                </option>
              ))}
            </select>
            {form.role === "power" && (
              <span className="faint" style={{ fontSize: 12 }}>A power switch asks before turning off while the printer is printing.</span>
            )}
          </label>
          <label className="row" style={{ gap: 6 }}>
            <input type="checkbox" checked={form.auto_off} onChange={(e) => setForm({ ...form, auto_off: e.target.checked })} /> Turn off after a print ends
          </label>
          {form.auto_off && (
            <label>
              Minutes to wait
              <input
                type="number"
                min={0}
                max={1440}
                value={form.auto_off_minutes}
                onChange={(e) => setForm({ ...form, auto_off_minutes: Number(e.target.value) || 0 })}
                style={{ maxWidth: 120 }}
              />
              <span className="faint" style={{ fontSize: 12 }}>
                It also waits for the nozzle to cool below 60 °C, and stays on while prints are waiting in the queue or a new print starts.
              </span>
            </label>
          )}
          <div className="row" style={{ gap: 8 }}>
            <button className="primary" disabled={!form.entity_id} onClick={save}>
              Save switch
            </button>
            <button onClick={() => setForm(null)}>Cancel</button>
            {!form.entity_id && <span className="dim">Choose an entity first</span>}
          </div>
        </div>
      )}
    </div>
  );
}
