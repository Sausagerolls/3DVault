export type User = { id: number; username: string; display_name: string; role: "admin" | "member" };
export type MyState = { favourite: boolean; rating: number | null; status: Status | null };
export type Status = "to_print" | "printed" | "failed" | "needs_remix";
export type FlagKind = "broken_mesh" | "missing_parts" | "bad_scale" | "other";

export type ModelSummary = {
  id: number;
  slug: string;
  name: string;
  category_id: number | null;
  tags: string[];
  cover_file_id: number | null;
  cover_has_preview: boolean;
  preview_file_id: number | null;
  untriaged: boolean;
  /** Sent to a printer from a slicer or the apps: kept in Print Uploads, not the library. */
  print_upload?: boolean;
  size_x: number | null;
  size_y: number | null;
  size_z: number | null;
  part_count: number;
  tri_count: number;
  flag_count: number;
  created_at: string;
  updated_at: string;
  deleted_at: string | null;
  me: MyState;
  processing: boolean;
};

export type VaultFile = {
  id: number;
  rel_path: string;
  kind: "mesh" | "cad" | "gcode" | "project" | "image" | "photo" | "doc" | "other";
  ext: string;
  size: number;
  sha256: string;
  size_x: number | null;
  size_y: number | null;
  size_z: number | null;
  tri_count: number | null;
  meta: Record<string, string | boolean>;
  has_thumb: boolean;
  has_preview: boolean;
  status: "pending" | "ready" | "error";
  error: string;
  created_at: string;
};

export type Flag = { id: number; kind: FlagKind; note: string; user_id: number | null; resolved: boolean; created_at: string };

export type ModelDetail = ModelSummary & {
  description: string;
  source_url: string;
  author: string;
  license: string;
  print_notes: string;
  printer_ids: number[];
  uploader: User | null;
  category_path: string[];
  files: VaultFile[];
  flags: Flag[];
  collection_ids: number[];
};

export type Page<T> = { items: T[]; total: number; page: number; page_size: number };
export type Category = { id: number; name: string; parent_id: number | null; count: number };
export type Tag = { id: number; name: string; count: number | null };
export type MachineKind = { kind: string; label: string; formats: string[]; has_camera: boolean; fields: { key: string; label: string; secret: boolean }[] };
export type PrinterStatus = {
  state: "offline" | "idle" | "preparing" | "printing" | "paused" | "finished" | "failed";
  progress: number;
  layer: number | null;
  total_layers: number | null;
  remaining_s: number | null;
  file: string;
  nozzle: { temp: number | null; target: number | null };
  bed: { temp: number | null; target: number | null };
  ams: { unit: number; slot: number; type: string; color: string; remaining: number | null }[];
  message: string;
  alerts?: PrinterAlert[];
  /** The printer's light, or null when it has none 3DVault can switch. */
  light?: boolean | null;
  /** Print speed level: 1 silent, 2 standard, 3 sport, 4 ludicrous. Null when it can't be set. */
  speed?: number | null;
};
/** An error or warning from the printer. text is "" when its meaning isn't known. */
export type PrinterAlert = { code: string; text: string; url: string; severity: "error" | "warning" | "info" };
export type PrintJob = {
  id: number;
  machine_id: number;
  machine_name: string;
  model_id: number | null;
  model_name: string;
  file_id: number | null;
  file_name: string;
  plate: number;
  user: string | null;
  external?: boolean;
  state: "queued" | "uploading" | "printing" | "paused" | "finished" | "failed" | "cancelled";
  progress: number;
  layer: number | null;
  total_layers: number | null;
  remaining_s: number | null;
  /** The slicer's estimate of how long the print takes, when the file says. */
  estimate_s?: number | null;
  /** Where estimate_s came from: the slicer, the file name, or a guess from past prints. */
  estimate_source?: "slicer" | "file name" | "guess" | "";
  /** Filament a print should use (waiting or printing) or used (ended), in grams, and its cost. */
  filament_g?: number | null;
  cost?: number | null;
  currency?: string;
  /** Why a waiting print may not work with the loaded spool. */
  warning?: string;
  error: string;
  /** Help page for the printer error code in error, when it names one. */
  error_url?: string;
  created_at: string;
  finished_at: string | null;
};
export type Machine = {
  id: number;
  name: string;
  kind: string;
  host: string;
  serial: string;
  has_secret: boolean;
  printer_id: number | null;
  bed: { x: number; y: number; z: number } | null;
  enabled: boolean;
  needs_clear: boolean;
  slicer_printer: string;
  installed_filament: string;
  installed_colour: string;
  /** Plate cycler settings. Older servers leave them out. */
  plate_cycler?: boolean;
  cycler_gcode?: string;
  cycler_cool_minutes?: number;
  cycler_plates?: number;
  cycler_left?: number;
  swap_pending?: boolean;
  night_mode?: boolean;
  night_start?: string;
  night_end?: string;
  night_tz?: string;
  /** Night mode is slowing the print down now. */
  night_now?: boolean;
  has_camera: boolean;
  /** Network cameras added to the printer. Older servers leave it out. */
  cameras?: MachineCamera[];
  formats: string[];
  status: PrinterStatus;
  active_job: PrintJob | null;
  queued: number;
  /** Slicer estimates of the waiting prints added up, and how many had none. Older servers leave them out. */
  queue_s?: number;
  queue_unknown?: number;
  /** The spool loaded from the spool library, if any. Older servers leave it out. */
  spool?: Spool | null;
  currency?: string;
  /** Filament and cost the waiting prints need from the loaded spool. */
  queue_g?: number;
  queue_cost?: number | null;
  /** Waiting prints that may not fit on the spool or were sliced for another material. */
  queue_warnings?: number;
  /** The next print, when the loaded spool hasn't enough filament for it. Only set between prints. */
  next_short?: { job_id: number; name: string; needs_g: number; left_g: number; slot?: number | null; spool?: string; spool_id?: number } | null;
  /** AMS slots with the spool loaded in each. */
  ams_slots?: AmsBay[];
  /** Home Assistant switches attached to the printer. Older servers leave it out. */
  switches?: HomeSwitch[];
  power_off_after?: boolean;
};
/** A Home Assistant switch, light, fan or toggle attached to a printer. */
export type HomeSwitch = {
  id: number;
  entity_id: string;
  name: string;
  role: "power" | "light" | "fan" | "other";
  auto_off: boolean;
  auto_off_minutes: number;
  /** When auto-off is due, after a print ended. */
  off_at: string | null;
  /** null when the state isn't known. */
  on: boolean | null;
  error: string;
};
/** A spool in the spool library. */
export type Spool = {
  id: number;
  brand: string;
  material: string;
  name: string;
  colour: string;
  diameter: number;
  weight_g: number;
  left_g: number;
  empty_weight_g: number;
  price: number;
  cost_per_kg: number | null;
  currency: string;
  notes: string;
  created_at: string;
  finished_at: string | null;
  machine_id: number | null;
  machine_name: string | null;
  /** The AMS slot it's loaded in, or null for the printer's own holder. */
  slot?: number | null;
  nickname?: string;
  prints: number;
  spent: number;
};
/** One AMS slot: what the printer reports in it and the spool from the library loaded there. */
export type AmsBay = {
  slot: number; unit: number; index: number; type: string; color: string; remaining: number | null;
  active: boolean; spool: Spool | null; warning: string;
};
export type MachineCamera = { id: number; name: string; fps: number; height: number };
/** A USB camera plugged into the machine the server runs on. */
export type CameraDevice = { path: string; name: string; driver: string; bus: string; mjpeg: boolean };
/** A network camera's settings, as admins edit them. */
export type CameraConfig = MachineCamera & { machine_id: number; url: string; username: string; has_password: boolean; enabled: boolean };
export type SlicedPlate = { index: number; time_s: number | null; weight_g: number | null; filaments: { id: number; type: string; color: string; used_g: number }[] };
export type PrintInfo = {
  file_id: number;
  format: string | null;
  sliceable: boolean;
  plates: SlicedPlate[];
  print_time: string | null;
  filament_g: string | null;
  machines: { id: number; name: string; compatible: boolean }[];
};
export type SlicerProfile = { name: string; vendor: string; user: boolean; type: string };
export type SlicerOptions = {
  printer: string;
  volume: { x: number; y: number; z: number } | null;
  processes: SlicerProfile[];
  filaments: SlicerProfile[];
  bed_types: string[];
  default_process: string;
  default_filament: string;
  default_bed_type: string;
  defaults: { layer_height: number | null; sparse_infill_density: number | null; wall_loops: number | null; enable_support: boolean; support_type: string; brim_type: string; sparse_infill_pattern?: string; top_shell_layers?: number | null; bottom_shell_layers?: number | null; support_threshold_angle?: number | null; support_on_build_plate_only?: boolean };
};
export type ProcessOption = {
  key: string;
  label?: string;
  full_label?: string;
  tooltip?: string;
  unit?: string;
  type: "bool" | "int" | "float" | "percent" | "float_or_percent" | "enum" | "string";
  mode: "simple" | "advanced" | "develop";
  min?: number;
  max?: number;
  multiline?: boolean;
  choices?: { value: string; label: string }[];
};
export type ProcessSchema = {
  pages: { title: string; groups: { title: string; options: string[] }[] }[];
  options: Record<string, ProcessOption>;
};
export type SliceTask = { id: number; state: "queued" | "slicing" | "done" | "failed"; error: string; output_file_id: number | null; ahead?: number };
export type ToolpathSummary = { layers: number; z: number[]; bounds: [number, number, number, number] | null };
export type ToolpathLayer = { index: number; z: number; paths: { f: number; p: number[] }[] };
export type Printer = { id: number; name: string; x: number; y: number; z: number; builtin: boolean };
export type Collection = {
  id: number;
  name: string;
  kind: "manual" | "smart";
  query: Record<string, string | string[]>;
  shared: boolean;
  owner_id: number;
  count: number | null;
};
export type Rule = {
  id: number;
  name: string;
  field: "any" | "filename" | "name" | "source_url";
  pattern: string;
  add_tags: string[];
  category_id: number | null;
  enabled: boolean;
};
export type StagedFile = {
  id: string;
  path: string;
  size: number;
  sha256: string;
  kind: string;
  hint: string;
  dup_model_id: number | null;
};
export type Batch = { id: string; files: StagedFile[]; groups: { name: string; file_ids: string[] }[] };

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

/** Path prefix the app is served under. Empty normally; set by the server under Home Assistant ingress. */
export const ROOT: string = (window as unknown as { __VAULT_ROOT__?: string }).__VAULT_ROOT__ ?? "";
/** Address printers and slicers use to reach the server directly, bypassing ingress. */
export const directOrigin = (): string =>
  ROOT ? `${window.location.protocol}//${window.location.hostname}:${(window as unknown as { __VAULT_PORT__?: string }).__VAULT_PORT__ ?? "8000"}` : window.location.origin;
export const BASE = ROOT + "/api/v1";

/** GET /updates: admins get the whole answer, everyone else only `current`. */
export type UpdateStatus = {
  current: string;
  latest?: string;
  available?: boolean;
  notes?: string;
  url?: string;
  checked_at?: number | null;
  error?: string;
  enabled?: boolean;
  install?: "addon" | "docker";
};

export async function api<T = unknown>(path: string, init: RequestInit & { json?: unknown } = {}): Promise<T> {
  const { json, ...rest } = init;
  const headers = new Headers(rest.headers);
  if (json !== undefined) headers.set("content-type", "application/json");
  const res = await fetch(BASE + path, {
    credentials: "same-origin",
    ...rest,
    headers,
    body: json !== undefined ? JSON.stringify(json) : rest.body,
  });
  if (!res.ok) {
    let msg = res.statusText;
    try {
      const body = await res.json();
      msg = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
    } catch {
      /* not JSON */
    }
    if (res.status === 401 && !path.startsWith("/auth/")) window.dispatchEvent(new Event("vault:unauthorised"));
    throw new ApiError(res.status, msg);
  }
  if (res.status === 204) return undefined as T;
  return res.json();
}

/** Upload with progress. XHR because fetch has no upload progress events. */
export function uploadForm<T>(path: string, form: FormData, onProgress?: (fraction: number) => void): Promise<T> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", BASE + path);
    xhr.withCredentials = true;
    xhr.upload.onprogress = (e) => e.lengthComputable && onProgress?.(e.loaded / e.total);
    xhr.onload = () => {
      if (xhr.status >= 200 && xhr.status < 300) resolve(JSON.parse(xhr.responseText));
      else {
        let msg = xhr.statusText;
        try {
          msg = JSON.parse(xhr.responseText).detail;
        } catch {
          /* ignore */
        }
        reject(new ApiError(xhr.status, msg));
      }
    };
    xhr.onerror = () => reject(new ApiError(0, "Network error"));
    xhr.send(form);
  });
}

export const thumbUrl = (fileId: number) => `${BASE}/files/${fileId}/thumb?v=${fileId}.2`;
// Bump with the server's LOD_VERSION so browsers drop cached hover previews.
const LOD_VERSION = 2;
export const previewUrl = (fileId: number, lod = false) => `${BASE}/files/${fileId}/preview${lod ? `?lod=true&v=${LOD_VERSION}` : ""}`;
export const downloadUrl = (fileId: number) => `${BASE}/files/${fileId}/download`;
export const modelZipUrl = (modelId: number) => `${BASE}/models/${modelId}/download`;

type OrcaBridge = { postMessage: (d: unknown) => void; onMessage: (cb: (d: unknown) => void) => void };
/** The OrcaSlicer plugin's bridge, present when the web app is shown in the plugin's tab. */
export const orcaBridge = (): OrcaBridge | undefined => (window as unknown as { orca?: OrcaBridge }).orca;
/** Files OrcaSlicer can put on the plate. */
export const ORCA_OPENS = /\.(stl|3mf|obj|step|stp|amf|svg)$/i;

/** Open a library file in OrcaSlicer: it downloads a short-lived link to the file onto the plate. */
export async function openInOrca(fileId: number): Promise<void> {
  const { path } = await api<{ path: string }>(`/files/${fileId}/open-link`, { method: "POST" });
  const url = "orcaslicer://open?file=" + encodeURIComponent(directOrigin() + path);
  const bridge = orcaBridge();
  if (bridge) bridge.postMessage({ type: "open", url });
  else window.location.href = url;
}

export const STATUS_LABELS: Record<Status, string> = {
  to_print: "To print",
  printed: "Printed",
  failed: "Failed",
  needs_remix: "Needs remix",
};
export const FLAG_LABELS: Record<FlagKind, string> = {
  broken_mesh: "Broken mesh",
  missing_parts: "Missing parts",
  bad_scale: "Bad scale",
  other: "Other problem",
};

export function formatBytes(n: number): string {
  if (n < 1024) return `${n} B`;
  if (n < 1024 ** 2) return `${(n / 1024).toFixed(0)} KB`;
  if (n < 1024 ** 3) return `${(n / 1024 ** 2).toFixed(1)} MB`;
  return `${(n / 1024 ** 3).toFixed(2)} GB`;
}

export function formatDims(x: number | null, y: number | null, z: number | null): string {
  if (x == null || y == null || z == null) return "";
  return `${Math.round(x)} × ${Math.round(y)} × ${Math.round(z)} mm`;
}

/** Where the library is kept: the add-on's own folder or a plugged-in drive. See server/app/storage.py. */
export type StorageStatus = {
  available: boolean;
  on_drive: boolean;
  label: string;
  online: boolean;
  moving: boolean;
  // Admins only:
  library_folder?: string;
  free?: number | null;
  total?: number | null;
  old_copy_bytes?: number;
  move?: { target: string; label: string; phase: "starting" | "copying" | "checking" | "finishing" | "done" | "failed"; total_bytes: number; done_bytes: number; files: number; error: string } | null;
};

export type StorageDrive = { mount: string; label: string; fs: string; total: number; free: number; writable: boolean; current: boolean; note: string };
