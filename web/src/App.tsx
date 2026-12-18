import { SpoolLibrary } from "./components/Spools";
import { Suspense, createContext, lazy, useContext, useEffect, useState } from "react";
import { PrintersPage } from "./components/Printing";
import { NavLink, Navigate, Route, Routes, useLocation, useNavigate, useSearchParams } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, ROOT, type StorageStatus, type UpdateStatus, type User } from "./api";
import { Icon, ToastProvider } from "./components/ui";
import { OrcaPage, useInOrca, useOrca, usePluginUpdate } from "./components/Orca";
import Library from "./pages/Library";
import ModelPage from "./pages/ModelPage";
import Upload, { setPendingDrop } from "./pages/Upload";
import Settings from "./pages/Settings";
import Login from "./pages/Login";
import { collectDropped } from "./pages/drop";

// Loaded only when opened, since it brings the 3D editing code with it.
const PreparePage = lazy(() => import("./pages/Prepare"));

const UserCtx = createContext<User | null>(null);
export const useUser = () => useContext(UserCtx)!;

// Kept outside the component so the preset is the same object on every render.
const UPLOADS = { uploads: "true" };

export default function App() {
  const qc = useQueryClient();
  const status = useQuery({ queryKey: ["auth-status"], queryFn: () => api<{ needs_setup: boolean }>("/auth/status") });
  const me = useQuery({
    queryKey: ["me"],
    queryFn: () => api<User>("/auth/me"),
    retry: false,
    enabled: status.data?.needs_setup === false,
  });

  useEffect(() => {
    const onUnauth = () => qc.setQueryData(["me"], null);
    window.addEventListener("vault:unauthorised", onUnauth);
    return () => window.removeEventListener("vault:unauthorised", onUnauth);
  }, [qc]);

  if (status.isLoading || (status.data && !status.data.needs_setup && me.isLoading)) return null;
  if (status.error) return <div className="auth-wrap"><div className="error-box">Cannot reach the 3DVault server.</div></div>;
  if (status.data?.needs_setup || !me.data)
    return (
      <ToastProvider>
        <Login setup={!!status.data?.needs_setup} />
      </ToastProvider>
    );

  return (
    <UserCtx.Provider value={me.data}>
      <ToastProvider>
        <Routes>
          <Route path="/models/:id/prepare" element={<Suspense fallback={null}><PreparePage /></Suspense>} />
          <Route path="*" element={<Shell />} />
        </Routes>
      </ToastProvider>
    </UserCtx.Provider>
  );
}

function Shell() {
  const user = useUser();
  const qc = useQueryClient();
  const navigate = useNavigate();
  const location = useLocation();
  const [params, setParams] = useSearchParams();
  const [dragging, setDragging] = useState(false);
  const stats = useQuery({
    queryKey: ["stats"],
    queryFn: () => api<{ models: number; untriaged: number; trash: number; uploads?: number }>("/stats"),
    refetchInterval: 30_000,
  });
  const [search, setSearch] = useState(params.get("q") ?? "");

  useEffect(() => setSearch(params.get("q") ?? ""), [params]);

  // Drop files anywhere in the app to start an upload.
  useEffect(() => {
    let depth = 0;
    const hasFiles = (e: DragEvent) => e.dataTransfer?.types.includes("Files");
    const enter = (e: DragEvent) => {
      if (!hasFiles(e) || location.pathname === "/upload") return;
      depth++;
      setDragging(true);
    };
    const leave = () => {
      depth = Math.max(0, depth - 1);
      if (!depth) setDragging(false);
    };
    const over = (e: DragEvent) => hasFiles(e) && e.preventDefault();
    const drop = async (e: DragEvent) => {
      if (!hasFiles(e) || location.pathname === "/upload") return;
      e.preventDefault();
      depth = 0;
      setDragging(false);
      setPendingDrop(await collectDropped(e.dataTransfer!));
      navigate("/upload");
    };
    window.addEventListener("dragenter", enter);
    window.addEventListener("dragleave", leave);
    window.addEventListener("dragover", over);
    window.addEventListener("drop", drop);
    return () => {
      window.removeEventListener("dragenter", enter);
      window.removeEventListener("dragleave", leave);
      window.removeEventListener("dragover", over);
      window.removeEventListener("drop", drop);
    };
  }, [location.pathname, navigate]);

  const submitSearch = (q: string) => {
    if (!["/", "/untriaged", "/uploads"].includes(location.pathname)) {
      navigate(q ? `/?q=${encodeURIComponent(q)}` : "/");
      return;
    }
    const next = new URLSearchParams(params);
    if (q) next.set("q", q);
    else next.delete("q");
    setParams(next, { replace: true });
  };

  // Checked every 20 seconds, so the banner comes and goes as the library's drive is unplugged
  // and plugged back in.
  const storage = useQuery({ queryKey: ["storage"], queryFn: () => api<StorageStatus>("/storage"), refetchInterval: 20000 });
  const storageNote = !storage.data
    ? null
    : !storage.data.online
      ? `The library drive \u201c${storage.data.label}\u201d isn't connected. Models can be browsed, but files can't be opened, uploaded or printed until it's plugged back in.`
      : storage.data.moving
        ? "The library is being moved to another drive. Uploads and changes wait until it's done."
        : null;

  // Admins hear about a new release once per version, like the Android app's notice.
  const updates = useQuery({
    queryKey: ["updates"],
    queryFn: () => api<UpdateStatus>("/updates"),
    enabled: user.role === "admin",
    refetchInterval: 6 * 3600 * 1000,
  });
  const [dismissed, setDismissed] = useState(() => localStorage.getItem("update-dismissed") || "");
  const updateNote =
    updates.data?.available && updates.data.latest && updates.data.latest !== dismissed ? updates.data : null;

  const logout = async () => {
    await api("/auth/logout", { method: "POST" });
    qc.setQueryData(["me"], null);
  };

  const inOrca = useInOrca();
  const orca = useOrca();
  const pluginUpdate = usePluginUpdate(orca);
  return (
    <div className={storageNote || updateNote ? "shell with-banner" : "shell"}>
      <header className="topbar">
        <NavLink to="/" className="brand">
          <img src={`${ROOT}/favicon.svg`} alt="" />
          <span className="brand-name">3DVault</span>
        </NavLink>
        <div className="search">
          <Icon name="search" />
          <input
            placeholder="Search models, tags, files…"
            value={search}
            onChange={(e) => {
              setSearch(e.target.value);
              submitSearch(e.target.value);
            }}
            onKeyDown={(e) => e.key === "Escape" && (setSearch(""), submitSearch(""))}
          />
        </div>
        <nav className="tabbar">
          <NavLink to="/" end>
            <Icon name="grid" />
            <span className="label">Library</span>
          </NavLink>
          <NavLink to="/untriaged">
            <Icon name="inbox" />
            <span className="label">Untriaged</span>
            {!!stats.data?.untriaged && <span className="badge">{stats.data.untriaged}</span>}
          </NavLink>
          <NavLink to="/printers">
            <Icon name="printer" />
            <span className="label">Printers</span>
          </NavLink>
          <NavLink to="/spools" title="The spools you have, what's left on each and what they cost">
            <Icon name="cube" />
            <span className="label">Spools</span>
          </NavLink>
          <NavLink to="/uploads" title="Prints sent to a printer from a slicer or the apps, kept apart from the library">
            <Icon name="folder" />
            <span className="label" data-short="Prints">Print Uploads</span>
          </NavLink>
          <NavLink to="/upload">
            <Icon name="upload" />
            <span className="label">Upload</span>
          </NavLink>
          {inOrca && (
            <NavLink to="/orca" title="The last slice's filament, preset sharing and loaded spools">
              <Icon name="link" />
              <span className="label">OrcaSlicer</span>
              {(orca.rows?.some((r) => r.state === "short") || !!pluginUpdate) && <span className="badge">!</span>}
            </NavLink>
          )}
          <NavLink to="/settings">
            <Icon name="settings" />
            <span className="label">Settings</span>
          </NavLink>
        </nav>
        <span className="spacer" />
        <span className="dim ellipsis only-desktop" title={user.username}>
          {user.display_name}
        </span>
        <button className="ghost icon" onClick={logout} title="Sign out">
          <Icon name="logout" />
        </button>
      </header>
      {storageNote ? (
        <div className="storage-banner" role="status">
          <Icon name="warning" /> <span>{storageNote}</span>
        </div>
      ) : (
        updateNote && (
          <div className="storage-banner update-banner" role="status">
            <Icon name="download" />
            <span>
              3DVault {updateNote.latest} is available (this server runs {updateNote.current}).{" "}
              <NavLink to="/settings?tab=System" className="link">
                How to update
              </NavLink>
            </span>
            <span className="spacer" />
            <button
              className="ghost small"
              onClick={() => {
                localStorage.setItem("update-dismissed", updateNote.latest || "");
                setDismissed(updateNote.latest || "");
              }}
            >
              Dismiss
            </button>
          </div>
        )
      )}
      <div className="main">
        <Routes>
          <Route path="/" element={<Library />} />
          <Route path="/untriaged" element={<Library preset={{ untriaged: "true" }} title="Untriaged" />} />
          <Route path="/trash" element={<Library preset={{ trashed: "true" }} title="Trash" />} />
          <Route path="/uploads" element={<Library preset={UPLOADS} title="Print Uploads" />} />
          <Route path="/spools" element={<div className="page narrow"><SpoolLibrary /></div>} />
          <Route path="/models/:id" element={<ModelPage />} />
          <Route path="/upload" element={<Upload />} />
          <Route path="/printers" element={<PrintersPage />} />
          <Route path="/settings/*" element={<Settings />} />
          <Route path="/orca" element={<OrcaPage />} />
          <Route path="*" element={<Navigate to="/" />} />
        </Routes>
      </div>
      {dragging && <div className="global-drop">Drop to upload</div>}
    </div>
  );
}
