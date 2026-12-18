import { Fragment, useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useSearchParams } from "react-router-dom";
import { api, ApiError, BASE, directOrigin, formatBytes, type CameraConfig, type CameraDevice, type StorageDrive, type StorageStatus, type UpdateStatus, type Collection, type Machine, type MachineKind, type Printer, type Rule, type SlicerProfile, type User } from "../api";
import { HomeAssistantSettings, MachineSwitches } from "../components/HomeSwitches";
import { useUser } from "../App";
import { APP_LINKS } from "../appLinks";
import { CategorySelect, Icon, TagInput, buildTree, flattenTree, useCategories, useTags, useToast } from "../components/ui";

const TABS = ["Account", "Categories", "Tags", "Printers", "Auto-tag rules", "Collections", "Users", "System"] as const;
type Tab = (typeof TABS)[number];
const ADMIN_TABS: Tab[] = ["Users", "System"];

export default function Settings() {
  const user = useUser();
  const [params] = useSearchParams();
  const asked = params.get("tab") as Tab | null;
  const [tab, setTab] = useState<Tab>(asked && TABS.includes(asked) ? asked : "Account");
  return (
    <div className="page">
      <div className="page narrow" style={{ padding: 0 }}>
        <h1 style={{ marginBottom: 16 }}>Settings</h1>
        <div className="tabs">
          {TABS.filter((t) => user.role === "admin" || !ADMIN_TABS.includes(t)).map((t) => (
            <button key={t} className={tab === t ? "on" : ""} onClick={() => setTab(t)}>
              {t}
            </button>
          ))}
        </div>
        {tab === "Account" && <Account />}
        {tab === "Categories" && <Categories />}
        {tab === "Tags" && <Tags />}
        {tab === "Printers" && (
          <>
            {user.role === "admin" && <Machines />}
            {user.role === "admin" && <HomeAssistantSettings />}
            <SendFromSlicer />
            {user.role === "admin" && <PrintAlerts />}
            <Printers />
          </>
        )}
        {tab === "Auto-tag rules" && <Rules />}
        {tab === "Collections" && <Collections />}
        {tab === "Users" && <Users />}
        {tab === "System" && <System />}
      </div>
    </div>
  );
}

function useInvalidate() {
  const qc = useQueryClient();
  return (...keys: string[]) => keys.forEach((k) => qc.invalidateQueries({ queryKey: [k] }));
}

function useRun() {
  const toast = useToast();
  return async (fn: () => Promise<unknown>, ok?: string) => {
    try {
      await fn();
      if (ok) toast(ok);
      return true;
    } catch (e) {
      toast((e as Error).message, true);
      return false;
    }
  };
}

/* ---------------------------------------------------------------- account */

function GetTheApps() {
  return (
    <section className="panel col">
      <h2>Get the apps</h2>
      <p className="dim" style={{ margin: 0 }}>Sign in with this server's address and your 3DVault account.</p>
      <div className="app-links">
        {APP_LINKS.map((a) => (
          <div key={a.name} className="app-link">
            <div className="col" style={{ gap: 2, minWidth: 0 }}>
              <strong>{a.name}</strong>
              <span className="dim">{a.detail}</span>
            </div>
            {a.url ? (
              a.download ? (
                <a className="btn" href={a.url} download="3dvault.py">
                  {a.action}
                </a>
              ) : (
                <a className="btn" href={a.url} target="_blank" rel="noopener noreferrer">
                  {a.action}
                </a>
              )
            ) : (
              <span className="dim" style={{ whiteSpace: "nowrap" }}>Coming soon</span>
            )}
          </div>
        ))}
      </div>
    </section>
  );
}

type TokenRow = { id: number; kind: string; name: string; created_at: string; last_used_at: string | null; current: boolean };

function Account() {
  const run = useRun();
  const inv = useInvalidate();
  const tokens = useQuery({ queryKey: ["tokens"], queryFn: () => api<TokenRow[]>("/tokens") });
  const [cur, setCur] = useState("");
  const [next, setNext] = useState("");
  const [newToken, setNewToken] = useState<string | null>(null);
  const [tokenName, setTokenName] = useState("");
  return (
    <div className="col" style={{ gap: 20 }}>
      <GetTheApps />
      <section className="panel col" style={{ maxWidth: 420 }}>
        <h2>Change password</h2>
        <input type="password" placeholder="Current password" value={cur} onChange={(e) => setCur(e.target.value)} autoComplete="current-password" />
        <input type="password" placeholder="New password (8+ characters)" value={next} onChange={(e) => setNext(e.target.value)} autoComplete="new-password" />
        <button
          className="primary"
          disabled={!cur || next.length < 8}
          onClick={async () => (await run(() => api("/auth/password", { method: "POST", json: { current_password: cur, new_password: next } }), "Password changed")) && (setCur(""), setNext(""))}
        >
          Change password
        </button>
      </section>

      <section className="panel col">
        <h2>Signed-in devices and app tokens</h2>
        <p className="dim" style={{ margin: 0 }}>The Mac app signs in and gets its own token. Revoke a token to sign that device out.</p>
        <table className="list">
          <thead>
            <tr>
              <th>Name</th>
              <th>Type</th>
              <th>Last used</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {tokens.data?.map((t) => (
              <tr key={t.id}>
                <td className="ellipsis" style={{ maxWidth: 360 }}>
                  {t.name || "—"} {t.current && <span className="chip accent">this browser</span>}
                </td>
                <td>{t.kind === "device" ? "App token" : "Browser"}</td>
                <td className="dim">{t.last_used_at ? new Date(t.last_used_at + "Z").toLocaleString() : "never"}</td>
                <td style={{ textAlign: "right" }}>
                  {!t.current && (
                    <button className="small danger" onClick={() => run(() => api(`/tokens/${t.id}`, { method: "DELETE" })).then(() => inv("tokens"))}>
                      Revoke
                    </button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        <div className="row">
          <input placeholder="Token name, e.g. Scripts" value={tokenName} onChange={(e) => setTokenName(e.target.value)} style={{ maxWidth: 260 }} />
          <button
            disabled={!tokenName}
            onClick={async () => {
              const r = await api<{ token: string }>(`/tokens?name=${encodeURIComponent(tokenName)}`, { method: "POST" });
              setNewToken(r.token);
              setTokenName("");
              inv("tokens");
            }}
          >
            Create API token
          </button>
        </div>
        {newToken && (
          <div className="panel col" style={{ background: "var(--bg-sunken)" }}>
            <span className="dim">Copy this now. It is not shown again.</span>
            <code style={{ userSelect: "all", overflowWrap: "anywhere" }}>{newToken}</code>
          </div>
        )}
      </section>
    </div>
  );
}

/* ---------------------------------------------------------------- categories */

function Categories() {
  const { data: cats = [] } = useCategories();
  const inv = useInvalidate();
  const run = useRun();
  const flat = flattenTree(buildTree(cats));
  const [name, setName] = useState("");
  const [parent, setParent] = useState<number | null>(null);
  const refresh = () => inv("categories", "models");
  return (
    <section className="panel col">
      <div className="row wrap">
        <input placeholder="New category name" value={name} onChange={(e) => setName(e.target.value)} style={{ maxWidth: 260 }} />
        <div style={{ width: 240 }}>
          <CategorySelect value={parent} onChange={setParent} noneLabel="Top level" />
        </div>
        <button
          className="primary"
          disabled={!name.trim()}
          onClick={async () => (await run(() => api("/categories", { method: "POST", json: { name, parent_id: parent } }))) && (setName(""), refresh())}
        >
          Add
        </button>
      </div>
      <table className="list">
        <thead>
          <tr>
            <th>Name</th>
            <th>Parent</th>
            <th>Models</th>
            <th />
          </tr>
        </thead>
        <tbody>
          {flat.map((c) => (
            <tr key={c.id}>
              <td style={{ paddingLeft: 8 + c.depth * 20 }}>
                <input
                  defaultValue={c.name}
                  onBlur={(e) => e.target.value !== c.name && run(() => api(`/categories/${c.id}`, { method: "PATCH", json: { name: e.target.value, parent_id: c.parent_id } })).then(refresh)}
                />
              </td>
              <td style={{ width: 220 }}>
                <CategorySelect
                  value={c.parent_id}
                  noneLabel="Top level"
                  onChange={(pid) => run(() => api(`/categories/${c.id}`, { method: "PATCH", json: { name: c.name, parent_id: pid } })).then(refresh)}
                />
              </td>
              <td className="dim">{c.total}</td>
              <td style={{ textAlign: "right" }}>
                <button
                  className="small danger"
                  onClick={() =>
                    window.confirm(`Delete “${c.name}”? Its models and subcategories move up one level.`) &&
                    run(() => api(`/categories/${c.id}`, { method: "DELETE" })).then(refresh)
                  }
                >
                  Delete
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {!flat.length && <p className="faint">No categories yet. Try Tools, Household, Toys, Printer parts, Organisers.</p>}
    </section>
  );
}

/* ---------------------------------------------------------------- tags */

function Tags() {
  const { data: tags = [] } = useTags();
  const inv = useInvalidate();
  const run = useRun();
  const [filter, setFilter] = useState("");
  const shown = tags.filter((t) => t.name.includes(filter.toLowerCase()));
  return (
    <section className="panel col">
      <p className="dim" style={{ margin: 0 }}>Rename a tag to an existing name to merge them.</p>
      <input placeholder="Filter…" value={filter} onChange={(e) => setFilter(e.target.value)} style={{ maxWidth: 260 }} />
      <table className="list">
        <thead>
          <tr>
            <th>Tag</th>
            <th>Models</th>
            <th />
          </tr>
        </thead>
        <tbody>
          {shown.map((t) => (
            <tr key={t.id}>
              <td>
                <input
                  defaultValue={t.name}
                  onBlur={(e) => e.target.value.trim() && e.target.value !== t.name && run(() => api(`/tags/${t.id}`, { method: "PATCH", json: { name: e.target.value } })).then(() => inv("tags", "models"))}
                />
              </td>
              <td className="dim">{t.count}</td>
              <td style={{ textAlign: "right" }}>
                <Link className="btn small" to={`/?tags=${encodeURIComponent(t.name)}`}>
                  View
                </Link>{" "}
                <button className="small danger" onClick={() => window.confirm(`Remove tag “${t.name}” from all models?`) && run(() => api(`/tags/${t.id}`, { method: "DELETE" })).then(() => inv("tags", "models"))}>
                  Delete
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}

/* ---------------------------------------------------------------- connected printers */

type MachineForm = {
  id?: number;
  name: string;
  kind: string;
  host: string;
  serial: string;
  secret: string;
  printer_id: number | null;
  enabled: boolean;
  slicer_printer: string;
  installed_filament: string;
  installed_colour: string;
  has_secret?: boolean;
  plate_cycler?: boolean;
  cycler_gcode?: string;
  cycler_cool_minutes?: number;
  cycler_plates?: number;
  night_mode?: boolean;
  night_start?: string;
  night_end?: string;
  night_tz?: string;
};

const EMPTY_MACHINE: MachineForm = { name: "", kind: "", host: "", serial: "", secret: "", printer_id: null, enabled: true, slicer_printer: "", installed_filament: "", installed_colour: "" };

type SlicerPrinter = { name: string; vendor: string; model: string; user: boolean };

/** Search box over Orca's printer profiles; there are about a thousand. */
/** What's loaded in the printer, which slicing for it starts from. */
function InstalledFilament({ form, onChange }: { form: MachineForm; onChange: (patch: Partial<MachineForm>) => void }) {
  const printer = form.slicer_printer.trim();
  const filaments = useQuery({
    queryKey: ["slicer-filaments", printer],
    queryFn: () => api<SlicerProfile[]>(`/slicer/filaments?printer=${encodeURIComponent(printer)}`),
    enabled: !!printer,
    retry: false,
  });
  if (!printer) return null;
  const known = filaments.data?.some((f) => f.name === form.installed_filament);
  return (
    <label>
      Filament in the printer
      <div className="row" style={{ gap: 8 }}>
        <select className="grow" value={form.installed_filament} onChange={(e) => onChange({ installed_filament: e.target.value })}>
          <option value="">The printer profile's default</option>
          {form.installed_filament && !known && <option value={form.installed_filament}>{form.installed_filament}</option>}
          {filaments.data?.map((f) => <option key={f.name} value={f.name}>{f.name.split(" @")[0]}{f.user ? " (imported)" : ""}</option>)}
        </select>
        <input type="color" aria-label="Filament colour" style={{ width: 40, flex: "none", padding: 2 }} value={form.installed_colour || "#808080"} onChange={(e) => onChange({ installed_colour: e.target.value })} />
        {form.installed_colour && <button type="button" className="small" onClick={() => onChange({ installed_colour: "" })}>No colour</button>}
      </div>
      <span className="faint" style={{ fontSize: 12 }}>Slicing for this printer starts with this filament and colour. An AMS slot chosen for the print still takes priority.</span>
    </label>
  );
}

function SlicerPrinterInput({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  const [q, setQ] = useState(value);
  const found = useQuery({
    queryKey: ["slicer-printers", q],
    queryFn: () => api<SlicerPrinter[]>(`/slicer/printers?q=${encodeURIComponent(q)}&limit=30`),
    enabled: q.length >= 2,
  });
  return (
    <>
      <input
        list="slicer-printers"
        value={q}
        placeholder="Bambu Lab A1 mini 0.4 nozzle"
        onChange={(e) => {
          setQ(e.target.value);
          onChange(e.target.value);
        }}
      />
      <datalist id="slicer-printers">
        {found.data?.map((p) => (
          <option key={p.vendor + p.name} value={p.name}>
            {p.user ? "Imported" : p.vendor}
          </option>
        ))}
      </datalist>
    </>
  );
}

function SlicerProfiles() {
  const status = useQuery({ queryKey: ["slicer"], queryFn: () => api<{ available: boolean }>("/slicer") });
  const run = useRun();
  const inv = useInvalidate();
  if (!status.data?.available) {
    return <p className="dim" style={{ margin: 0 }}>Slicing isn't available in this server image, so only pre-sliced files can be printed.</p>;
  }
  return (
    <div className="row" style={{ gap: 8 }}>
      <span className="dim">Import printer, process or filament presets exported from OrcaSlicer or Bambu Studio.</span>
      <span className="spacer" />
      <label className="btn small">
        Import presets…
        <input
          type="file"
          multiple
          accept=".json,.zip,.orca_printer,.orca_filament,.bbscfg,.bbsflmt"
          style={{ display: "none" }}
          onChange={async (e) => {
            const files = Array.from(e.target.files ?? []);
            e.target.value = "";
            if (!files.length) return;
            const form = new FormData();
            files.forEach((f) => form.append("files", f));
            await run(async () => {
              const r = await api<{ imported: string[] }>("/slicer/import", { method: "POST", body: form });
              inv("slicer-printers");
              return r;
            }, "Presets imported");
          }}
        />
      </label>
    </div>
  );
}

type SharedPreset = {
  kind: "machine" | "process" | "filament";
  name: string;
  hash: string;
  inherits: string;
  deleted: boolean;
  updated_at: number;
  updated_by: string;
};
const PRESET_KINDS: Record<SharedPreset["kind"], string> = { machine: "Printers", process: "Processes", filament: "Filaments" };

/** Presets the OrcaSlicer plugin shares between OrcaSlicers. Server slicing can use them too. */
export function SharedPresets() {
  const list = useQuery({ queryKey: ["shared-presets"], queryFn: () => api<SharedPreset[]>("/slicer-sync/presets") });
  const run = useRun();
  const inv = useInvalidate();
  const [open, setOpen] = useState<string | null>(null);
  const [shown, setShown] = useState<Record<string, unknown> | null>(null);
  const live = (list.data ?? []).filter((p) => !p.deleted);
  const key = (p: SharedPreset) => `${p.kind}/${p.name}`;
  const path = (p: SharedPreset) => `/slicer-sync/presets/${p.kind}/${encodeURIComponent(p.name)}`;
  const toggle = async (p: SharedPreset) => {
    if (open === key(p)) {
      setOpen(null);
      return;
    }
    setOpen(key(p));
    setShown(null);
    const got = await api<{ content: Record<string, unknown> | null }>(path(p));
    setShown(got.content ?? {});
  };
  const remove = async (p: SharedPreset) => {
    if (!window.confirm(`Remove “${p.name}”? It's removed from every OrcaSlicer that shares presets, at its next share.`)) return;
    await run(async () => {
      await api(path(p), { method: "DELETE" });
      inv("shared-presets");
      inv("slicer-printers");
    }, "Preset removed");
  };
  return (
    <div className="col" style={{ gap: 6 }}>
      <h3 style={{ margin: "8px 0 0" }}>Shared presets</h3>
      <p className="dim" style={{ margin: 0 }}>
        Your OrcaSlicer presets, shared between OrcaSlicers by the 3DVault plugin. Slicing in 3DVault can use them too: they appear
        with the built-in printers, processes and filaments.
      </p>
      {!live.length && <p className="dim" style={{ margin: 0 }}>None yet. Install the 3DVault plugin in OrcaSlicer and press Share Now on its tab.</p>}
      {(Object.keys(PRESET_KINDS) as SharedPreset["kind"][]).map((k) => {
        const rows = live.filter((p) => p.kind === k);
        if (!rows.length) return null;
        return (
          <div key={k}>
            <div className="dim" style={{ fontSize: 12, margin: "6px 0 2px" }}>{PRESET_KINDS[k]}</div>
            <table className="list">
              <tbody>
                {rows.map((p) => (
                  <Fragment key={key(p)}>
                    <tr style={{ cursor: "pointer" }} onClick={() => toggle(p)}>
                      <td>{p.name}</td>
                      <td className="dim">{p.inherits ? `Based on ${p.inherits}` : ""}</td>
                      <td className="dim">{p.updated_by} · {new Date(p.updated_at * 1000).toLocaleString()}</td>
                      <td style={{ textAlign: "right" }}>
                        <button className="small danger" onClick={(e) => { e.stopPropagation(); remove(p); }}>Remove</button>
                      </td>
                    </tr>
                    {open === key(p) && (
                      <tr>
                        <td colSpan={4}>
                          {shown === null ? (
                            <span className="dim">Loading…</span>
                          ) : (
                            <table className="list" style={{ fontSize: 12 }}>
                              <tbody>
                                {Object.entries(shown)
                                  .filter(([name]) => name !== "printhost_apikey")
                                  .sort(([a], [b]) => a.localeCompare(b))
                                  .map(([name, v]) => (
                                    <tr key={name}>
                                      <td className="dim" style={{ whiteSpace: "nowrap" }}>{name}</td>
                                      <td style={{ wordBreak: "break-word" }}>{Array.isArray(v) ? v.join(", ") : String(v)}</td>
                                    </tr>
                                  ))}
                              </tbody>
                            </table>
                          )}
                        </td>
                      </tr>
                    )}
                  </Fragment>
                ))}
              </tbody>
            </table>
          </div>
        );
      })}
    </div>
  );
}

function Machines() {
  const kinds = useQuery({ queryKey: ["machine-kinds"], queryFn: () => api<MachineKind[]>("/machine-kinds") });
  const machines = useQuery({ queryKey: ["machines"], queryFn: () => api<Machine[]>("/machines"), refetchInterval: 5000 });
  const beds = useQuery({ queryKey: ["printers"], queryFn: () => api<Printer[]>("/printers") });
  const inv = useInvalidate();
  const run = useRun();
  const [form, setForm] = useState<MachineForm | null>(null);
  const kind = kinds.data?.find((k) => k.kind === form?.kind);
  type Found = { kind: string; serial: string; host: string; name: string; model: string; lan_mode: boolean; added: boolean };
  const [found, setFound] = useState<Found[] | null>(null);
  const [searching, setSearching] = useState(false);
  const findPrinters = async () => {
    setSearching(true);
    await run(async () => setFound(await api<Found[]>("/machines/discover", { method: "POST" })));
    setSearching(false);
  };

  const save = async () => {
    if (!form) return;
    // An empty secret on an existing printer keeps the stored one.
    // Night hours are in this browser's time zone.
    const body = { ...form, secret: form.id && !form.secret ? null : form.secret, night_tz: Intl.DateTimeFormat().resolvedOptions().timeZone };
    const ok = await run(() => api(form.id ? `/machines/${form.id}` : "/machines", { method: form.id ? "PATCH" : "POST", json: body }), "Printer saved");
    if (ok) {
      setForm(null);
      inv("machines");
    }
  };

  return (
    <section className="panel col" style={{ marginBottom: 16 }}>
      <div className="row">
        <h2>Connected printers</h2>
        <span className="spacer" />
        {!form && (
          <>
            <button className="small" disabled={searching} onClick={findPrinters}>
              {searching ? "Searching…" : "Find printers"}
            </button>
            <button className="small primary" onClick={() => setForm({ ...EMPTY_MACHINE, kind: kinds.data?.[0]?.kind ?? "" })}>
              Add printer
            </button>
          </>
        )}
      </div>
      {found && !form && (
        <div className="col" style={{ gap: 6 }}>
          {!found.length && (
            <p className="dim" style={{ margin: 0 }}>
              No printers answered. Check the printer is on the same network. The 3DVault container needs host networking to hear printer announcements; otherwise add the printer by IP address.
            </p>
          )}
          {found.map((p) => (
            <div key={p.serial} className="row" style={{ gap: 8 }}>
              <span>
                {p.name} <span className="dim">{[p.model, p.host, p.lan_mode ? null : "not in LAN mode"].filter(Boolean).join(" · ")}</span>
              </span>
              <span className="spacer" />
              {p.added ? (
                <span className="dim">Added</span>
              ) : (
                <button className="small" onClick={() => setForm({ ...EMPTY_MACHINE, name: p.name, kind: p.kind, host: p.host, serial: p.serial })}>
                  Set up
                </button>
              )}
            </div>
          ))}
        </div>
      )}
      <p className="dim" style={{ margin: 0 }}>Printers 3DVault can send prints to. Everyone signed in can print to them and see their status.</p>
      <SlicerProfiles />
      <SharedPresets />
      {!!machines.data?.length && (
        <table className="list">
          <tbody>
            {machines.data.map((m) => (
              <tr key={m.id}>
                <td>{m.name}</td>
                <td className="dim">{kinds.data?.find((k) => k.kind === m.kind)?.label ?? m.kind}</td>
                <td className="dim">{m.enabled ? m.status.state : "disabled"}</td>
                <td style={{ textAlign: "right", whiteSpace: "nowrap" }}>
                  <button className="small" onClick={() => setForm({ ...m, secret: "" })}>
                    Edit
                  </button>{" "}
                  <button
                    className="small danger"
                    onClick={() => window.confirm(`Remove ${m.name}? Its print history is deleted too.`) && run(() => api(`/machines/${m.id}`, { method: "DELETE" })).then(() => inv("machines"))}
                  >
                    Remove
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {form && (
        <div className="col" style={{ gap: 8, maxWidth: 460 }}>
          <label>
            Name
            <input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} placeholder="A1 mini" />
          </label>
          <label>
            Type
            <select value={form.kind} onChange={(e) => setForm({ ...form, kind: e.target.value })}>
              {kinds.data?.map((k) => (
                <option key={k.kind} value={k.kind}>
                  {k.label}
                </option>
              ))}
            </select>
          </label>
          {form.kind === "bambu" && (
            <p className="dim" style={{ margin: 0 }}>
              On the printer, turn on LAN Only mode and Developer Mode (Settings › Network on the A1, P1 and X1). The access code is shown on the same screen.
              Bambu Handy and Bambu cloud stop working with the printer while LAN Only mode is on.
            </p>
          )}
          {kind?.fields.map((f) => (
            <label key={f.key}>
              {f.label}
              {f.secret ? (
                <input
                  type="password"
                  autoComplete="off"
                  value={form.secret}
                  placeholder={form.has_secret ? "Unchanged" : ""}
                  onChange={(e) => setForm({ ...form, secret: e.target.value })}
                />
              ) : (
                <input value={form[f.key as "host" | "serial"]} onChange={(e) => setForm({ ...form, [f.key]: e.target.value })} />
              )}
            </label>
          ))}
          <label>
            Slicer profile
            <SlicerPrinterInput value={form.slicer_printer} onChange={(v) => setForm({ ...form, slicer_printer: v })} />
            <span className="faint" style={{ fontSize: 12 }}>The OrcaSlicer printer used when 3DVault slices for this printer.</span>
          </label>
          <InstalledFilament form={form} onChange={(patch) => setForm({ ...form, ...patch })} />
          <label>
            Bed size
            <select value={form.printer_id ?? ""} onChange={(e) => setForm({ ...form, printer_id: e.target.value ? Number(e.target.value) : null })}>
              <option value="">Unknown</option>
              {beds.data?.map((b) => (
                <option key={b.id} value={b.id}>
                  {b.name}
                </option>
              ))}
            </select>
          </label>
          <PlateCyclerSettings form={form} onChange={(patch) => setForm({ ...form, ...patch })} />
          <NightModeSettings form={form} onChange={(patch) => setForm({ ...form, ...patch })} />
          <label className="row" style={{ gap: 6 }}>
            <input type="checkbox" checked={form.enabled} onChange={(e) => setForm({ ...form, enabled: e.target.checked })} /> Enabled
          </label>
          <div className="row" style={{ gap: 8 }}>
            <button className="primary" disabled={!form.name || !form.kind} onClick={save}>
              Save
            </button>
            <button onClick={() => setForm(null)}>Cancel</button>
          </div>
          {form.id ? <MachineCameras machineId={form.id} /> : <p className="faint" style={{ margin: 0, fontSize: 12 }}>Save the printer to add network cameras to it.</p>}
          {form.id ? <MachineSwitches machineId={form.id} /> : null}
        </div>
      )}
    </section>
  );
}

/* ---------------------------------------------------------------- plate cycler */

type PlateCycler = { id: string; label: string; gcode: string };

/** Slow prints to the quietest speed during set hours, then put them back. */
function NightModeSettings({ form, onChange }: { form: MachineForm; onChange: (patch: Partial<MachineForm>) => void }) {
  return (
    <div className="col" style={{ gap: 6 }}>
      <label className="row" style={{ gap: 6 }}>
        <input type="checkbox" checked={!!form.night_mode} onChange={(e) => onChange({ night_mode: e.target.checked })} /> Night mode
      </label>
      {form.night_mode && (
        <>
          <div className="row" style={{ gap: 8 }}>
            <label className="col" style={{ gap: 2 }}>
              From
              <input type="time" value={form.night_start || "22:00"} onChange={(e) => onChange({ night_start: e.target.value })} />
            </label>
            <label className="col" style={{ gap: 2 }}>
              Until
              <input type="time" value={form.night_end || "07:00"} onChange={(e) => onChange({ night_end: e.target.value })} />
            </label>
          </div>
          <p className="dim" style={{ margin: 0, fontSize: 12 }}>
            Prints run at the slowest speed (Silent) in these hours, then go back to the speed they had. Set a faster speed
            during the night and that print stays at it. Only for printers with speed levels, such as Bambu Lab.
          </p>
        </>
      )}
    </div>
  );
}

/** Swap the plate at the end of each print, so the queue carries on without anyone clearing the bed. */
function PlateCyclerSettings({ form, onChange }: { form: MachineForm; onChange: (patch: Partial<MachineForm>) => void }) {
  const presets = useQuery({ queryKey: ["plate-cyclers"], queryFn: () => api<PlateCycler[]>("/plate-cyclers") });
  const gcode = form.cycler_gcode ?? "";
  const preset = presets.data?.find((p) => p.gcode.trim() === gcode.trim());
  const [custom, setCustom] = useState(false);
  const showGcode = custom || (!!gcode && !preset);
  return (
    <div className="col" style={{ gap: 8 }}>
      <label className="row" style={{ gap: 6 }}>
        <input
          type="checkbox"
          checked={!!form.plate_cycler}
          onChange={(e) => onChange({ plate_cycler: e.target.checked, cycler_gcode: gcode || presets.data?.[0]?.gcode || "", cycler_plates: form.cycler_plates || 5 })}
        />{" "}
        Plate cycler
      </label>
      {form.plate_cycler && (
        <>
          <p className="dim" style={{ margin: 0, fontSize: 13 }}>
            When a print finishes and the next one in the queue is due, 3DVault first sends the printer the moves that swap the plate. That includes prints started on
            the printer or from a slicer. A failed or cancelled print isn't swapped, so someone can check the bed first.
          </p>
          <label>
            Cycler
            <select
              value={showGcode ? "custom" : preset?.id ?? ""}
              onChange={(e) => {
                const p = presets.data?.find((x) => x.id === e.target.value);
                setCustom(!p);
                if (p) onChange({ cycler_gcode: p.gcode });
              }}
            >
              {presets.data?.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.label}
                </option>
              ))}
              <option value="custom">Custom G-code</option>
            </select>
          </label>
          {showGcode && (
            <label>
              Swap G-code
              <textarea rows={10} spellCheck={false} style={{ fontFamily: "ui-monospace, monospace", fontSize: 12 }} value={gcode} onChange={(e) => onChange({ cycler_gcode: e.target.value })} />
              <span className="faint" style={{ fontSize: 12 }}>Sent to the printer on its own, after the print has finished.</span>
            </label>
          )}
          <div className="row" style={{ gap: 8 }}>
            <label className="grow">
              Plates the cycler holds
              <input type="number" min={1} max={100} value={form.cycler_plates || 5} onChange={(e) => onChange({ cycler_plates: Math.min(100, Math.max(1, Number(e.target.value) || 1)) })} />
            </label>
            <label className="grow">
              Let the plate cool first
              <select value={form.cycler_cool_minutes ?? 0} onChange={(e) => onChange({ cycler_cool_minutes: Number(e.target.value) })}>
                {[0, 1, 2, 3, 5, 10, 15, 20, 30].map((n) => (
                  <option key={n} value={n}>
                    {n ? `${n} min` : "No wait"}
                  </option>
                ))}
              </select>
            </label>
          </div>
          <span className="faint" style={{ fontSize: 12 }}>
            Each swap uses one loaded plate. With none left, 3DVault asks for the bed to be cleared instead. Set how many are loaded on the printer's card, here or in the
            apps.
          </span>
        </>
      )}
    </div>
  );
}

/* ---------------------------------------------------------------- network cameras */

type CameraForm = { id?: number; name: string; url: string; username: string; password: string; has_password: boolean; fps: number; height: number; enabled: boolean };
const EMPTY_CAMERA: CameraForm = { name: "", url: "", username: "", password: "", has_password: false, fps: 5, height: 720, enabled: true };
const CAMERA_FPS = [1, 2, 5, 10, 15, 20, 25, 30];
const CAMERA_HEIGHTS: [number, string][] = [[0, "As the camera sends it"], [360, "360p"], [480, "480p"], [720, "720p"], [1080, "1080p"], [1440, "1440p"]];

/** IP cameras watching a printer, shown next to the printer's own camera. */
function MachineCameras({ machineId }: { machineId: number }) {
  const key = ["machine-cameras", machineId];
  const cameras = useQuery({ queryKey: key, queryFn: () => api<CameraConfig[]>(`/machines/${machineId}/cameras`) });
  const qc = useQueryClient();
  const run = useRun();
  const [form, setForm] = useState<CameraForm | null>(null);
  const devices = useQuery({ queryKey: ["camera-devices"], queryFn: () => api<CameraDevice[]>("/cameras/devices"), enabled: !!form, staleTime: 5000 });
  const [preview, setPreview] = useState<{ url?: string; error?: string; loading?: boolean } | null>(null);
  useEffect(() => () => { if (preview?.url) URL.revokeObjectURL(preview.url); }, [preview?.url]);
  const changed = () => {
    qc.invalidateQueries({ queryKey: key });
    qc.invalidateQueries({ queryKey: ["machines"] });
  };
  // An empty password on a saved camera keeps the stored one.
  const body = (f: CameraForm) => ({ ...f, password: f.id && !f.password ? null : f.password });
  const edit = (f: CameraForm | null) => {
    setForm(f);
    setPreview(null);
  };
  const save = async () => {
    if (!form) return;
    const ok = await run(() => api(form.id ? `/cameras/${form.id}` : `/machines/${machineId}/cameras`, { method: form.id ? "PATCH" : "POST", json: body(form) }), "Camera saved");
    if (ok) {
      edit(null);
      changed();
    }
  };
  const test = async () => {
    if (!form) return;
    setPreview({ loading: true });
    try {
      const res = await fetch(`${BASE}/cameras/test`, {
        method: "POST",
        credentials: "same-origin",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ ...body(form), camera_id: form.id ?? null }),
      });
      if (!res.ok) {
        const detail = await res.json().then((b) => b.detail, () => res.statusText);
        throw new ApiError(res.status, typeof detail === "string" ? detail : JSON.stringify(detail));
      }
      setPreview({ url: URL.createObjectURL(await res.blob()) });
    } catch (e) {
      setPreview({ error: (e as Error).message });
    }
  };

  return (
    <div className="col" style={{ gap: 8, marginTop: 8 }}>
      <div className="row">
        <h3 style={{ margin: 0 }}>Network cameras</h3>
        <span className="spacer" />
        {!form && (
          <button className="small" onClick={() => edit({ ...EMPTY_CAMERA })}>
            Add camera
          </button>
        )}
      </div>
      <p className="dim" style={{ margin: 0, fontSize: 13 }}>
        IP cameras on your network, or USB cameras plugged into the server, shown alongside the printer's own camera. You can switch between them on the printer's card.
      </p>
      {!!cameras.data?.length && (
        <table className="list">
          <tbody>
            {cameras.data.map((c) => (
              <tr key={c.id}>
                <td>{c.name}</td>
                <td className="dim">
                  {c.enabled ? `${c.fps} fps · ${c.height ? `${c.height}p` : "full size"}` : "off"}
                </td>
                <td style={{ textAlign: "right", whiteSpace: "nowrap" }}>
                  <button className="small" onClick={() => edit({ ...c, password: "" })}>
                    Edit
                  </button>{" "}
                  <button
                    className="small danger"
                    onClick={() => window.confirm(`Remove the camera ${c.name}?`) && run(() => api(`/cameras/${c.id}`, { method: "DELETE" })).then(changed)}
                  >
                    Remove
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {form && (
        <div className="col" style={{ gap: 8 }}>
          <label>
            Name
            <input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} placeholder="Side view" />
          </label>
          <label>
            Address
            <input value={form.url} onChange={(e) => setForm({ ...form, url: e.target.value })} placeholder="rtsp://192.168.1.50:554/stream1" autoComplete="off" spellCheck={false} />
            <span className="faint" style={{ fontSize: 12 }}>
              An RTSP stream (rtsp://), an MJPEG stream or a JPEG snapshot address (http://). The camera's manual or app lists them. For a USB camera plugged into the server, its device, such as /dev/video0.
            </span>
          </label>
          {!!devices.data?.length && (
            <div className="row" style={{ gap: 6, flexWrap: "wrap" }}>
              <span className="dim" style={{ fontSize: 13 }}>USB cameras on the server:</span>
              {devices.data.map((d) => (
                <button
                  key={d.path}
                  className="small"
                  title={`${d.path}${d.bus ? ` · ${d.bus}` : ""}`}
                  onClick={() => setForm({ ...form, url: d.path, name: form.name.trim() ? form.name : d.name, username: "", password: "" })}
                >
                  {d.name} ({d.path})
                </button>
              ))}
            </div>
          )}
          <label>
            User name
            <input value={form.username} onChange={(e) => setForm({ ...form, username: e.target.value })} autoComplete="off" />
          </label>
          <label>
            Password
            <input type="password" autoComplete="new-password" value={form.password} placeholder={form.has_password ? "Unchanged" : ""} onChange={(e) => setForm({ ...form, password: e.target.value })} />
          </label>
          <div className="row" style={{ gap: 8 }}>
            <label className="grow">
              Frame rate
              <select value={form.fps} onChange={(e) => setForm({ ...form, fps: Number(e.target.value) })}>
                {CAMERA_FPS.map((n) => (
                  <option key={n} value={n}>
                    {n} fps
                  </option>
                ))}
              </select>
            </label>
            <label className="grow">
              Resolution
              <select value={form.height} onChange={(e) => setForm({ ...form, height: Number(e.target.value) })}>
                {CAMERA_HEIGHTS.map(([h, label]) => (
                  <option key={h} value={h}>
                    {label}
                  </option>
                ))}
              </select>
            </label>
          </div>
          <span className="faint" style={{ fontSize: 12 }}>
            The server scales the picture down and sends no more than this many frames a second. It can't go above what the camera sends. Lower settings use less data and server power.
          </span>
          <label className="row" style={{ gap: 6 }}>
            <input type="checkbox" checked={form.enabled} onChange={(e) => setForm({ ...form, enabled: e.target.checked })} /> Show this camera
          </label>
          {preview && (
            <div>
              {preview.loading && <span className="dim">Connecting to the camera…</span>}
              {preview.error && <span style={{ color: "var(--danger, #d33)" }}>{preview.error}</span>}
              {preview.url && <img src={preview.url} alt="Test picture from the camera" style={{ maxWidth: "100%", maxHeight: 240, borderRadius: 8, display: "block" }} />}
            </div>
          )}
          <div className="row" style={{ gap: 8 }}>
            <button className="primary" disabled={!form.name.trim() || !form.url.trim()} onClick={save}>
              Save camera
            </button>
            <button disabled={!form.url.trim() || preview?.loading} onClick={test}>
              Test
            </button>
            <button onClick={() => edit(null)}>Cancel</button>
          </div>
        </div>
      )}
    </div>
  );
}

/* ---------------------------------------------------------------- print alerts */

type NotifierCfg = { kind: string; url: string; topic: string; user_key: string; has_secret: boolean; events: string[] };

const NOTIFIERS: Record<string, { label: string; url?: string; topic?: boolean; userKey?: boolean; secret?: string }> = {
  ntfy: { label: "ntfy", url: "Server (https://ntfy.sh or your own)", topic: true, secret: "Access token (optional)" },
  gotify: { label: "Gotify", url: "Server address", secret: "App token" },
  pushover: { label: "Pushover", userKey: true, secret: "App API token" },
  discord: { label: "Discord webhook", url: "Webhook URL" },
  webhook: { label: "Webhook (Home Assistant and others)", url: "Webhook URL", secret: "Bearer token (optional)" },
};
const EVENT_LABELS: Record<string, string> = { started: "Started", finished: "Finished", failed: "Failed", paused: "Paused" };

/** How to send prints here from OrcaSlicer or Bambu Studio, which treat 3DVault as OctoPrint. */
function SendFromSlicer() {
  const machines = useQuery({ queryKey: ["machines"], queryFn: () => api<Machine[]>("/machines") });
  const inv = useInvalidate();
  const run = useRun();
  const [key, setKey] = useState<string | null>(null);
  if (!machines.data?.length) return null;
  return (
    <section className="panel col">
      <h2>Send from a slicer</h2>
      <p className="dim" style={{ margin: 0 }}>
        OrcaSlicer can send prints to the queue here. In the printer's connection settings choose OctoPrint as the host type, then enter the host address below and an API key. For a Bambu Lab printer, first turn on “Use 3rd-party print host” in its printer settings. Bambu Studio only offers this for third-party printer presets.
      </p>
      {machines.data.map((m) => (
        <div key={m.id} className="row" style={{ gap: 8 }}>
          <span className="grow ellipsis">{m.name}</span>
          <code style={{ userSelect: "all" }}>{`${directOrigin()}/print-host/${m.id}`}</code>
        </div>
      ))}
      {key ? (
        <div className="col" style={{ gap: 4 }}>
          <span className="dim">API key. Copy it now, as it isn't shown again.</span>
          <code style={{ userSelect: "all", overflowWrap: "anywhere" }}>{key}</code>
        </div>
      ) : (
        <button
          style={{ alignSelf: "flex-start" }}
          onClick={() =>
            run(async () => {
              const r = await api<{ token: string }>("/tokens?name=Slicer", { method: "POST" });
              setKey(r.token);
              inv("tokens");
            })
          }
        >
          Create API key
        </button>
      )}
    </section>
  );
}

function PrintAlerts() {
  const cfg = useQuery({ queryKey: ["notifier"], queryFn: () => api<NotifierCfg>("/notifier") });
  const run = useRun();
  const inv = useInvalidate();
  const [form, setForm] = useState<(NotifierCfg & { secret: string }) | null>(null);
  useEffect(() => {
    if (cfg.data && !form) setForm({ ...cfg.data, secret: "" });
  }, [cfg.data, form]);
  if (!form) return null;
  const spec = NOTIFIERS[form.kind];
  const save = () =>
    run(() => api("/notifier", { method: "PUT", json: { ...form, secret: form.secret || (form.has_secret ? null : "") } }), "Saved").then(() => inv("notifier"));
  return (
    <section className="panel col" style={{ marginBottom: 16 }}>
      <h2>Print alerts</h2>
      <p className="dim" style={{ margin: 0 }}>
        The iPhone app follows your prints with a Live Activity and its own notifications. To hear about prints the moment they finish or fail,
        wherever you are, this server can also post to a service you already use. Nothing goes through anyone else's servers.
      </p>
      <label>
        Send alerts to
        <select value={form.kind} onChange={(e) => setForm({ ...form, kind: e.target.value })}>
          <option value="">Nowhere</option>
          {Object.entries(NOTIFIERS).map(([k, v]) => (
            <option key={k} value={k}>{v.label}</option>
          ))}
        </select>
      </label>
      {spec?.url && (
        <label>
          {spec.url}
          <input value={form.url} onChange={(e) => setForm({ ...form, url: e.target.value })} placeholder="https://" />
        </label>
      )}
      {spec?.topic && (
        <label>
          Topic
          <input value={form.topic} onChange={(e) => setForm({ ...form, topic: e.target.value })} />
        </label>
      )}
      {spec?.userKey && (
        <label>
          User key
          <input value={form.user_key} onChange={(e) => setForm({ ...form, user_key: e.target.value })} />
        </label>
      )}
      {spec?.secret && (
        <label>
          {spec.secret}
          <input type="password" autoComplete="off" value={form.secret} placeholder={form.has_secret ? "Unchanged" : ""} onChange={(e) => setForm({ ...form, secret: e.target.value })} />
        </label>
      )}
      {form.kind && (
        <div className="row" style={{ gap: 12, flexWrap: "wrap" }}>
          {Object.entries(EVENT_LABELS).map(([k, label]) => (
            <label key={k} className="row" style={{ gap: 6 }}>
              <input
                type="checkbox"
                checked={form.events.includes(k)}
                onChange={(e) => setForm({ ...form, events: e.target.checked ? [...form.events, k] : form.events.filter((x) => x !== k) })}
              />
              {label}
            </label>
          ))}
        </div>
      )}
      <div className="row" style={{ gap: 8 }}>
        <button className="small primary" onClick={save}>Save</button>
        {form.kind && cfg.data?.kind === form.kind && (
          <button className="small" onClick={() => run(() => api("/notifier/test", { method: "POST" }), "Test sent")}>
            Send test
          </button>
        )}
      </div>
    </section>
  );
}

/* ---------------------------------------------------------------- printers */

function Printers() {
  const q = useQuery({ queryKey: ["printers"], queryFn: () => api<Printer[]>("/printers") });
  const inv = useInvalidate();
  const run = useRun();
  const [p, setP] = useState({ name: "", x: "", y: "", z: "" });
  const save = (row: Printer, patch: Partial<Printer>) => run(() => api(`/printers/${row.id}`, { method: "PATCH", json: { ...row, ...patch } })).then(() => inv("printers"));
  return (
    <section className="panel col">
      <h2>Bed sizes</h2>
      <p className="dim" style={{ margin: 0 }}>Build volumes in mm. Used by the “Fits printer” filter. Parts may be rotated to fit.</p>
      <table className="list">
        <thead>
          <tr>
            <th>Name</th>
            <th>X</th>
            <th>Y</th>
            <th>Z</th>
            <th />
          </tr>
        </thead>
        <tbody>
          {q.data?.map((row) => (
            <tr key={row.id}>
              <td>
                <input defaultValue={row.name} onBlur={(e) => e.target.value !== row.name && save(row, { name: e.target.value })} />
              </td>
              {(["x", "y", "z"] as const).map((k) => (
                <td key={k} style={{ width: 90 }}>
                  <input inputMode="decimal" defaultValue={row[k]} onBlur={(e) => Number(e.target.value) !== row[k] && save(row, { [k]: Number(e.target.value) })} />
                </td>
              ))}
              <td style={{ textAlign: "right" }}>
                <button className="small danger" onClick={() => run(() => api(`/printers/${row.id}`, { method: "DELETE" })).then(() => inv("printers"))}>
                  Delete
                </button>
              </td>
            </tr>
          ))}
          <tr>
            <td>
              <input placeholder="New printer" value={p.name} onChange={(e) => setP({ ...p, name: e.target.value })} />
            </td>
            {(["x", "y", "z"] as const).map((k) => (
              <td key={k}>
                <input inputMode="decimal" placeholder={k.toUpperCase()} value={p[k]} onChange={(e) => setP({ ...p, [k]: e.target.value })} />
              </td>
            ))}
            <td style={{ textAlign: "right" }}>
              <button
                className="small primary"
                disabled={!p.name || !p.x || !p.y || !p.z}
                onClick={async () =>
                  (await run(() => api("/printers", { method: "POST", json: { name: p.name, x: +p.x, y: +p.y, z: +p.z } }))) && (setP({ name: "", x: "", y: "", z: "" }), inv("printers"))
                }
              >
                Add
              </button>
            </td>
          </tr>
        </tbody>
      </table>
    </section>
  );
}

/* ---------------------------------------------------------------- rules */

const FIELD_LABELS: Record<Rule["field"], string> = { any: "Name, file or link", filename: "File names", name: "Model name", source_url: "Source link" };

function Rules() {
  const q = useQuery({ queryKey: ["rules"], queryFn: () => api<Rule[]>("/rules") });
  const inv = useInvalidate();
  const run = useRun();
  const blank = { name: "", field: "any" as Rule["field"], pattern: "", add_tags: [] as string[], category_id: null as number | null, enabled: true };
  const [draft, setDraft] = useState(blank);
  return (
    <div className="col" style={{ gap: 16 }}>
      <section className="panel col">
        <h2>New rule</h2>
        <p className="dim" style={{ margin: 0 }}>
          When an imported model’s text contains the pattern, add the tags and set the category if none is set. Example: file names contain “gridfinity” → tag
          gridfinity, category Organisers.
        </p>
        <div className="row wrap">
          <select value={draft.field} onChange={(e) => setDraft({ ...draft, field: e.target.value as Rule["field"] })} style={{ width: 180 }}>
            {Object.entries(FIELD_LABELS).map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </select>
          <span className="dim">contains</span>
          <input placeholder="pattern" value={draft.pattern} onChange={(e) => setDraft({ ...draft, pattern: e.target.value, name: draft.name || e.target.value })} style={{ width: 180 }} />
        </div>
        <div className="row wrap">
          <div className="grow" style={{ minWidth: 220 }}>
            <TagInput value={draft.add_tags} onChange={(add_tags) => setDraft({ ...draft, add_tags })} placeholder="Tags to add…" />
          </div>
          <div style={{ width: 220 }}>
            <CategorySelect value={draft.category_id} onChange={(category_id) => setDraft({ ...draft, category_id })} noneLabel="Don't set category" />
          </div>
          <button
            className="primary"
            disabled={!draft.pattern || (!draft.add_tags.length && !draft.category_id)}
            onClick={async () => (await run(() => api("/rules", { method: "POST", json: draft }))) && (setDraft(blank), inv("rules"))}
          >
            Add rule
          </button>
        </div>
      </section>
      <section className="panel col">
        <div className="row">
          <h2>Rules</h2>
          <span className="spacer" />
          <button onClick={() => run(() => api("/rules/apply?untriaged_only=true", { method: "POST" }), "Applying rules to untriaged models…")}>Run on untriaged</button>
          <button onClick={() => run(() => api("/rules/apply?untriaged_only=false", { method: "POST" }), "Applying rules to the whole library…")}>Run on everything</button>
        </div>
        {(q.data ?? []).map((r) => (
          <div key={r.id} className="row wrap" style={{ borderTop: "1px solid var(--border)", paddingTop: 10 }}>
            <input
              type="checkbox"
              checked={r.enabled}
              onChange={(e) => run(() => api(`/rules/${r.id}`, { method: "PATCH", json: { ...r, enabled: e.target.checked } })).then(() => inv("rules"))}
            />
            <span className="grow">
              {FIELD_LABELS[r.field]} contains <code>{r.pattern}</code> →{" "}
              {r.add_tags.map((t) => (
                <span key={t} className="chip accent" style={{ marginRight: 4 }}>
                  {t}
                </span>
              ))}
              {r.category_id && <CategoryName id={r.category_id} />}
            </span>
            <button className="small danger" onClick={() => run(() => api(`/rules/${r.id}`, { method: "DELETE" })).then(() => inv("rules"))}>
              Delete
            </button>
          </div>
        ))}
        {!q.data?.length && <p className="faint">No rules yet.</p>}
      </section>
    </div>
  );
}

function CategoryName({ id }: { id: number }) {
  const { data: cats = [] } = useCategories();
  const c = cats.find((x) => x.id === id);
  return <span className="chip">{c ? c.name : "?"}</span>;
}

/* ---------------------------------------------------------------- collections */

function Collections() {
  const q = useQuery({ queryKey: ["collections"], queryFn: () => api<Collection[]>("/collections") });
  const inv = useInvalidate();
  const run = useRun();
  const user = useUser();
  const [name, setName] = useState("");
  return (
    <section className="panel col">
      <p className="dim" style={{ margin: 0 }}>
        Manual collections hold models you add. Smart collections are saved filters: set filters in the library, then press Save.
      </p>
      <div className="row">
        <input placeholder="New manual collection" value={name} onChange={(e) => setName(e.target.value)} style={{ maxWidth: 260 }} />
        <button disabled={!name} onClick={async () => (await run(() => api("/collections", { method: "POST", json: { name, kind: "manual" } }))) && (setName(""), inv("collections"))}>
          Create
        </button>
      </div>
      <table className="list">
        <thead>
          <tr>
            <th>Name</th>
            <th>Type</th>
            <th>Shared</th>
            <th />
          </tr>
        </thead>
        <tbody>
          {q.data?.map((c) => {
            const mine = c.owner_id === user.id || user.role === "admin";
            return (
              <tr key={c.id}>
                <td>
                  <input
                    defaultValue={c.name}
                    disabled={!mine}
                    onBlur={(e) => e.target.value !== c.name && run(() => api(`/collections/${c.id}`, { method: "PATCH", json: { ...c, name: e.target.value } })).then(() => inv("collections"))}
                  />
                </td>
                <td className="dim">{c.kind === "smart" ? "Smart" : `Manual · ${c.count}`}</td>
                <td>
                  <input
                    type="checkbox"
                    checked={c.shared}
                    disabled={!mine}
                    onChange={(e) => run(() => api(`/collections/${c.id}`, { method: "PATCH", json: { ...c, shared: e.target.checked } })).then(() => inv("collections"))}
                  />
                </td>
                <td style={{ textAlign: "right" }}>
                  <Link className="btn small" to={`/?collection_id=${c.id}`}>
                    Open
                  </Link>{" "}
                  {mine && (
                    <button className="small danger" onClick={() => run(() => api(`/collections/${c.id}`, { method: "DELETE" })).then(() => inv("collections"))}>
                      Delete
                    </button>
                  )}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </section>
  );
}

/* ---------------------------------------------------------------- users */

function Users() {
  const me = useUser();
  const q = useQuery({ queryKey: ["users"], queryFn: () => api<User[]>("/users") });
  const inv = useInvalidate();
  const run = useRun();
  const [u, setU] = useState({ username: "", display_name: "", password: "", role: "member" });
  return (
    <div className="col" style={{ gap: 16 }}>
      <section className="panel col">
        <h2>Add a person</h2>
        <p className="dim" style={{ margin: 0 }}>Members can upload, tag and edit anything, and delete only what they uploaded. Admins manage users and settings.</p>
        <div className="row wrap">
          <input placeholder="Username" value={u.username} onChange={(e) => setU({ ...u, username: e.target.value })} style={{ width: 160 }} />
          <input placeholder="Display name" value={u.display_name} onChange={(e) => setU({ ...u, display_name: e.target.value })} style={{ width: 180 }} />
          <input placeholder="Password (8+)" type="password" value={u.password} onChange={(e) => setU({ ...u, password: e.target.value })} style={{ width: 180 }} autoComplete="new-password" />
          <select value={u.role} onChange={(e) => setU({ ...u, role: e.target.value })} style={{ width: 120 }}>
            <option value="member">Member</option>
            <option value="admin">Admin</option>
          </select>
          <button
            className="primary"
            disabled={!u.username || u.password.length < 8}
            onClick={async () => (await run(() => api("/users", { method: "POST", json: u }), `Added ${u.username}`)) && (setU({ username: "", display_name: "", password: "", role: "member" }), inv("users"))}
          >
            Add
          </button>
        </div>
      </section>
      <section className="panel">
        <table className="list">
          <thead>
            <tr>
              <th>Username</th>
              <th>Display name</th>
              <th>Role</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {q.data?.map((row) => (
              <tr key={row.id}>
                <td>{row.username}</td>
                <td>
                  <input
                    defaultValue={row.display_name}
                    onBlur={(e) => e.target.value !== row.display_name && run(() => api(`/users/${row.id}`, { method: "PATCH", json: { display_name: e.target.value } })).then(() => inv("users"))}
                  />
                </td>
                <td style={{ width: 130 }}>
                  <select value={row.role} onChange={(e) => run(() => api(`/users/${row.id}`, { method: "PATCH", json: { role: e.target.value } })).then(() => inv("users"))}>
                    <option value="member">Member</option>
                    <option value="admin">Admin</option>
                  </select>
                </td>
                <td style={{ textAlign: "right", whiteSpace: "nowrap" }}>
                  <button
                    className="small"
                    onClick={() => {
                      const pw = window.prompt(`New password for ${row.username} (8+ characters). This signs them out everywhere.`);
                      if (pw) run(() => api(`/users/${row.id}`, { method: "PATCH", json: { password: pw } }), "Password reset");
                    }}
                  >
                    Reset password
                  </button>{" "}
                  {row.id !== me.id && (
                    <button
                      className="small danger"
                      onClick={() => window.confirm(`Delete ${row.username}? Their models stay in the library.`) && run(() => api(`/users/${row.id}`, { method: "DELETE" })).then(() => inv("users"))}
                    >
                      Delete
                    </button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
    </div>
  );
}

/* ---------------------------------------------------------------- storage */

const MOVE_PHASES: Record<string, string> = {
  starting: "Getting ready",
  copying: "Copying files",
  checking: "Checking every copied file",
  finishing: "Catching up with the last changes",
};

/** Keep the library on a plugged-in drive (Home Assistant add-on only). See server/app/storage.py. */
function Storage() {
  const run = useRun();
  const qc = useQueryClient();
  const status = useQuery({
    queryKey: ["storage"],
    queryFn: () => api<StorageStatus>("/storage"),
    refetchInterval: (q) => (q.state.data?.move && !["done", "failed"].includes(q.state.data.move.phase) ? 1000 : 20000),
  });
  const s = status.data;
  const drives = useQuery({ queryKey: ["storage-drives"], queryFn: () => api<StorageDrive[]>("/storage/drives"), enabled: !!s?.available });
  if (!s?.available) return null;
  const move = s.move;
  const busy = !!move && !["done", "failed"].includes(move.phase);
  const refresh = () => {
    qc.invalidateQueries({ queryKey: ["storage"] });
    qc.invalidateQueries({ queryKey: ["storage-drives"] });
  };

  const moveTo = (target: string, label: string) => {
    const where = target === "internal" ? "back to the internal storage" : `to \u201c${label}\u201d`;
    const text =
      `Move the library ${where}?\n\n` +
      "3DVault copies every model and the inbox, checks each file, then switches over. The library stays usable while it copies; " +
      "uploads and changes pause for a moment at the end. The old copy is kept until you delete it." +
      (target === "internal" ? "" : "\n\nKeep the drive plugged in: while it's unplugged, files can't be opened, uploaded or printed. " +
        "Home Assistant backups don't include files on the drive.");
    if (!window.confirm(text)) return;
    run(() => api("/storage/move", { method: "POST", json: { target } })).then(refresh);
  };

  const forget = () => {
    if (!window.confirm(
      `Stop using \u201c${s.label}\u201d and go back to the internal storage without it?\n\n` +
      "Only do this if the drive is lost or broken. Nothing is copied: the library uses whatever is in the internal folder " +
      "(the copy from before the move, unless it was deleted). Models whose files were only on the drive stay listed, but their files won't open.",
    )) return;
    run(() => api("/storage/forget-drive", { method: "POST" }), "Back on the internal storage").then(refresh);
  };

  const deleteOld = () => {
    if (!window.confirm(`Delete the old copy of the library (${formatBytes(s.old_copy_bytes ?? 0)})? The library in use isn't touched. This can't be undone.`)) return;
    run(() => api("/storage/delete-old", { method: "POST" }), "Old copy deleted").then(refresh);
  };

  return (
    <section className="panel col">
      <h2>Storage</h2>
      <div className="row wrap" style={{ gap: 10 }}>
        <Icon name="drive" />
        <span>
          The library is on <strong>{s.on_drive ? s.label : "Home Assistant's own storage"}</strong>
          {s.online && s.free != null && s.total != null && <span className="dim"> · {formatBytes(s.free)} free of {formatBytes(s.total)}</span>}
        </span>
        {!s.online && <span className="chip danger">Not connected</span>}
      </div>
      <code className="dim ellipsis" style={{ fontSize: 12 }}>{s.library_folder}</code>

      {busy && move && (
        <div className="col" style={{ gap: 6 }}>
          <span>
            Moving to <strong>{move.label}</strong>: {MOVE_PHASES[move.phase]}
            {move.phase === "copying" && move.total_bytes > 0 && (
              <span className="dim"> · {formatBytes(move.done_bytes)} of {formatBytes(move.total_bytes)}, {move.files} files</span>
            )}
          </span>
          <div className="progress">
            <div style={{ width: `${move.total_bytes ? Math.min(100, (100 * move.done_bytes) / move.total_bytes) : 0}%` }} />
          </div>
          <span className="faint" style={{ fontSize: 12 }}>You can leave this page; the move carries on.</span>
        </div>
      )}
      {move?.phase === "failed" && (
        <span style={{ color: "var(--danger)" }}>
          The move to {move.label} didn't finish: {move.error}. The library is still where it was, and nothing was deleted.
        </span>
      )}
      {move?.phase === "done" && <span className="dim">Moved to {move.label}. Every file was checked.</span>}

      {!busy && (
        <>
          <div className="row wrap" style={{ gap: 8, alignItems: "baseline" }}>
            <strong style={{ fontSize: 13 }}>Plugged-in drives</strong>
            <button className="small ghost" onClick={refresh}>
              <Icon name="refresh" /> Refresh
            </button>
          </div>
          {drives.data?.length === 0 && (
            <span className="dim" style={{ fontSize: 13 }}>
              No drives found. Plug a USB drive into the Home Assistant machine and press Refresh. Home Assistant OS shows
              drives to add-ons by itself; other installs don't.
            </span>
          )}
          {drives.data?.map((d) => (
            <div key={d.mount} className="row wrap" style={{ gap: 10 }}>
              <Icon name="drive" />
              <span className="grow">
                <strong>{d.label}</strong>{" "}
                <span className="dim">
                  {formatBytes(d.free)} free of {formatBytes(d.total)}
                  {d.fs && d.fs !== "test" ? ` · ${d.fs}` : ""}
                </span>
                {d.note && <span style={{ color: "var(--warn)", fontSize: 12 }}> · {d.note}</span>}
                {!d.writable && <span style={{ color: "var(--danger)", fontSize: 12 }}> · read-only</span>}
              </span>
              {d.current ? (
                <span className="chip">In use</span>
              ) : (
                <button className="small primary" disabled={!d.writable || !s.online} onClick={() => moveTo(d.mount, d.label)}>
                  Use This Drive
                </button>
              )}
            </div>
          ))}
          {s.on_drive && !s.online && (
            <div className="row wrap" style={{ gap: 10 }}>
              <span className="dim" style={{ fontSize: 13 }}>
                Plug the drive back in to carry on. If it's lost or broken:
              </span>
              <button className="small danger" onClick={forget}>
                Stop Using This Drive
              </button>
            </div>
          )}
          {s.on_drive && s.online && (
            <div className="row">
              <button className="small" disabled={!s.online} onClick={() => moveTo("internal", "internal storage")}>
                Move Back to Internal Storage
              </button>
            </div>
          )}
          {!!s.old_copy_bytes && s.online && (
            <div className="row wrap" style={{ gap: 10 }}>
              <span className="dim" style={{ fontSize: 13 }}>
                The copy from before the last move is still there ({formatBytes(s.old_copy_bytes)}).
              </span>
              <button className="small danger" onClick={deleteOld}>
                Delete Old Copy
              </button>
            </div>
          )}
        </>
      )}
    </section>
  );
}

/* ---------------------------------------------------------------- system */

type JobSummary = { counts: Record<string, number>; recent_errors: { id: number; kind: string; payload: Record<string, unknown>; error: string }[] };

function SoftwareUpdates() {
  const run = useRun();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["updates"], queryFn: () => api<UpdateStatus>("/updates") });
  const [checking, setChecking] = useState(false);
  const u = q.data;
  if (!u) return null;
  const save = (next: UpdateStatus) => qc.setQueryData(["updates"], next);
  const checked = u.checked_at ? new Date(u.checked_at * 1000).toLocaleString() : null;
  return (
    <section className="panel col">
      <h2>Software updates</h2>
      <div className="row wrap" style={{ gap: 10 }}>
        <span>
          This server runs <strong>3DVault {u.current}</strong>
        </span>
        {u.available ? (
          <span className="chip warn">{u.latest} available</span>
        ) : u.latest ? (
          <span className="chip ok">Up to date</span>
        ) : null}
        <span className="spacer" />
        <button
          disabled={checking}
          onClick={async () => {
            setChecking(true);
            await run(async () => save(await api<UpdateStatus>("/updates/check", { method: "POST" })));
            setChecking(false);
          }}
        >
          <Icon name="refresh" /> {checking ? "Checking…" : "Check now"}
        </button>
      </div>
      {u.error && <div className="danger-text" style={{ fontSize: 13 }}>{u.error}</div>}
      {u.available && (
        <>
          <p className="dim" style={{ margin: 0 }}>
            {u.install === "addon"
              ? "Update it from Home Assistant: Settings > Add-ons > 3DVault, then Update. Home Assistant may take a few hours to notice a new release; Check for updates in the Add-on Store speeds it up."
              : "Pull the new image and recreate the container (on Unraid, Check for Updates then Apply Update on the Docker page). Your library and data are kept."}
          </p>
          {u.notes && <pre className="update-notes">{u.notes}</pre>}
          <a className="link" href={u.url} target="_blank" rel="noopener noreferrer">
            Release notes on GitHub
          </a>
        </>
      )}
      <label className="row" style={{ gap: 8 }}>
        <input
          type="checkbox"
          checked={!!u.enabled}
          onChange={(e) => run(async () => save(await api<UpdateStatus>("/updates/settings", { method: "PUT", json: { enabled: e.target.checked } })))}
        />
        <span>Check GitHub for a new release once a day</span>
      </label>
      <span className="faint" style={{ fontSize: 12 }}>
        Only asks GitHub for the latest 3DVault release; nothing about this server or its library is sent.
        {checked && ` Last checked ${checked}.`}
      </span>
    </section>
  );
}

function System() {
  const run = useRun();
  const settings = useQuery({ queryKey: ["settings"], queryFn: () => api<Record<string, string>>("/settings") });
  const jobs = useQuery({ queryKey: ["jobs"], queryFn: () => api<JobSummary>("/jobs/summary"), refetchInterval: 5000 });
  const stats = useQuery({ queryKey: ["stats"], queryFn: () => api<{ models: number; untriaged: number; trash: number; tags: number }>("/stats") });
  const [token, setToken] = useState<string | null>(null);
  return (
    <div className="col" style={{ gap: 16 }}>
      <SoftwareUpdates />
      <Storage />
      <section className="panel col">
        <h2>Library</h2>
        <div className="row wrap" style={{ gap: 18 }}>
          <span>
            <strong>{stats.data?.models ?? "…"}</strong> <span className="dim">models</span>
          </span>
          <span>
            <strong>{stats.data?.untriaged ?? "…"}</strong> <span className="dim">untriaged</span>
          </span>
          <span>
            <strong>{stats.data?.tags ?? "…"}</strong> <span className="dim">tags in use</span>
          </span>
          <Link to="/trash" className="link">
            {stats.data?.trash ?? 0} in trash
          </Link>
        </div>
        <div className="row">
          <button onClick={() => run(() => api("/admin/rescan", { method: "POST" }), "Rescan queued")}>
            <Icon name="refresh" /> Rescan library folder
          </button>
          <span className="faint" style={{ fontSize: 12 }}>
            Picks up files added or removed directly on the NAS, and rebuilds models from model.json sidecars.
          </span>
        </div>
      </section>

      <section className="panel col">
        <h2>Background jobs</h2>
        <div className="row wrap" style={{ gap: 14 }}>
          {["queued", "running", "done", "error"].map((s) => (
            <span key={s}>
              <strong>{jobs.data?.counts[s] ?? 0}</strong> <span className="dim">{s}</span>
            </span>
          ))}
        </div>
        {jobs.data?.recent_errors.map((j) => (
          <div key={j.id} className="row" style={{ fontSize: 12 }}>
            <span className="chip danger">{j.kind}</span>
            <code className="dim ellipsis grow" title={j.error}>
              {j.error}
            </code>
          </div>
        ))}
      </section>

      <section className="panel col" style={{ maxWidth: 560 }}>
        <h2>Integrations</h2>
        <label className="field">
          Thingiverse app token (optional, for importing details from Thingiverse links)
          <input
            type="password"
            placeholder={settings.data?.thingiverse_token ? "••••••••  (set)" : "Paste token"}
            value={token ?? ""}
            onChange={(e) => setToken(e.target.value)}
          />
        </label>
        <div className="row">
          <button className="primary" disabled={token === null} onClick={() => run(() => api("/settings", { method: "PUT", json: { thingiverse_token: token } }), "Saved").then(() => setToken(null))}>
            Save
          </button>
          <span className="faint" style={{ fontSize: 12 }}>
            Printables works without a token. MakerWorld is best effort.
          </span>
        </div>
      </section>
    </div>
  );
}
