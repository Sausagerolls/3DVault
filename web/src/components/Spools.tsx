import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, type AmsBay, type Machine, type Spool } from "../api";
import { useUser } from "../App";
import { Modal, useToast } from "./ui";

export const MATERIALS = ["PLA", "PLA+", "PETG", "ABS", "ASA", "TPU", "PA", "PC", "PVA", "HIPS"];

/** An amount of money in the server's currency, such as "£1.24". */
export function money(value: number | null | undefined, currency = "GBP") {
  if (value == null) return null;
  try {
    return new Intl.NumberFormat(undefined, { style: "currency", currency, minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(value);
  } catch {
    return `${value.toFixed(2)} ${currency}`;
  }
}

export function spoolTitle(s: Spool) {
  return s.nickname || [s.brand, s.name || s.material].filter(Boolean).join(" ");
}

/** "Slot 2" in the first AMS, "AMS 2 · Slot 1" in others. */
export function slotLabel(slot: number) {
  return slot < 4 ? `Slot ${(slot % 4) + 1}` : `AMS ${Math.floor(slot / 4) + 1} · Slot ${(slot % 4) + 1}`;
}

/** Where a spool is loaded, such as "A1 · Slot 2". */
export function whereLoaded(s: Spool) {
  if (!s.machine_name) return "";
  return s.slot != null ? `${s.machine_name} · ${slotLabel(s.slot)}` : s.machine_name;
}

export function Swatch({ colour, size = 14 }: { colour: string; size?: number }) {
  return (
    <span
      aria-hidden
      style={{
        display: "inline-block", width: size, height: size, borderRadius: "50%", flex: "none",
        background: colour || "var(--text-faint)", border: "1px solid rgba(127,127,127,.4)",
      }}
    />
  );
}

function LeftBar({ s }: { s: Spool }) {
  const pct = s.weight_g ? Math.max(0, Math.min(100, (s.left_g / s.weight_g) * 100)) : 0;
  return (
    <div title={`${Math.round(s.left_g)} g of ${Math.round(s.weight_g)} g left`} style={{ height: 6, borderRadius: 3, background: "var(--border, rgba(127,127,127,.25))", overflow: "hidden", minWidth: 60 }}>
      <div style={{ width: `${pct}%`, height: "100%", background: pct < 10 ? "#d9822b" : s.colour || "var(--accent)" }} />
    </div>
  );
}

const useSpools = (finished = false) =>
  useQuery({ queryKey: ["spools", finished], queryFn: () => api<Spool[]>(`/spools${finished ? "?finished=true" : ""}`) });

/** The spools loaded on a printer, on its card: one per AMS slot, and the printer's own holder. */
export function LoadedSpool({ m }: { m: Machine }) {
  const bays = m.ams_slots ?? [];
  return (
    <div className="col" style={{ gap: 6 }}>
      {!!bays.length && <span className="dim" style={{ fontSize: 12, fontWeight: 600 }}>AMS</span>}
      {bays.map((b) => <SpoolSlot key={b.slot} m={m} bay={b} />)}
      <SpoolSlot m={m} bay={null} />
      {!!m.queue_warnings && (
        <span style={{ color: "#d9822b", fontSize: 12 }}>
          {m.queue_warnings} waiting {m.queue_warnings === 1 ? "print needs" : "prints need"} a look
        </span>
      )}
    </div>
  );
}

/** One place for a spool on a printer, an AMS slot or the printer's own holder (bay null). */
function SpoolSlot({ m, bay }: { m: Machine; bay: AmsBay | null }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [choosing, setChoosing] = useState(false);
  const [adding, setAdding] = useState(false);
  const spools = useSpools();
  const s = bay ? bay.spool : m.spool ?? null;
  const hasAms = !!m.ams_slots?.length;
  const refresh = () => {
    qc.invalidateQueries({ queryKey: ["machines"] });
    qc.invalidateQueries({ queryKey: ["spools"] });
    qc.invalidateQueries({ queryKey: ["jobs"] });
  };
  const load = async (id: number | null) => {
    try {
      const q = bay ? `?slot=${bay.slot}` : "";
      await api(`/machines/${m.id}/spool${id == null ? q : ""}`, id == null ? { method: "DELETE" } : { method: "PUT", json: { spool_id: id, slot: bay?.slot ?? null } });
      refresh();
      setChoosing(false);
    } catch (e) {
      toast((e as Error).message, true);
    }
  };
  const label = bay ? slotLabel(bay.slot) : hasAms ? "External" : "";
  return (
    <>
      <div className="row" style={{ gap: 8 }}>
        <span className="grow col" style={{ gap: 4, minWidth: 0 }}>
          <span className="row" style={{ gap: 6 }}>
            <span style={{ opacity: s || bay?.type ? 1 : 0.3, display: "flex" }}><Swatch colour={s?.colour || bay?.color || ""} size={bay ? 12 : 14} /></span>
            {label && <span className="dim" style={{ whiteSpace: "nowrap" }}>{label}</span>}
            {bay?.active && <span title="Feeding now" style={{ color: "var(--accent)", fontSize: 11 }}>▶</span>}
            {s ? (
              <>
                <span className="ellipsis">{spoolTitle(s)}</span>
                <span className="dim" style={{ fontSize: 12, whiteSpace: "nowrap" }}>
                  {s.material} · {Math.round(s.left_g)} g left{s.cost_per_kg ? ` · ${money(s.cost_per_kg, s.currency)}/kg` : ""}
                </span>
              </>
            ) : bay?.type ? (
              <>
                <span className="ellipsis">{bay.type}</span>
                <span className="dim" style={{ fontSize: 12, whiteSpace: "nowrap" }}>not from the library{bay.remaining != null ? ` · about ${bay.remaining}% left` : ""}</span>
              </>
            ) : (
              <span className="dim">{bay ? "Empty" : "No spool loaded"}</span>
            )}
          </span>
          {s && <LeftBar s={s} />}
          {bay?.warning && <span style={{ color: "#d9822b", fontSize: 12 }}>{bay.warning}</span>}
        </span>
        <button className="small" onClick={() => setChoosing(!choosing)} title="Choose the spool loaded here from the spool library">
          {s ? "Change" : "Load…"}
        </button>
      </div>
      {choosing && (
        <div className="col" style={{ gap: 4, padding: 8, borderRadius: 8, background: "var(--panel-2, rgba(127,127,127,.08))" }}>
          {spools.data?.length ? (
            spools.data.map((x) => (
              <button key={x.id} className="small ghost row" style={{ gap: 8, justifyContent: "flex-start", textAlign: "left" }} disabled={x.id === s?.id} onClick={() => load(x.id)}>
                <Swatch colour={x.colour} />
                <span className="grow ellipsis">{spoolTitle(x)} · {x.material} {x.diameter} mm</span>
                <span className="dim" style={{ fontSize: 12 }}>
                  {Math.round(x.left_g)} g{x.machine_name ? ` · in ${whereLoaded(x)}` : ""}
                </span>
              </button>
            ))
          ) : (
            <span className="dim">The spool library is empty.</span>
          )}
          <div className="row" style={{ gap: 6, marginTop: 4 }}>
            <button className="small primary" onClick={() => setAdding(true)}>New spool…</button>
            {s && <button className="small" onClick={() => load(null)}>Unload</button>}
            <button className="small ghost" onClick={() => setChoosing(false)}>Cancel</button>
          </div>
        </div>
      )}
      {adding && (
        <SpoolEditor
          onClose={() => setAdding(false)}
          onSaved={(x) => {
            setAdding(false);
            load(x.id);
          }}
        />
      )}
    </>
  );
}

type Draft = {
  brand: string; material: string; name: string; nickname: string; colour: string; diameter: number;
  weight_g: string; left_g: string; empty_weight_g: string; price: string; notes: string;
};

const draftOf = (s?: Spool, copy = false): Draft => ({
  brand: s?.brand ?? "",
  material: s?.material ?? "PLA",
  name: s?.name ?? "",
  nickname: copy ? "" : s?.nickname ?? "",
  colour: s?.colour ?? "",
  diameter: s?.diameter ?? 1.75,
  weight_g: String(s?.weight_g ?? 1000),
  left_g: s && !copy ? String(Math.round(s.left_g * 10) / 10) : "",
  empty_weight_g: s?.empty_weight_g ? String(s.empty_weight_g) : "",
  price: s?.price ? String(s.price) : "",
  notes: copy ? "" : s?.notes ?? "",
});

/** Add a spool to the library, or edit one. copy starts a new spool from an existing one. */
export function SpoolEditor({ spool, copy, onClose, onSaved }: { spool?: Spool; copy?: boolean; onClose: () => void; onSaved?: (s: Spool) => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const brands = useSpools(true);
  const editing = !!spool && !copy;
  const [d, setD] = useState<Draft>(() => draftOf(spool, copy));
  const [weighed, setWeighed] = useState("");
  const set = (k: keyof Draft, v: string | number) => setD((x) => ({ ...x, [k]: v }));
  const save = async () => {
    const body = {
      brand: d.brand, material: d.material, name: d.name, nickname: d.nickname, colour: d.colour, diameter: d.diameter,
      weight_g: Number(d.weight_g), empty_weight_g: Number(d.empty_weight_g || 0), price: Number(d.price || 0), notes: d.notes,
      ...(d.left_g !== "" ? { left_g: Number(d.left_g) } : {}),
    };
    try {
      const out = await api<Spool>(editing ? `/spools/${spool!.id}` : "/spools", { method: editing ? "PATCH" : "POST", json: body });
      qc.invalidateQueries({ queryKey: ["spools"] });
      qc.invalidateQueries({ queryKey: ["machines"] });
      qc.invalidateQueries({ queryKey: ["jobs"] });
      (onSaved ?? onClose)(out);
    } catch (e) {
      toast((e as Error).message, true);
    }
  };
  const knownBrands = [...new Set((brands.data ?? []).map((s) => s.brand).filter(Boolean))].sort();
  return (
    <Modal onClose={onClose}>
      <h2 style={{ marginTop: 0 }}>{editing ? "Edit spool" : "New spool"}</h2>
      <div className="col" style={{ gap: 10 }}>
        <label className="col">
          <span className="dim">Manufacturer</span>
          <input list="spool-brands" value={d.brand} onChange={(e) => set("brand", e.target.value)} placeholder="Bambu Lab, Polymaker, eSun…" />
          <datalist id="spool-brands">{knownBrands.map((b) => <option key={b} value={b} />)}</datalist>
        </label>
        <div className="row" style={{ gap: 10 }}>
          <label className="col grow">
            <span className="dim">Material</span>
            <input list="spool-materials" value={d.material} onChange={(e) => set("material", e.target.value)} />
            <datalist id="spool-materials">{MATERIALS.map((x) => <option key={x} value={x} />)}</datalist>
          </label>
          <label className="col">
            <span className="dim">Diameter</span>
            <select value={d.diameter} onChange={(e) => set("diameter", Number(e.target.value))}>
              <option value={1.75}>1.75 mm</option>
              <option value={2.85}>2.85 mm</option>
            </select>
          </label>
        </div>
        <label className="col">
          <span className="dim">Nickname</span>
          <input value={d.nickname} onChange={(e) => set("nickname", e.target.value)} placeholder="Optional: Red #2, Spool A…" maxLength={64} />
          <span className="faint" style={{ fontSize: 12 }}>Shown instead of the maker and colour, to tell apart spools that are otherwise alike.</span>
        </label>
        <div className="row" style={{ gap: 10, alignItems: "flex-end" }}>
          <label className="col grow">
            <span className="dim">Name or colour</span>
            <input value={d.name} onChange={(e) => set("name", e.target.value)} placeholder="Basic Blue, Galaxy Black…" />
          </label>
          <label className="col">
            <span className="dim">Colour</span>
            <input type="color" value={d.colour || "#888888"} onChange={(e) => set("colour", e.target.value)} style={{ width: 48, height: 32, padding: 2 }} />
          </label>
        </div>
        <div className="row" style={{ gap: 10 }}>
          <label className="col grow">
            <span className="dim">Filament on a full spool (g)</span>
            <input type="number" min={1} value={d.weight_g} onChange={(e) => set("weight_g", e.target.value)} />
          </label>
          <label className="col grow">
            <span className="dim">Price paid</span>
            <input type="number" min={0} step="0.01" value={d.price} onChange={(e) => set("price", e.target.value)} placeholder="0.00" />
          </label>
        </div>
        <div className="row" style={{ gap: 10 }}>
          <label className="col grow">
            <span className="dim">Filament left (g)</span>
            <input type="number" min={0} value={d.left_g} onChange={(e) => set("left_g", e.target.value)} placeholder={editing ? "" : "Full"} />
          </label>
          <label className="col grow">
            <span className="dim">Empty spool weight (g)</span>
            <input type="number" min={0} value={d.empty_weight_g} onChange={(e) => set("empty_weight_g", e.target.value)} placeholder="For weighing" />
          </label>
        </div>
        {Number(d.empty_weight_g) > 0 && (
          <div className="row" style={{ gap: 6 }}>
            <span className="dim">Weighed it?</span>
            <input type="number" min={0} value={weighed} onChange={(e) => setWeighed(e.target.value)} placeholder="Spool on the scale (g)" style={{ width: 170 }} />
            <button
              className="small"
              disabled={!weighed}
              onClick={() => set("left_g", String(Math.max(0, Math.min(Number(d.weight_g), Number(weighed) - Number(d.empty_weight_g)))))}
            >
              Use
            </button>
          </div>
        )}
        <label className="col">
          <span className="dim">Notes</span>
          <input value={d.notes} onChange={(e) => set("notes", e.target.value)} placeholder="Where it's from, print settings…" />
        </label>
        <div className="row" style={{ gap: 8, justifyContent: "flex-end" }}>
          <button className="ghost" onClick={() => onClose()}>Cancel</button>
          <button className="primary" onClick={save}>{editing ? "Save" : "Add spool"}</button>
        </div>
      </div>
    </Modal>
  );
}

/** Every spool, with what's left, what it cost and what it's been used for. */
export function SpoolLibrary() {
  const qc = useQueryClient();
  const toast = useToast();
  const user = useUser();
  const [showFinished, setShowFinished] = useState(false);
  const spools = useSpools(showFinished);
  const settings = useQuery({ queryKey: ["spool-settings"], queryFn: () => api<{ currency: string }>("/spool-settings") });
  const [editing, setEditing] = useState<{ spool?: Spool; copy?: boolean } | null>(null);
  const run = async (op: () => Promise<unknown>) => {
    try {
      await op();
      qc.invalidateQueries({ queryKey: ["spools"] });
      qc.invalidateQueries({ queryKey: ["machines"] });
    } catch (e) {
      toast((e as Error).message, true);
    }
  };
  const finish = (s: Spool, finished: boolean) =>
    run(() => api(`/spools/${s.id}`, { method: "PATCH", json: { ...s, finished } }));
  const setCurrency = () => {
    const code = window.prompt("Currency for spool prices, as a three-letter code (GBP, EUR, USD…)", settings.data?.currency ?? "GBP");
    if (code) run(() => api("/spool-settings", { method: "PUT", json: { currency: code } }).then(() => qc.invalidateQueries({ queryKey: ["spool-settings"] })));
  };
  return (
    <section className="panel col" style={{ gap: 10 }} id="spools">
      <div className="row" style={{ gap: 8 }}>
        <h2 className="grow" style={{ margin: 0 }}>Spool library</h2>
        <label className="row dim" style={{ gap: 4, fontSize: 13 }}>
          <input type="checkbox" checked={showFinished} onChange={(e) => setShowFinished(e.target.checked)} /> Show used up
        </label>
        {user.role === "admin" && (
          <button className="small ghost" onClick={setCurrency} title="Currency for spool prices">{settings.data?.currency ?? "GBP"}</button>
        )}
        <button className="small primary" onClick={() => setEditing({})}>New spool…</button>
      </div>
      {spools.data && !spools.data.length && <p className="dim" style={{ margin: 0 }}>No spools yet. Add the spools you have, then load one on a printer from its card.</p>}
      {!!spools.data?.length && (
        <table className="list">
          <tbody>
            {spools.data.map((s) => (
              <tr key={s.id} style={{ opacity: s.finished_at ? 0.55 : 1 }}>
                <td style={{ width: 1 }}><Swatch colour={s.colour} size={18} /></td>
                <td className="ellipsis">
                  <div>{spoolTitle(s)}</div>
                  <div className="dim" style={{ fontSize: 12 }}>
                    {s.nickname ? `${[s.brand, s.name].filter(Boolean).join(" ")} · ` : ""}{s.material} · {s.diameter} mm{s.machine_name ? ` · in ${whereLoaded(s)}` : ""}{s.finished_at ? " · used up" : ""}
                  </div>
                </td>
                <td style={{ width: 150 }}>
                  <div style={{ fontSize: 12, marginBottom: 3 }}>{Math.round(s.left_g)} g of {Math.round(s.weight_g)} g</div>
                  <LeftBar s={s} />
                </td>
                <td className="dim" style={{ fontSize: 12, whiteSpace: "nowrap" }}>
                  {s.price ? <div>{money(s.price, s.currency)} · {money(s.cost_per_kg, s.currency)}/kg</div> : <div>No price</div>}
                  <div>{s.prints} {s.prints === 1 ? "print" : "prints"}{s.spent ? ` · ${money(s.spent, s.currency)} used` : ""}</div>
                </td>
                <td style={{ textAlign: "right", whiteSpace: "nowrap" }}>
                  <button className="small" onClick={() => setEditing({ spool: s })}>Edit</button>{" "}
                  <button className="small" onClick={() => setEditing({ spool: s, copy: true })} title="Add another spool like this one">Duplicate</button>{" "}
                  {s.finished_at ? (
                    <button className="small" onClick={() => finish(s, false)}>Restore</button>
                  ) : (
                    <button className="small" onClick={() => finish(s, true)} title="Used up or put away: hide it from the list, keeping its history">Used up</button>
                  )}{" "}
                  <button
                    className="small danger"
                    onClick={() => window.confirm(`Delete ${spoolTitle(s)}? Prints keep the filament and cost they recorded.`) && run(() => api(`/spools/${s.id}`, { method: "DELETE" }))}
                  >
                    Delete
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {editing && <SpoolEditor spool={editing.spool} copy={editing.copy} onClose={() => setEditing(null)} />}
    </section>
  );
}
