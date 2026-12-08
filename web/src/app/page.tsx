"use client";
import { useEffect, useRef, useState } from "react";
import {
  Monitor,
  MessageSquare,
  GitPullRequest,
  ChartNoAxesColumn,
  Settings,
  Search,
  Plus,
  ArrowUp,
  PanelLeft,
  Server,
  Link2,
  Terminal,
  QrCode,
  X,
  LogIn,
  LogOut,
  Trash2,
} from "lucide-react";
import type { Session } from "@supabase/supabase-js";
import { getSupabase } from "@/lib/supabase";
import { config } from "@/lib/config";
import { approvePairing, listDevices, deleteDevice } from "@/lib/api";
import { DeviceSocket } from "@/lib/deviceSocket";
import type { Device } from "@/lib/types";

type View = "Workspace" | "Environments" | "Activity" | "Account";
const tabs = [
  { name: "Workspace", icon: MessageSquare },
  { name: "Environments", icon: GitPullRequest },
  { name: "Activity", icon: ChartNoAxesColumn },
  { name: "Account", icon: Settings },
] as const;
function pairingValue(value: string) {
  return value.match(/[#?&]pair=([a-z0-9-]+)/i)?.[1] ?? value.trim();
}
export default function Home() {
  const [view, go] = useState<View>("Workspace"),
    [session, auth] = useState<Session | null>(null),
    [devices, setDevices] = useState<Device[]>([]),
    [id, select] = useState(""),
    [map, setMap] = useState(false);
  const [pair, setPair] = useState(false),
    [scan, setScan] = useState(false),
    [code, setCode] = useState(""),
    [busy, setBusy] = useState(false),
    [error, fail] = useState(""),
    [filter, search] = useState(""),
    [prompt, write] = useState(""),
    [project, setProject] = useState("");
  const [logs, log] = useState<string[]>([]),
    [online, status] = useState(false),
    [side, sidebar] = useState(true);
  const socket = useRef<DeviceSocket | null>(null),
    video = useRef<HTMLVideoElement>(null),
    dialog = useRef<HTMLDialogElement>(null);
  const selected = devices.find((d) => d.id === id),
    matches = devices.filter((d) =>
      d.name.toLowerCase().includes(filter.toLowerCase()),
    );
  function report(e: unknown) {
    fail(e instanceof Error ? e.message : String(e));
  }
  function record(line: string) {
    const time = new Date().toLocaleTimeString();
    log((rows) => [...rows.slice(-499), time + "  " + line]);
  }
  useEffect(() => {
    const pending =
      new URLSearchParams(location.hash.slice(1)).get("pair") ||
      sessionStorage.getItem("pair");

    try {
      const { data } = getSupabase().auth.onAuthStateChange((event, s) => {
        auth(s);
        if (event === "INITIAL_SESSION" && pending) {
          setCode(pending);
          setPair(true);
        }
        if (!s) {
          setDevices([]);
          select("");
          log([]);
        }
      });
      return () => data.subscription.unsubscribe();
    } catch (e) {
      queueMicrotask(() => report(e));
    }
  }, []);
  useEffect(() => {
    let active = true;
    if (session) {
      listDevices()
        .then((rows) => {
          if (active) setDevices(rows);
        })
        .catch(report);
    }
    return () => {
      active = false;
    };
  }, [session]);
  useEffect(() => {
    if (!id || !session) return;
    const ws = new DeviceSocket({
      onOnline: (v) => {
        status(v);
        setDevices((rows) =>
          rows.map((d) => (d.id === id ? { ...d, online: v } : d)),
        );
        record(v ? "Your computer is online" : "Your computer went offline");
      },
      onState: (s) => {
        if (s !== "live") status(false);
        record(s);
      },
      onError: record,
      onMessage: (m) => record(String(m.text ?? m.error ?? m.status ?? m.type)),
    });
    socket.current = ws;
    ws.connect(id, session.access_token);
    return () => {
      ws.close();
      socket.current = null;
    };
  }, [id, session]);
  useEffect(() => {
    if (pair) dialog.current?.showModal();
    else dialog.current?.close();
  }, [pair]);
  useEffect(() => {
    if (!scan || !video.current) return;
    let active = true;
    let stop: (() => void) | undefined;
    const target = video.current;
    import("@zxing/browser")
      .then(async ({ BrowserQRCodeReader }) => {
        if (!active) return;
        const controls = await new BrowserQRCodeReader().decodeFromConstraints(
          { video: { facingMode: { ideal: "environment" } }, audio: false },
          target,
          (r) => {
            if (active && r) {
              const scanned = pairingValue(r.getText());
              if (!/^\d{6}$/.test(scanned)) return;
              setCode(scanned);
              fail("");
              setScan(false);
            }
          },
        );
        stop = () => controls.stop();
        if (!active) stop();
      })
      .catch((e) => {
        if (active) {
          report(e);
          setScan(false);
        }
      });
    return () => {
      active = false;
      stop?.();
    };
  }, [scan]);
  function close() {
    setPair(false);
    setScan(false);
    sessionStorage.removeItem("pair");
    if (location.hash.startsWith("#pair="))
      history.replaceState(null, "", location.pathname);
  }
  async function login() {
    try {
      if (pair) sessionStorage.setItem("pair", code);
      const { error } = await getSupabase().auth.signInWithOAuth({
        provider: "google",
        options: { redirectTo: location.origin },
      });
      if (error) throw error;
    } catch (e) {
      report(e);
    }
  }
  async function approve() {
    if (!session) return login();
    setBusy(true);
    try {
      const result = await approvePairing(pairingValue(code));
      close();
      setCode("");
      go("Environments");
      setDevices((rows) => [
        ...rows.filter((d) => d.id !== result.device_id),
        {
          id: result.device_id,
          name: result.name,
          online: false,
          last_seen_at: null,
        },
      ]);
      select(result.device_id);
    } catch (e) {
      report(e);
    } finally {
      setBusy(false);
    }
  }
  function choose(d: Device) {
    select(d.id);
    go("Workspace");
  }
  function find() {
    go("Environments");
    requestAnimationFrame(() => document.getElementById("find")?.focus());
  }
  const add = (
    <button
      className="add"
      onClick={() => {
        fail("");
        setPair(true);
      }}
    >
      <Plus size={16} /> Add environment
    </button>
  );
  const empty = (
    <section className="empty">
      <span className="tile">
        <Link2 />
      </span>
      <h2>No saved remote environments</h2>
      <p>Click “Add environment” to pair another computer with ScreenPilot.</p>
    </section>
  );
  return (
    <div className={"shell " + (side ? "" : "collapsed")}>
      <aside>
        <strong>
          <PanelLeft size={16} /> ScreenPilot
        </strong>
        <button onClick={find}>
          <Search />
          Search
        </button>
        <small>Connections</small>
        {tabs.map(({ name, icon: I }) => (
          <button
            className={view === name ? "chosen" : ""}
            key={name}
            onClick={() => go(name)}
          >
            <I />
            {name}
          </button>
        ))}
        <small>Environments</small>
        {devices.map((d) => (
          <button key={d.id} onClick={() => choose(d)}>
            <Monitor />
            {d.name}
          </button>
        ))}
        {!devices.length && <p>No environments yet</p>}
      </aside>
      <main>
        <header>
          <button aria-label="Toggle sidebar" onClick={() => sidebar(!side)}>
            <PanelLeft />
          </button>
          <span>
            {view === "Workspace" ? project || "No project" : "Settings"}
          </span>
          <i>/</i>
          <b>{view === "Workspace" ? "New thread" : view}</b>
        </header>
        <div className="mobileHead">
          <strong>ScreenPilot</strong>
          <button aria-label="Search environments" onClick={find}>
            <Search />
          </button>
        </div>
        {view === "Workspace" && (
          <>
            <section className="workspace">
              <h1>What should we work on?</h1>
              <button onClick={() => go("Environments")}>
                {selected?.name || "No project"}
              </button>
              <form
                className="composer"
                onSubmit={(e) => {
                  e.preventDefault();
                  if (!selected) {
                    go("Environments");
                    return;
                  }
                  if (
                    online &&
                    prompt.trim() &&
                    project.trim() &&
                    socket.current?.send({
                      type: "task.start",
                      task_id: crypto.randomUUID(),
                      prompt,
                      project,
                    })
                  ) {
                    record("> " + prompt);
                    write("");
                    go("Activity");
                  }
                }}
              >
                <textarea
                  aria-label="Task prompt"
                  value={prompt}
                  onChange={(e) => write(e.target.value)}
                  placeholder="Ask anything…"
                />
                <footer>
                  <input
                    aria-label="Project name"
                    placeholder="Project name"
                    value={project}
                    onChange={(e) => setProject(e.target.value)}
                  />
                  <button type="button" onClick={() => go("Environments")}>
                    <Monitor />
                    {selected?.name || "Select environment"}
                  </button>
                  <button
                    aria-label="Send task"
                    disabled={
                      !!selected &&
                      (!online || !prompt.trim() || !project.trim())
                    }
                  >
                    <ArrowUp />
                  </button>
                </footer>
              </form>
            </section>
            {!selected && (
              <section className="mobileEmpty">
                <h2>
                  No environments
                  <br /> connected
                </h2>
                <p>Add an environment to load projects and start sessions.</p>
                {add}
              </section>
            )}
          </>
        )}
        {view === "Environments" && (
          <article>
            <h3>This app</h3>
            <div className="card">
              <b>Local environment</b>
              <p>This device connects to your paired computers.</p>
            </div>
            <div className="bar">
              <b>Environments</b>
              <div className="switch">
                {["Map", "List"].map((v, i) => (
                  <button
                    className={map === (i === 0) ? "chosen" : ""}
                    key={v}
                    onClick={() => setMap(i === 0)}
                  >
                    {v}
                  </button>
                ))}
              </div>
              {add}
            </div>
            <section className="card panel">
              <label className="search">
                <Search />
                <input
                  id="find"
                  placeholder="Find a machine"
                  value={filter}
                  onChange={(e) => search(e.target.value)}
                />
              </label>
              {!matches.length ? (
                filter ? (
                  <p>No matching machines</p>
                ) : (
                  empty
                )
              ) : (
                <div className={map ? "map" : "list"}>
                  {map && (
                    <strong>
                      <Monitor /> This device
                    </strong>
                  )}
                  <div>
                    {matches.map((d) => (
                      <button key={d.id} onClick={() => choose(d)}>
                        <Server />
                        {d.name}
                        <small>{d.online ? "Online" : "Offline"}</small>
                      </button>
                    ))}
                  </div>
                </div>
              )}
            </section>
          </article>
        )}
        {view === "Activity" && (
          <article className="activity">
            <div className="bar">
              <h2>Activity</h2>
              <button onClick={() => log([])}>Clear</button>
            </div>
            <pre>{logs.join("\n") || "No activity yet"}</pre>
          </article>
        )}
        {view === "Account" && (
          <article>
            <h2>Account</h2>
            <div className="card">
              <b>{session?.user.email || "Sign in to ScreenPilot"}</b>
              <p>Manage your paired environments.</p>
              {session ? (
                <button
                  onClick={() =>
                    getSupabase()
                      .auth.signOut()
                      .then(({ error }) => {
                        if (error) report(error);
                      })
                  }
                >
                  <LogOut />
                  Sign out
                </button>
              ) : (
                <button onClick={login}>
                  <LogIn />
                  Continue with Google
                </button>
              )}
            </div>
            {devices.map((d) => (
              <div className="bar" key={d.id}>
                {d.name}
                <button
                  onClick={async () => {
                    if (!confirm("Unpair " + d.name + "?")) return;
                    try {
                      await deleteDevice(d.id);
                      if (id === d.id) select("");
                      setDevices((ds) => ds.filter((x) => x.id !== d.id));
                    } catch (e) {
                      report(e);
                    }
                  }}
                >
                  <Trash2 />
                  Unpair
                </button>
              </div>
            ))}
          </article>
        )}
      </main>
      <nav>
        {tabs.map(({ name, icon: I }) => (
          <button
            aria-label={name}
            key={name}
            className={view === name ? "chosen" : ""}
            onClick={() => go(name)}
          >
            <I />
          </button>
        ))}
      </nav>
      <dialog ref={dialog} onCancel={close}>
        <div className="bar">
          <h2>Add environment</h2>
          <button aria-label="Close" onClick={close}>
            <X />
          </button>
        </div>
        <p>Pair another environment to this client.</p>
        <div className="methods">
          <section>
            <Link2 />
            <div>
              <b>Remote link</b>
              <p>Enter a pairing code from your laptop.</p>
            </div>
          </section>
          <section>
            <Terminal />
            <div>
              <b>SSH</b>
              <p>Unavailable for this connection.</p>
            </div>
          </section>
        </div>
        <div className="scanner">
          {scan ? (
            <div>
              <video ref={video} muted playsInline />
              <button type="button" onClick={() => setScan(false)}>
                Stop scanning
              </button>
            </div>
          ) : (
            <button onClick={() => setScan(true)}>
              <QrCode />
              Tap to scan
            </button>
          )}
          <p>Scan the code from your laptop agent.</p>
        </div>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            void approve();
          }}
        >
          <div className="fields">
            <label>
              Host
              <input value={config.apiUrl} readOnly />
            </label>
            <label>
              Pairing code
              <input
                autoComplete="off"
                required
                value={code}
                placeholder="PAIRCODE"
                onChange={(e) => setCode(pairingValue(e.target.value))}
              />
            </label>
          </div>
          <p>Paste a pairing link or enter its code.</p>
          <button className="submit" disabled={busy}>
            <Plus />
            {busy
              ? "Pairing…"
              : session
                ? "Add environment"
                : "Sign in to pair"}
          </button>
        </form>
        {pair && error && <p role="alert">{error}</p>}
      </dialog>
      {!pair && error && (
        <div role="alert" className="toast">
          {error}
          <button aria-label="Dismiss" onClick={() => fail("")}>
            <X />
          </button>
        </div>
      )}
    </div>
  );
}
