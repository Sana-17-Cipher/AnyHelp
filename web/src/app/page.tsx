"use client";
import Markdown from "react-markdown";
import gfm from "remark-gfm";
import highlight from "rehype-highlight";
import "highlight.js/styles/github-dark.css";
import { planPosition } from "@/lib/planPosition";
import { Fragment, useCallback, useEffect, useRef, useState } from "react";
import {
  ArrowLeft, ArrowUp, Check, ChevronRight, ChevronsUpDown,
  ChartNoAxesColumn, Folder, Link2, LogIn, LogOut, MessageSquare,
  Monitor, Plus, QrCode, Search, Server, Settings, SlidersHorizontal,
  SquarePen, CircleUserRound, Archive, Trash2, X,
} from "lucide-react";
import type { Session } from "@supabase/supabase-js";
import { getSupabase } from "@/lib/supabase";

import { approvePairing, listDevices, deleteDevice } from "@/lib/api";
import { DeviceSocket } from "@/lib/deviceSocket";
import type { Device } from "@/lib/types";

type AgentCheck = {
  key:string; request:string; pending:boolean; error?:string;
  requirements?:string[];
  choices?:{id:string; name:string; model:string; tools:string[]; control:string; access:string}[];
  excluded?:{id:string; name:string; reason:string}[];
};
type Provider = {
  models?: string[];
  id: string;
  name: string;
  available: boolean;
  reason: string;
  supports_live_pause?: boolean;
};
type Run = { at:number; seconds:number; status:string; provider?:string; model?:string; tokens?:number; cost?:number };
type Conversation = {
  runs?: Run[];
  id: string;
  title: string;
  provider: string;
  project: string;
  status: string;
  access?: "chat"|"read"|"create"|"development"|"advanced";
  can_continue: boolean;
  steerable?: boolean;
  action?: {ticket:string;detail:string;reason?:string;cwd:string};
  review?: { switch_to?: string; permission?: string; task_id: string; prompt: string };
  pinned?: boolean;
  archived?: boolean;
  updated?: number;
  seconds?: number;
  model?: string;
  workflow?: {status:string; steps:{id:string;text:string;state:string;reason?:string;task_id?:string;proof?:string;attempts?:unknown[]}[]};
  queue_paused?: boolean;
  queue?: { task_id: string; prompt: string }[];
};
type Entry = Partial<Run> & { task_id?:string; observed?:{files:string[];partial:boolean}; report_advice?:string; diagnostics?:string[]; exit_code?:number|null; role: string; text: string };

type View = "Workspace" | "Environments" | "Activity" | "Account";
function pairingValue(value: string) {
  return value.match(/[#?&]pair=([a-z0-9-]+)/i)?.[1] ?? value.trim();
}
function statusLabel(item: Conversation) {
  if (item.status === "running") return "Working";
  if (item.status === "waiting for approval") return "Needs review";
  if (item.status === "failed") return "Failed";
  if (item.updated) {
    return new Date(item.updated * 1000).toLocaleTimeString([], {
      hour: "2-digit",
      minute: "2-digit",
    });
  }
  return item.provider;
}
export default function Home() {
  const [view, go] = useState<View>("Workspace"),
    [session, auth] = useState<Session | null>(null),
    [devices, setDevices] = useState<Device[]>([]),
    [id, select] = useState("");
  const [pair, setPair] = useState(false),
    [scan, setScan] = useState(false),
    [code, setCode] = useState(""),
    [busy, setBusy] = useState(false),
    [error, fail] = useState(""),
    [filter, search] = useState(""),
    [prompt, write] = useState(""),
    [project, setProject] = useState("");
  const [logs, log] = useState<string[]>([]),
    [online, status] = useState(false);
  const [fileModes,setFileModes] = useState<Record<string,string>>({});
  const [agentCheck,setAgentCheck] = useState<AgentCheck|null>(null);
  const checkId = useRef("");
  const [providers, setProviders] = useState<Provider[]>([]);
  const [projects, setProjects] = useState<string[]>([]);
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [sessionHistory, setHistory] = useState<Record<string, Entry[]>>({});
  const [provider, setProvider] = useState("");
  const [conversationId, setConversationId] = useState("");
  const openThread = useCallback((key: string) => {
    showChat(true);
    localStorage.setItem("anyhelp.thread." + id, key);
    setConversationId(key);
    write(sessionStorage.getItem("anyhelp.draft." + id + "." + key) ?? "");
    go("Workspace");
  }, [id]);
  const [modelChoices, setModelChoices] = useState<Record<string, string>>({});
  const [chat, showChat] = useState(false);
  const [searching, showSearch] = useState(false);
  const [picker, pick] = useState<"Project" | "Model" | "Agent" | "Options" | "Create" | "Import">("Project");
  const [folderName, setFolderName] = useState("");
  const [folderError, setFolderError] = useState("");
  const [importProject, setImportProject] = useState("");
  const [importProvider, setImportProvider] = useState("");
  const scanId = useRef("");
  const fileScan = useRef("");
  const [files,setFiles] = useState<{project:string;names:string[]}>({project:"",names:[]});
  const [limits,setLimits]=useState<{used:number;minutes?:number;reset?:number}[]>([]);
  const [attachment,setAttachment]=useState<{key:string;name:string;url:string}|null>(null);
  const [catalog,setCatalog] = useState<{provider:string;project:string;nativeId:string;title:string;updated:number}[]>([]);
  function scanSessions(){
    scanId.current=crypto.randomUUID();
    setCatalog([]);
    socket.current?.send({type:"session.scan",request_id:scanId.current});
  }
  const [importNativeId, setImportNativeId] = useState("");
  const [importTitle, setImportTitle] = useState("");
  const [importError, setImportError] = useState("");
  const [scope, setScope] = useState("");
  const projectRequest = useRef("");
  const importRequest = useRef("");
  const sheet = useRef<HTMLDialogElement>(null);
  const transcript = useRef<HTMLDivElement>(null);
  function openPicker(which: typeof picker) {
    pick(which);
    sheet.current?.showModal();
  }
  const [query, setQuery] = useState("");
  const [archive, setArchive] = useState(false);
  const visible = conversations
    .filter(
      (item) =>
        Boolean(item.archived) === archive &&
        [item.title, item.project, item.provider, item.status]
          .join(" ")
          .toLowerCase()
          .includes(query.toLowerCase()),
    )
    .sort(
      (a, b) =>
        Number(!!b.pinned) - Number(!!a.pinned) ||
        (b.updated ?? 0) - (a.updated ?? 0),
    );
  const pending = useRef("");
  const conversation = conversations.find((item) => item.id === conversationId);
  const [switches, setSwitches] = useState<Record<string,string>>({});
  const [modes, setModes] = useState<Record<string,string>>({});
  const [planReview, setPlanReview] = useState<{
    key:string; request:string; instruction:string; text:string; clarify:boolean; ready:boolean; supportsSteps?:boolean; stepwise?:boolean
  } | null>(null);
  const [localCheck,setLocalCheck] = useState<{request:string;key:string;log:string;text:string} | null>(null);
  const [diagnostic, setDiagnostic] = useState<Record<string,string>>({});
  const threadKey = id + "/" + conversationId;

  const accessLevels = ["chat","read","create","development","advanced"];
  const ceiling = accessLevels.indexOf(conversation?.access ?? "advanced");
  const access = accessLevels[Math.min(ceiling,accessLevels.indexOf(fileModes[threadKey] ?? conversation?.access ?? "read"))];
  const agentId = conversation ? switches[threadKey] ?? conversation.provider : provider;
  const permission = ["gateway","kilo","opencode"].includes(agentId) ? "ask" : modes[threadKey] === "tools" && !["opencode","kilo"].includes(agentId) ? "ask" : modes[threadKey] ?? "ask";
  const modelKey = JSON.stringify([id, conversationId, agentId]);
  const model = modelChoices[modelKey] ?? (agentId === conversation?.provider ? conversation?.model : "") ?? "";
  const models = providers.find((agent) => agent.id === agentId)?.models ?? [];
  const planKey = JSON.stringify([threadKey, conversation?.project || project, agentId, model]);
  const hasImage = attachment?.key === threadKey;
  const checkKey = JSON.stringify([planKey,permission,prompt,hasImage]);
  const suggestion = agentCheck?.key === checkKey ? agentCheck : null;
  useEffect(()=>{
    if (!agentCheck?.pending) return;
    const timer=setTimeout(()=>{
      if (checkId.current !== agentCheck.request) return;
      checkId.current="";
      setAgentCheck({...agentCheck,pending:false,error:"Check timed out. Reconnect or choose manually."});
    },45000);
    return ()=>clearTimeout(timer);
  },[agentCheck]);
  const reviewPlan = planReview?.key === planKey && planReview.instruction === prompt ? planReview : null;
  useEffect(() => {
    if (!planReview || planReview.ready) return;
    const timer = window.setTimeout(() => {
      setPlanReview(null);
      fail("Planning timed out. Reconnect and retry.");
    }, 100000);
    return () => window.clearTimeout(timer);
  }, [planReview]);
  const messages = sessionHistory[conversationId];
  const reviewStep = conversation?.review && conversation.workflow?.steps.find(
    step => step.task_id === conversation.review?.task_id && step.state === "ready"
  );
  const actionName = conversation?.action?.reason ?? "";
  const actionLabels: Record<string,string> = {
    list_files:"List files", read_file:"Read file", create_file:"Create file", edit_file:"Replace file",
    pytest:"Run pytest", npm_test:"Run npm test", run_python:"Run Python", run_js:"Run JavaScript",
    test_js:"Run JavaScript tests", check_js:"Check syntax",
  };
  const actionTitle = actionLabels[actionName] ?? actionName.replaceAll("_"," ");
  const recipient = conversation?.provider === "opencode" ? "OpenCode" :
    conversation?.provider === "gateway" ? "Kilo Gateway" :
    conversation?.provider === "kilo" ? "Kilo Code" : conversation?.provider;
  const lastRequest = messages?.filter(entry => entry.role === "user").at(-1)?.text.split("\n\nApproved plan:")[0] ?? "";
  const brokered = ["gateway","opencode","kilo"].includes(agentId);
  const accessLabel = ["Chat only","Read files","Create files","Edit files and run tests","Edit, test and check syntax"][accessLevels.indexOf(access)];
  function reopenForDevelopment(request: string) {
    if (!conversation || !request.trim()) return;
    const draftKey = "anyhelp.draft." + id + ".";
    const draft = sessionStorage.getItem(draftKey);
    if (draft && draft !== request && !confirm("Replace your unsent new thread draft?")) return;
    setProject(conversation.project);
    setProvider(agentId);
    setModelChoices(prev => ({...prev, [JSON.stringify([id,"",agentId])]:model}));
    setFileModes(prev => ({...prev, [id+"/"]:"development"}));
    setPlanReview(null);
    setAttachment(null);
    sessionStorage.setItem(draftKey, request);
    openThread("");
  }
  useEffect(() => {
    const el = transcript.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [messages, chat, view]);
  const socket = useRef<DeviceSocket | null>(null),
    video = useRef<HTMLVideoElement>(null),
    dialog = useRef<HTMLDialogElement>(null);
  const selected = devices.find((d) => d.id === id),
    matches = devices.filter((d) =>
      d.name.toLowerCase().includes(filter.toLowerCase()),
    );
  const scopes = [...new Set([...projects, ...visible.map((t) => t.project)])];
  const groups = [...new Set([...scopes, "No project"])];
  const route =
    view === "Workspace" ? (chat ? "thread" : "home") : view.toLowerCase();
  function report(e: unknown) {
    fail(e instanceof Error ? e.message : String(e));
  }
  function record(line: string) {
    const time = new Date().toLocaleTimeString();
    log((rows) => [...rows.slice(-499), time + "  " + line]);
  }
  useEffect(() => {
    const pendingCode =
      new URLSearchParams(location.hash.slice(1)).get("pair") ||
      sessionStorage.getItem("pair");

    try {
      const { data } = getSupabase().auth.onAuthStateChange((event, s) => {
        auth(s);
        if (event === "INITIAL_SESSION" && pendingCode) {
          setCode(pendingCode);
          setPair(true);
        }
        if (!s) {
          setDevices([]);
          setConversationId("");
          setConversations([]);
          setHistory({});
          fileScan.current="";setFiles({project:"",names:[]});setProviders([]);setLimits([]);setCatalog([]);setAttachment(null);
          setProjects([]);
          write("");
          pending.current = "";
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
          if (active) {
            setDevices(rows);
            const saved = localStorage.getItem(
              "anyhelp.device." + session.user.id,
            );
            const live = rows.filter((row) => row.online);
            const previous = rows.find((row) => row.id === saved);
            const target = previous?.online ? previous :
              live.length === 1 ? live[0] : previous ?? (rows.length === 1 ? rows[0] : undefined);
            select(target?.id ?? "");
          }
        })
        .catch((e) => {
          if (active) report(e);
        });
    }
    return () => {
      active = false;
    };
  }, [session]);
  useEffect(() => {
    if (!session || view !== "Environments") return;
    let active = true;
    const refresh = () => {
      listDevices()
        .then((rows) => {
          if (active) setDevices(rows);
        })
        .catch((e) => {
          if (active) report(e);
        });
    };
    refresh();
    const timer = setInterval(refresh, 10_000);
    return () => {
      active = false;
      clearInterval(timer);
    };
  }, [session, view]);
  useEffect(() => {
    if (!id || !session) return;
    const ws = new DeviceSocket({
      onOnline: (v) => {
        status(v);
        if (v) ws.send({ type: "workspace.get" });
        setDevices((rows) =>
          rows.map((d) => (d.id === id ? { ...d, online: v } : d)),
        );
        record(v ? "Your computer is online" : "Your computer went offline");
      },
      onState: (s) => {
        if (s !== "live") {
          status(false);
          pending.current = "";
          checkId.current=""; setAgentCheck(null);
        }
        record(s);
      },
      onError: record,
      onMessage: (m) => {
        if (m.type==="agent.result") {
          if (!checkId.current || m.request_id!==checkId.current) return;
          checkId.current="";
          if (Array.isArray(m.providers)) setProviders(m.providers as Provider[]);
          setAgentCheck(old=>old?.request===m.request_id && old ? {
            ...old,pending:false,error:m.error ? String(m.error) : undefined,
            requirements:m.requirements as string[],choices:m.choices as AgentCheck["choices"],
            excluded:m.excluded as AgentCheck["excluded"]
          } : old);
          return;
        }
        if (m.type === "diagnosis.result") {
          setLocalCheck(old=>old && old.request===m.request_id ? {...old,text:String(m.text)} : old);
          return;
        }
        if (m.type === "plan.result") {
          setPlanReview(old => old?.request === m.request_id && old ? {
            ...old, supportsSteps:m.supports_steps===true, text: String(m.error || m.text), clarify: Boolean(m.error || m.clarify), ready:true
          } : old);
          return;
        }
        if (m.type === "task.diagnostic") {
          setDiagnostic(old => ({...old, [String(m.session_id)]: String(m.text)}));
          return;
        }

        if (m.type === "project.created" && projectRequest.current && m.request_id === projectRequest.current) {
          projectRequest.current = "";
          if (typeof m.name !== "string") {
            setFolderError(String(m.error || "Could not create project"));
            return;
          }
          sheet.current?.close();
          setFolderName("");
          setProject(m.name);
          setScope("");
          setArchive(false);
          setQuery("");
          openThread("");
        } else if(m.type==="project.files" && m.request_id===fileScan.current){
          setFiles({project:String(m.project),names:m.files as string[]});
        } else if (m.type === "session.catalog" && m.request_id === scanId.current) {
          setCatalog(m.rows as typeof catalog);
        } else if (m.type === "workspace.state") {
          setLimits((m.limits as typeof limits) ?? []);
          setProviders(m.providers as Provider[]);
          setProjects(m.projects as string[]);
          const items = m.sessions as Conversation[];
          setConversations(items);
          setConversationId((current) => {
            const saved =
              current || localStorage.getItem("anyhelp.thread." + id);
            return items.find((item) => item.id === saved)?.id ?? "";
          });
        } else if (
          m.type === "session.history" &&
          typeof m.session_id === "string"
        ) {
          const key = m.session_id;
          setHistory((old) => ({ ...old, [key]: m.history as Entry[] }));
        } else if (m.type === "session.imported" && importRequest.current && m.request_id === importRequest.current) {
          importRequest.current = "";
          if (m.ok === true) {
            sheet.current?.close();
            setImportNativeId("");
            setImportTitle("");
            setImportError("");
            setArchive(false);
            setQuery("");
            fail("");
            openThread(typeof m.session_id === "string" ? m.session_id : "");
          } else {
            setImportError(String(m.error ?? "Could not import session"));
          }
        } else if (
          m.type === "task.accepted" &&
          m.task_id === pending.current
        ) {
          pending.current = "";
          setAttachment(null);
          localStorage.setItem("anyhelp.thread." + id, String(m.session_id));
          setModes(old => {
            const key = id + "/" + String(m.session_id);
            if (old[key] || !old[id + "/"]) return old;
            return {...old, [key]:old[id + "/"], [id + "/"]:"ask"};
          });
          setConversationId(String(m.session_id));
          write("");
        } else if (
          m.type === "task.event" &&
          typeof m.session_id === "string"
        ) {
          const key = m.session_id;
          const entry = { role: "assistant", text: String(m.text) };
          setHistory((old) => ({
            ...old,
            [key]: m.delta && old[key]?.at(-1)?.role==="assistant"
              ? [...old[key].slice(0,-1),{...entry,text:old[key].at(-1)!.text+entry.text}]
              : [...(old[key] ?? []), entry],
          }));
        } else if (
          m.type === "task.finished"
        ) {
          if (typeof m.session_id === "string") {
            ws.send({type:"session.get",session_id:m.session_id});
            const finishedId = m.session_id;
            setDiagnostic(old => ({...old, [finishedId]:""}));
          }
          if (m.task_id === pending.current) {
            pending.current = "";
            fail(String(m.error ?? m.status));
          }
        }

      },
    });
    socket.current = ws;
    ws.connect(id, session.access_token);
    return () => {
      ws.close();
      socket.current = null;
    };
  }, [id, session, openThread]);
  useEffect(() => {
    if (online && conversationId) {
      socket.current?.send({ type: "session.get", session_id: conversationId });
    }
  }, [online, conversationId]);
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
    setCode("");
    setScan(false);
    sessionStorage.removeItem("pair");
    if (location.hash.startsWith("#pair="))
      history.replaceState(null, "", location.pathname);
  }
  async function login() {
    try {
      if (pair && code.trim()) sessionStorage.setItem("pair", code);
      else sessionStorage.removeItem("pair");
      const { error } = await getSupabase().auth.signInWithOAuth({
        provider: "google",
        options: { redirectTo: location.origin, queryParams: { prompt: "select_account" } },
      });
      if (error) throw error;
    } catch (e) {
      report(e);
    }
  }
  async function approve() {
    if (!session) return login();
    if (busy || !/^\d{6}$/.test(code)) return;
    setBusy(true);
    try {
      const result = await approvePairing(pairingValue(code));
      fail("");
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
      selectLaptop(result.device_id);
    } catch (e) {
      report(e);
    } finally {
      setBusy(false);
    }
  }
  function selectLaptop(deviceId: string) {
    if (deviceId !== id) {
      status(false);
      setConversationId("");
      setHistory({});
      setConversations([]);
      setProjects([]);
      setProviders([]);
      setProject("");
      setProvider("");
      pending.current = "";
      write("");
      if (session) {
        const key = "anyhelp.device." + session.user.id;
        if (deviceId) localStorage.setItem(key, deviceId);
        else localStorage.removeItem(key);
      }
      select(deviceId);
    }
  }
  function choose(d: Device) {
    showChat(false);
    search("");
    fail("");
    selectLaptop(d.id);
    go("Workspace");
  }
  function find() {
    go("Environments");
    requestAnimationFrame(() => document.getElementById("find")?.focus());
  }
  function editThread(action: string) {
    if (!conversation) return;
    const title =
      action === "rename"
        ? window.prompt("Conversation title", conversation.title)?.trim()
        : undefined;
    if (action === "rename" && !title) return;
    if (
      action === "delete" &&
      !window.confirm("Remove this conversation from AnyHelp?")
    )
      return;
    socket.current?.send({
      type: "session.edit",
      session_id: conversation.id,
      action,
      title,
      value:
        action === "pinned" ? !conversation.pinned : !conversation.archived,
    });
    if (action === "delete") openThread("");
  }
  const position = planPosition(messages ?? [], conversation?.workflow);
  const planTasks = new Set(conversation?.workflow?.steps.map(step => step.task_id).filter(Boolean));
  const planTests = messages?.filter(entry => entry.role === "status" && entry.task_id &&
    planTasks.has(entry.task_id) && entry.text.startsWith("pytest - Exit ") && entry.exit_code != null);
  const planCard = conversation?.workflow && <details className="runReport" open={conversation.workflow.status!=="completed"}>
                <summary>Plan &middot; {conversation.workflow.steps.filter(s=>s.state==="completed").length}/{conversation.workflow.steps.length} steps completed</summary>
                {planTests?.map((run, index) => (
                  <details key={index}>
                    <summary>Recorded pytest run {index + 1} &middot; Exit {run.exit_code}</summary>
                    <pre style={{whiteSpace: "pre-wrap", overflowWrap: "anywhere"}}>{run.text}</pre>
                  </details>
                ))}
                <ol className="stepProgress">{conversation.workflow.steps.map(s=><li key={s.id}>
                  <strong>{s.state}</strong> &middot; {s.text}
                  {s.proof && <small>Evidence &middot; {s.proof.replaceAll("_"," ")}</small>}
                  {s.reason && <small>{s.reason}</small>}
                  {s.state==="failed" && s.task_id && position === (messages?.length ?? 0) - 1 && ["failed","interrupted"].includes(conversation.status) &&
                    ((s.attempts?.length ?? 0)<3 ?
                      <button type="button" className="secondary" disabled={!online}
                        onClick={()=>socket.current?.send({type:"workflow.retry",session_id:conversation.id,task_id:s.task_id})}>
                        Review retry of this step
                      </button> : <small>Retry limit reached. Review your files and revise the plan.</small>)}
                </li>)}</ol>
                {conversation.workflow.status==="failed" && <small>Check any partial changes before retrying. Completed steps stay saved.</small>}
              </details>;

  return (
    <div className="t3root">
      <header className="appbar">
        {route === "thread" ? (
          <>
            <button className="iconbtn" aria-label="Back to threads" onClick={() => showChat(false)}>
              <ArrowLeft size={20} />
            </button>
            <button className="appbar-title" onClick={() => openPicker("Options")}>
              <b>{conversation?.title || "New thread"}</b>
              <small>{conversation?.project || project || "No project"} · {selected?.name || "No environment"}</small>
            </button>
            <button className="iconbtn" aria-label="Thread settings" onClick={() => openPicker("Options")}>
              <SlidersHorizontal size={20} />
            </button>
          </>
        ) : (
          <>
            <button className="brand" onClick={() => { setProject(""); showChat(false); go("Workspace"); }}>
              {view==="Account"?"Settings":view==="Activity"?"Usage":view==="Environments"?"Environments":<><b>Any</b><span>Help</span></>}
            </button>
            {((route==="home" && selected)||view==="Environments") && <button className="iconbtn" aria-label="Search" onClick={() => route === "home" ? showSearch(!searching) : find()}>
              <Search size={22} />
            </button>}
          </>
        )}
      </header>

      {route==="thread" && <aside className="rail">
        <strong>AnyHelp</strong>
        <button onClick={()=>{setProject("");openThread("")}}>+ New thread</button>
        <button onClick={()=>{setFolderError("");openPicker("Create")}}>+ New project</button>
        <input placeholder="Search threads" value={query} onChange={e=>setQuery(e.target.value)}/>
        {groups.map(name=><section key={name}><button onClick={()=>{setProject(name);openThread("")}}><Folder size={14}/> {name}</button>
          {visible.filter(t=>t.project===name).map(t=><button key={t.id} aria-current={t.id===conversationId} onClick={()=>openThread(t.id)}>{t.status==="running"?"[Running] ":""}{t.title}</button>)}
        </section>)}
      </aside>}
      <main className="screen">
        {route === "home" && (
          <section className="home">
            {!selected ? (
              <div className="empty">
                
                <h2>{devices.length ? "Open a computer" : session ? "No environments connected" : "Welcome to AnyHelp"}</h2>
                <p>{devices.length ? "Choose a paired environment to start working." : session ? "Add an environment to load projects and start sessions." : "Sign in with the same Google account you used on your laptop."}</p>
                {devices.length ? <button className="secondary" onClick={() => go("Environments")}>
                  <Server size={15} /> Open environments
                </button> : <button className="secondary" onClick={() => session ? (fail(""), setPair(true)) : login()}>
                  {session ? <Plus size={15} /> : <LogIn size={15} />}
                  {session ? "Add environment" : "Continue with Google"}
                </button>}
              </div>
            ) : (
              <>
                <div className="filters">
                  <button className="pill" onClick={() => { setFolderError(""); openPicker("Create"); }}><Plus size={14} /> New project</button>
                  <button className={"pill " + (scope === "" ? "active" : "")} onClick={() => setScope("")}>All</button>
                  {scopes.map((name) => (
                    <button key={name} className={"pill " + (scope === name ? "active" : "")} onClick={() => setScope(name)}>{name}</button>
                  ))}
                </div>
                {searching && (
                  <label className="searchbox">
                    <Search size={16} />
                    <input autoFocus placeholder="Search threads" value={query} onChange={(e) => setQuery(e.target.value)} />
                  </label>
                )}
                {groups.filter((name) => !scope || scope === name).map((name) => {
                  const rows = visible.filter((item) => item.project === name);
                  return (
                    <section className="group" key={name}>
                      <button className="group-title" onClick={() => { setProject(name); openThread(""); }}>
                        <Folder size={14} />{name}<span className="count">{rows.length || ""}</span>
                      </button>
                      {rows.map((item) => (
                        <button className={"thread-row " + (item.id === conversationId ? "selected" : "")} key={item.id} onClick={() => openThread(item.id)}>
                          <span className="line">
                            {item.pinned && <span className="star">★</span>}
                            <b>{item.title}</b>
                            <span className={"badge " + (["running", "waiting for approval", "failed"].includes(item.status) ? "alert" : "")}>
                              {statusLabel(item)}
                            </span>
                          </span>
                          <small>{item.provider}{item.queue?.length ? " · " + item.queue.length + " queued" : ""}</small>
                        </button>
                      ))}
                    </section>
                  );
                })}
                {!visible.length && (
                  <div className="empty">
                    <span className="tile"><SquarePen size={22} /></span>
                    <h2>No threads yet</h2>
                    <p>{online ? "Start a thread in a project or without one." : "Waiting for the laptop to connect…"}</p>
                  </div>
                )}
                <button className="fab" aria-label="New thread" onClick={() => { setProject(""); openThread(""); }}>
                  <SquarePen size={21} /> <span>New thread</span>
                </button>
              </>
            )}
          </section>
        )}

        {route === "thread" && (
          <section className="thread">
            <div className="feed" ref={transcript}>
              <div className="new-session">New session</div>
              {position === "before" && planCard}
              {messages?.map((entry, index) => (
                <Fragment key={index}>
                <div className={"msg " + entry.role}>

                  <div className="body">{entry.role === "assistant" ?
                    <Markdown remarkPlugins={[gfm]} rehypePlugins={[highlight]} components={{
                      img: () => null, pre: CodeBlock,
                      a: ({href,children}) => <a href={href} target="_blank" rel="noopener noreferrer">{children}</a>
                    }}>{entry.text}</Markdown> : entry.text}
                    {entry.seconds != null && <> · {duration(entry.seconds)}{entry.tokens != null && " · "+entry.tokens.toLocaleString()+" tokens"}{entry.cost != null && " · "+usd(entry.cost)}</>}
                  </div>
                  {entry.role === "status" && entry.status && <details className="runReport">
                    <summary>Execution report &middot; {entry.status}</summary>
                    {entry.exit_code != null && <p>Provider exit code {entry.exit_code}</p>}
                    {entry.diagnostics?.map(d => <p key={d}>{d}</p>)}
                    {entry.report_advice && <p>
                      <strong>Suggested next step</strong> {entry.report_advice}
                    </p>}
                    {entry.observed && <>
                      <strong>Source changes observed during this task</strong>
                      {entry.observed?.files.map(file => <p key={file}>{file}</p>)}
                      {!entry.observed?.files.length && <p>No changes detected in scanned files.</p>}
                      <small>{entry.observed?.partial ? "Partial scan. " : ""}Selected source files only.</small>
                    </>}
                    {entry.task_id && planTasks.has(entry.task_id) ?
                      <small>This report covers one step. See the plan for recorded pytest runs.</small> :
                      !entry.diagnostics?.some(d=>d.startsWith("Test output:")) &&
                      <p>Test results unavailable</p>}
                  </details>}
                  {entry.role !== "status" && (
                    <button className="copy" onClick={() => navigator.clipboard.writeText(entry.text)}>Copy</button>
                  )}
                </div>
                {position === index && planCard}
                </Fragment>
              ))}
              {conversation?.status === "running" && diagnostic[conversation.id] &&
                <p role="status">{diagnostic[conversation.id]}</p>}
              {conversation?.action && <div className="approval">
                <small>Operation approval &middot; {recipient}</small>
                <h3>{actionTitle || "Review operation"}</h3>
                {conversation.action.reason==="read_file" && <p>Approval shares the requested file with {recipient}.</p>}
                <p>{conversation.action.cwd}</p>
                <pre style={{whiteSpace:"pre-wrap",overflowWrap:"anywhere"}}>{conversation.action.detail?.replace(/^(pytest|npm test|python|node) \(offline Docker, output shared with Kilo\)\n/, "$1 (offline Docker)\n")}</pre>
                {["test_js","check_js","run_js","run_python","pytest","npm_test"].includes(conversation.action.reason ?? "") && <small>Execution output is shared with {recipient}.</small>}
                {conversation.workflow?.status==="running" && <p>Rejecting this operation stops the step. You can review a retry.</p>}
                <div className="actions">{[true,false].map(approve=><button className={approve?"yes":undefined} key={conversation.action?.ticket+String(approve)} disabled={!online}
                  onClick={()=>socket.current?.send({type:"action.review",session_id:conversation.id,ticket:conversation.action?.ticket,approve})}>
                  {approve ? (actionTitle || "Approve once") : actionName==="create_file" ? "Reject file creation" : "Reject operation"}</button>)}</div>
              </div>}
              {position === "live" && planCard}
              {conversation?.review && (
                <div className="approval">
                  <p>Run with {conversation.review.switch_to || conversation.provider} in {conversation.project}?</p>
                  {conversation.review.switch_to && conversation.review.switch_to !== conversation.provider && <p>Switching shares up to 6,000 recent chat characters with this provider.</p>}
                  {conversation.review.permission === "trust" && <p>Approve future trusted prompts in this thread for this agent and model until the laptop agent restarts or you send in another mode.</p>}
                  <p>Thread file access &middot; {conversation.access ?? "read"} &middot; No shell</p>
                  {reviewStep ? <>
                    <h3>Step approval</h3>
                    <p className="stepRequest">{reviewStep.text}</p>
                    <p>Starting this step lets the agent request operations. Cancelling stops the remaining plan.</p>
                    <details><summary>Full request and constraints</summary><p className="requestText">{conversation.review.prompt}</p></details>
                  </> : <p>{conversation.review.prompt}</p>}
                  <div className="actions">
                    <button className="yes" disabled={!online} onClick={() => socket.current?.send({
                      type: "task.review", session_id: conversation.id,
                      task_id: conversation.review?.task_id, approve: true,
                    })}>{reviewStep ? "Start step" : "Approve"}</button>
                    <button disabled={!online} onClick={() => socket.current?.send({
                      type: "task.review", session_id: conversation.id,
                      task_id: conversation.review?.task_id, approve: false,
                    })}>{reviewStep ? "Cancel plan" : "Reject"}</button>
                  </div>
                </div>
              )}
              {!!conversation?.queue?.length && <button className="secondary" disabled={!online||!!conversation.review||!!conversation.action}
                onClick={()=>socket.current?.send({type:conversation.queue_paused?"queue.resume":"queue.pause",session_id:conversation.id,task_id:conversation.queue?.[0].task_id})}>
                {conversation.queue_paused?"Resume queued prompts":"Pause queue after current task"}
              </button>}
              {conversation?.queue?.map((entry) => (
                <div className="queue-chip" key={entry.task_id}>
                  Queued · {entry.prompt}
                  <button onClick={() => socket.current?.send({
                    type: "queue.remove", session_id: conversation.id, task_id: entry.task_id,
                  })}>Remove</button>
                </div>
              ))}
              {(conversation?.status === "running" || conversation?.action) && (
                <button className="secondary" onClick={() => socket.current?.send({
                  type: "task.cancel", session_id: conversation.id,
                })}>Stop agent</button>
              )}
              {(conversation?.status === "failed" || (conversation?.status === "completed" && brokered && ceiling < 3 && lastRequest && /\b(?:fix|correct|edit|modify|update|create|run pytest)\b/i.test(lastRequest))) && (
                <div className="draftActions">
                  {brokered && ceiling < 3 && lastRequest && <>
                    <small>This thread is limited to {accessLabel}. Open the request in a new thread to edit files and run tests. Review it before sending.</small>
                    <button className="secondary" onClick={() => reopenForDevelopment(lastRequest)}>Reopen with edit and test access</button>
                  </>}
                  {conversation.status === "failed" && conversation.workflow?.status !== "failed" && <button className="secondary" disabled={!lastRequest} onClick={() => write(lastRequest)}>Retry prompt</button>}
                </div>
              )}
            </div>
            <form
              className="composer"
              onSubmit={(e) => {
                e.preventDefault();
                if (!selected) {
                  go("Environments");
                  return;
                }
                if (pending.current || (reviewPlan && (!reviewPlan.ready || reviewPlan.clarify || !reviewPlan.text.trim()))) return;
                const instruction = reviewPlan ? prompt + "\n\nApproved plan:\n" + reviewPlan.text : prompt;
                const taskId = crypto.randomUUID();
                if (
                  online &&
                  prompt.trim() &&
                  (conversation || provider) &&
                  socket.current?.send({
                    type: "task.start",
                    image:attachment?.key===threadKey?attachment.url:undefined,
                    task_id: taskId,
                    model,
                    review: true, permission, access, switch_to: agentId,
                    session_id: conversation?.id,
                    provider,
                    prompt: reviewPlan?.stepwise ? undefined : instruction,
                    step_request: reviewPlan?.stepwise ? prompt : undefined,
                    step_plan: reviewPlan?.stepwise ? reviewPlan.text : undefined,
                    project: conversation?.project || project || "No project",
                  })
                ) {
                  sessionStorage.removeItem("anyhelp.draft." + id + "." + conversationId);
                  setPlanReview(null);
                  if (!conversation) setFileModes(old => ({...old, [threadKey]:"read"}));
                  pending.current = taskId;
                }
              }}
            >
              {attachment?.key===threadKey && <button type="button" onClick={()=>setAttachment(null)}>{attachment.name} Remove</button>}
              {conversation?.steerable && conversation.status==="running" && <button type="button" className="secondary" disabled={!prompt.trim()||prompt.length>4000||!online} onClick={()=>{
                if(socket.current?.send({type:"task.steer",session_id:conversation.id,prompt})){
                  sessionStorage.removeItem("anyhelp.draft."+id+"."+conversationId);write("");
                }
              }}>Steer current turn</button>}
              {/^\/[a-z]*$/i.test(prompt) && <div className="shortcuts">
                {["/new","/project","/model","/activity","/import"].filter(x=>x.startsWith(prompt.toLowerCase())).map(cmd=>
                  <button key={cmd} type="button" onClick={()=>{
                    write("");sessionStorage.removeItem("anyhelp.draft."+id+"."+conversationId);
                    if(cmd==="/new"){setProject(conversation?.project||project);openThread("");}
                    if(cmd==="/project")openPicker("Project");
                    if(cmd==="/model")openPicker(agentId?"Model":"Agent");
                    if(cmd==="/activity")go("Activity");
                    if(cmd==="/import"){setImportProject(conversation?.project||project);setImportProvider(agentId);setImportNativeId("");setImportTitle("");scanSessions();openPicker("Import");}
                  }}>{cmd}</button>)}
              </div>}
              {/(^|\s)@[^\s]*$/.test(prompt)&&files.project===(conversation?.project||project)&&<div className="shortcuts">
                {files.names.filter(n=>n.toLowerCase().includes(prompt.split("@").at(-1)!.toLowerCase())).slice(0,10).map(n=>
                  <button key={n} type="button" onClick={()=>{
                    const next=prompt.slice(0,prompt.lastIndexOf("@"))+JSON.stringify(n)+" ";
                    write(next);sessionStorage.setItem("anyhelp.draft."+id+"."+conversationId,next);
                  }}>{n}</button>)}
              </div>}
              {brokered && (prompt.trim() || reviewPlan) && <div className="draftActions">
                <button type="button" onClick={() => openPicker("Model")}>Access &middot; {accessLabel}</button>
                {conversation && ceiling < 3 && prompt.trim() && <button type="button" onClick={() => reopenForDevelopment(prompt)}>New edit and test thread</button>}
              </div>}
              {reviewPlan ? <section className="planReview">
                <strong>{!reviewPlan.ready ? "Preparing plan..." : reviewPlan.clarify ? "Clarification needed" : "Review plan"}</strong>
                {reviewPlan.ready && <textarea aria-label="Edit plan" value={reviewPlan.text}
                  onChange={e=>setPlanReview({...reviewPlan,text:e.target.value})}/>}
                {reviewPlan.ready && reviewPlan.supportsSteps && !reviewPlan.clarify && <label>
                  <input type="checkbox" checked={!!reviewPlan.stepwise}
                    onChange={e=>setPlanReview({...reviewPlan,stepwise:e.target.checked})}/>
                  Review and run each step separately
                </label>}
                <div className="draftActions">
                  <button type="button" onClick={()=>setPlanReview(null)}>Back to request</button>
                  {reviewPlan.ready && (reviewPlan.clarify ?
                    <button type="button" onClick={()=>{
                      const next = prompt + "\nClarification: ";
                      write(next);
                      sessionStorage.setItem("anyhelp.draft."+id+"."+conversationId,next);
                      setPlanReview(null);
                    }}>Add details</button> :
                    <button type="submit" disabled={!reviewPlan.text.trim() || !online || !agentId || !!pending.current}>
                      {reviewPlan.stepwise ? "Review first step" : "Approve and send"}
                    </button>)}
                </div>
              </section> : prompt.trim() && <div className="draftActions">
                <button type="button" disabled={!online || !!attachment || conversation?.status==="running"}
                  onClick={()=>{
                    const request = crypto.randomUUID();
                    if (socket.current?.send({type:"plan.request",request_id:request,prompt,access,
                      project:conversation?.project || project || "No project",session_id:conversation?.id})) {
                      setPlanReview({key:planKey,request,instruction:prompt,text:"",ready:false,clarify:false});
                    } else fail("Reconnect to plan this task.");
                  }}>Plan with Codex</button>
                {/(?:^FAILED |Error:|\.py:\d+: \w+Error)/m.test(prompt) &&
                  <button type="button" disabled={!online || prompt.length>4000} onClick={()=>{
                    const request=crypto.randomUUID();
                    if(socket.current?.send({type:"diagnosis.request",request_id:request,log:prompt})){
                      setLocalCheck({request,key:threadKey,log:prompt,text:""});
                      setTimeout(()=>setLocalCheck(old=>old?.request===request && !old.text ? {...old,text:"No reply yet. Check the laptop connection."}:old),90000);
                    } else fail("Reconnect to diagnose this log.");
                  }}>Diagnose on laptop</button>}
                {localCheck?.key===threadKey && localCheck.log===prompt &&
                  <section className="runReport" role="status"><strong>Local diagnosis</strong>
                    <p>{localCheck.text || "Checking the log on your laptop..."}</p>
                    <small>No coding agent was called. Clear the draft when finished.</small>
                  </section>}
                <small>Planning shares recent messages, project filenames and framework hints with the planner.</small>
              </div>}
              <textarea
                aria-label="Task prompt"
                value={prompt}
                onChange={(e) => {
                  if(/(^|\s)@$/.test(e.target.value)){
                    fileScan.current=crypto.randomUUID();
                    socket.current?.send({type:"project.files",project:conversation?.project||project,request_id:fileScan.current});
                  }
                  write(e.target.value);
                  sessionStorage.setItem("anyhelp.draft." + id + "." + conversationId, e.target.value);
                }}
                placeholder="Ask anything…"
              />
              <div className="toolbar">
                <label className="attach" title="Attach text or image"><Plus size={18}/>
                  <input hidden type="file" aria-label="Attach file" accept=".txt,.md,.csv,.json,.py,.ts,.js,.css,.html,image/png,image/jpeg,image/webp" onChange={async e=>{
                    const file=e.target.files?.[0];e.target.value="";
                    if(!file)return;
                    if(file.type.startsWith("image/")){
                      if(!((agentId==="codex"&&permission==="smart")||(["opencode","kilo"].includes(agentId)&&permission==="tools"))||file.size>510000||conversation?.status==="running"||(conversation&&conversation.provider!==agentId))return fail("Use Codex Smart or Review tools in an idle thread and an image under 510 KB.");
                      const reader=new FileReader();
                      reader.onload=()=>setAttachment({name:file.name,key:threadKey,url:String(reader.result)});
                      reader.readAsDataURL(file);return;
                    }
                    if(file.size>24000)return fail("Choose a text file under 24 KB.");
                    const body=await file.text();
                    const next=prompt+"\n[Attached text: "+file.name+"]\n"+body+"\n[End attachment]\n";
                    if(next.length>32000||body.includes("\0"))return fail("Choose a shorter plain text file.");
                    write(next);sessionStorage.setItem("anyhelp.draft."+id+"."+conversationId,next);
                  }}/>
                </label>
                <button type="button" className="chip" onClick={() => openPicker("Project")}>
                  <Folder size={14} />{conversation?.project || project || "No project"}
                </button>
                <button type="button" className="chip" onClick={() => openPicker(agentId ? "Model" : "Agent")}>
                  <ChevronsUpDown size={14} />
                  {model.replace(/^(opencode|kilo)\//, "") || providers.find((a) => a.id === agentId)?.name || "Choose agent"}
                </button>
                <button
                  className={"send " + (conversation?.status === "running" ? "stop" : "")}
                  aria-label="Send task"
                  disabled={!!reviewPlan || (
                    !!selected &&
                    (!online ||
                      !prompt.trim() ||
                      (conversation
                        ? !!conversation.action || !!conversation.review ||
                          conversation.status === "cancelling" ||
                          (!conversation.can_continue && !["failed","cancelled","interrupted"].includes(conversation.status)) ||
                          !providers.some((agent) => agent.id === agentId && agent.available)
                        : !provider))
                  )}
                >
                  {conversation?.status === "running" ? <Plus size={18} /> : <ArrowUp size={18} />}
                </button>
              </div>
            </form>
          </section>
        )}

        {view === "Environments" && (
          <section className="connections">
            <div className="card">
              <b>This app</b>
              <p>Connect to your paired computers.</p>
              <button onClick={() => (fail(""), setPair(true))}><Plus size={15} />Add environment</button>
            </div>
            <label className="searchbox">
              <Search size={16} />
              <input id="find" placeholder="Find a machine" value={filter} onChange={(e) => search(e.target.value)} />
            </label>
            {[...matches].sort((a, b) => Number(b.online) - Number(a.online)).map((d) => (
              <button className="conn-row" key={d.id} onClick={() => choose(d)}>
                <span className={"dot " + (d.online ? "online" : "offline")} />
                <span className="info"><b>{d.name}</b><small>{d.online ? "Connected" : "Offline"}</small></span>
                <span className="state">Open <ChevronRight size={14} /></span>
              </button>
            ))}
            {!matches.length && (
              <div className="empty">
                <span className="tile"><Server size={22} /></span>
                <h2>No environments</h2>
                <p>{filter ? "No matching machines." : "Pair a computer to get started."}</p>
              </div>
            )}
          </section>
        )}

        {view === "Activity" && (
          <Usage limits={limits} key={id} threads={conversations} open={openThread} logs={logs} online={online}/>
        )}

        {view === "Account" && (
          <section className="account">
            <h3>Connections</h3>
            <div className="prefs">
              <details><summary><CircleUserRound/><span>AnyHelp account<small>{session?.user.email||"Sign in to sync your devices"}</small></span><ChevronRight/></summary>
              {session?<button onClick={()=>getSupabase().auth.signOut().then(({error})=>{if(error)report(error)})}><LogOut/>Sign out</button>:<button onClick={login}><LogIn/>Continue with Google</button>}</details>
              <button onClick={()=>go("Environments")}><Monitor/><span>Environments</span>{devices.length}<ChevronRight/></button>
              <button onClick={()=>{fail("");setPair(true)}}><QrCode/><span>Add environment</span><ChevronRight/></button>
            </div>
            <h3>Workspace</h3>
            <div className="prefs">
              <details><summary><Server/><span>Providers</span><ChevronRight/></summary>
                {!providers.length && <p>Connect your laptop to see installed agents.</p>}
                {providers.map(a=><button key={a.id} disabled={!a.available} onClick={()=>{openThread("");setProvider(a.id);openPicker("Model")}}><span>{a.name}<small>{a.available?"Start a new thread":a.reason}</small></span><ChevronRight/></button>)}
              </details>
              <button onClick={()=>{openThread("");openPicker("Project")}}><Folder/><span>Projects</span>{projects.length}<ChevronRight/></button>
              <button onClick={()=>{setArchive(true);setScope("");setQuery("");go("Workspace");showChat(false)}}><Archive/><span>Archive</span><ChevronRight/></button>
              <button onClick={()=>go("Activity")}><ChartNoAxesColumn/><span>Usage</span><ChevronRight/></button>
            </div>
            {!!devices.length && <details className="prefs"><summary><Settings/><span>Manage paired devices</span><ChevronRight/></summary>
            {devices.map((d) => (
              <div className="card" key={d.id}>
                <b>{d.name}</b>
                <p>{d.online ? "Connected" : "Offline"}</p>
                <button onClick={() => choose(d)}><Monitor size={15} />Open</button>
                <button onClick={async () => {
                  if (!confirm("Revoke access to " + d.name + " on all devices? You will need a new code to pair it again.")) return;
                  try {
                    await deleteDevice(d.id);
                    if (id === d.id) selectLaptop("");
                    setDevices((ds) => ds.filter((x) => x.id !== d.id));
                  } catch (e) {
                    report(e);
                  }
                }}><Trash2 size={15} />Unpair</button>
              </div>
            ))}
            </details>}
          </section>
        )}
      </main>

      <nav className="tabbar">
        {[
          { name: "Chats", icon: MessageSquare, active: route === "home" || route === "thread", run: () => { go("Workspace"); showChat(false); } },
          { name: "Environments", icon: Server, active: view === "Environments", run: () => go("Environments") },
          { name: "Usage", icon: ChartNoAxesColumn, active: view === "Activity", run: () => go("Activity") },
          { name: "Settings", icon: Settings, active: view === "Account", run: () => go("Account") },
        ].map(({ name, icon: Icon, active, run }) => (
          <button key={name} aria-label={name} className={active ? "active" : ""} onClick={run}>
            <Icon size={23} /><span>{name}</span>
          </button>
        ))}
      </nav>

      <dialog className="pickSheet" ref={sheet} onClick={(e) => {
        if (e.target === sheet.current) sheet.current.close();
      }}>
        <section>
          <div className="bar"><b>{picker === "Create" ? "New project" : picker === "Options" ? "Thread options" : "Choose " + picker.toLowerCase()}</b>
            <button className="iconbtn" aria-label="Close picker" onClick={() => sheet.current?.close()}><X size={18} /></button>
          </div>
          {picker === "Create" && <form className="createProject" onSubmit={(e) => {
            e.preventDefault();
            const request = crypto.randomUUID();
            projectRequest.current = request;
            setFolderError("");
            if (!socket.current?.send({ type: "project.create", name: folderName.trim(), request_id: request })) {
              setFolderError("Reconnect your laptop and try again.");
            }
          }}>
            <label>Project name<input autoFocus required maxLength={64} placeholder="My new project" value={folderName}
              onChange={(e) => setFolderName(e.target.value)} /></label>
            <p>Create an empty folder under AnyHelp on {selected?.name} and start a new thread.</p>
            {folderError && <p role="alert">{folderError}</p>}
            <button className="submit" disabled={!online || !folderName.trim()} type="submit">{online ? "Create project" : "Laptop offline"}</button>
          </form>}
          {picker === "Import" && <form className="createProject" onSubmit={(e) => {
            e.preventDefault();
            setImportError("");
            importRequest.current = crypto.randomUUID();
            if (!socket.current?.send({
              type: "session.import",
              request_id: importRequest.current,
              project: importProject,
              provider: importProvider,
              nativeId: importNativeId.trim(),
              title: importTitle.trim(),
            })) {
              setImportError("Reconnect your laptop and try again.");
            }
          }}>
            <label>Project
              <select required value={importProject} onChange={(e) => setImportProject(e.target.value)}>
                <option value="">Choose a project</option>
                {projects.map((name) => <option key={name} value={name}>{name}</option>)}
              </select>
            </label>
            <label>Agent
              <select required value={importProvider} onChange={(e) => setImportProvider(e.target.value)}>
                <option value="">Choose an agent</option>
                {providers.filter((a) => a.available && a.id !== "cline" && a.id !== "gateway").map((a) => (
                  <option key={a.id} value={a.id}>{a.name}</option>
                ))}
              </select>
            </label>
            <button type="button" onClick={scanSessions}>Refresh local sessions</button>
            {catalog.filter(c=>(!importProject||c.project===importProject)&&(!importProvider||c.provider===importProvider)).map(c=>
              <button type="button" className="candidate" key={c.provider+c.nativeId} onClick={()=>{
                setImportProject(c.project);setImportProvider(c.provider);setImportNativeId(c.nativeId);setImportTitle(c.title);
              }}>{c.title}<small>{c.project} · {c.provider} · {new Date(c.updated*1000).toLocaleDateString()}</small></button>)}
            <small>Import recent visible messages from a local Codex, OpenCode or Kilo session. The provider retains the full context.</small>
            <label>Native session ID
              <input required maxLength={200} pattern="[A-Za-z0-9_][A-Za-z0-9_\-]{0,199}"
                placeholder="Paste the provider session ID" value={importNativeId}
                onChange={(e) => setImportNativeId(e.target.value)} />
            </label>
            <label>Title (optional)
              <input maxLength={80} placeholder="Imported thread" value={importTitle}
                onChange={(e) => setImportTitle(e.target.value)} />
            </label>
            <p>Continue a thread created outside AnyHelp.</p>
            {importError && <p role="alert">{importError}</p>}
            <button className="submit" disabled={!online || !importProject || !importProvider || !importNativeId.trim()} type="submit">
              {online ? "Import session" : "Laptop offline"}
            </button>
          </form>}
          {picker === "Project" && <>
            {conversation && <p>Opening another project starts a new thread.</p>}
            <button onClick={() => { setProject(""); if (conversation) openThread(""); sheet.current?.close(); }}>
              <MessageSquare size={16} />No project <small>Start a standalone task</small>
            </button>
            <button onClick={() => { setFolderError(""); pick("Create"); }}><Plus size={16} />Add new project</button>
            {projects.map((name) => <button key={name} onClick={() => {
              if (conversation && name !== conversation.project) openThread("");
              setProject(name); sheet.current?.close();
            }}><Folder size={16} />{name}{name === (conversation?.project ?? project) && <Check size={16} />}</button>)}
            {!projects.length && <p>No projects available. Check the laptop connection.</p>}
          </>}
          {picker==="Agent" && !conversation?.review &&
            conversation?.status!=="running" && <div className="agentCheck">
            <button type="button" disabled={!online || !prompt.trim() || !!agentCheck?.pending}
              onClick={()=>{
                const request=crypto.randomUUID();
                checkId.current=request;
                const sent=socket.current?.send({type:"agent.recommend",request_id:request,
                  session_id:conversation?.id,prompt,mode:permission,selected:agentId,model,image:hasImage});
                setAgentCheck({key:checkKey,request,pending:!!sent,error:sent?undefined:"Reconnect your laptop."});
              }}>{agentCheck?.pending?"Checking laptop?":suggestion?"Check again":"Recommend an agent"}</button>
            <small role="status">{suggestion?.error || (!prompt.trim()?"Write a task first.":!suggestion?.choices?
              "Checks access on the laptop. No task runs.":suggestion.choices.length?
              "Matched ? "+suggestion.requirements?.join(" ? "):"No verified match for this permission mode.")}</small>
            {suggestion?.choices?.map((a,i)=><button key={a.id} type="button" disabled={!online}
              onClick={()=>{
                if(conversation) setSwitches(prev=>({...prev,[threadKey]:a.id}));
                else setProvider(a.id);
                setModelChoices(prev=>({...prev,[JSON.stringify([id,conversationId,a.id])]:a.id==="gateway"?"":a.model}));
                setAgentCheck(null); pick("Model");
              }}>
              <strong>{i===0?"Recommended":"Alternative"} &middot; {a.name}</strong>
              <span>{a.model || "Provider default"}</span>
              <small>{a.access} &middot; {a.control}</small>
              <small>{a.tools.join(" / ") || "Chat only"}</small>
            </button>)}
            {!!suggestion?.excluded?.length && <details><summary>Excluded agents ({suggestion.excluded.length})</summary>
              {suggestion.excluded.map(a=><p key={a.id}>{a.name} &middot; {a.reason}</p>)}</details>}
            {suggestion?.choices && <small>Access checks cannot guarantee quota or model permissions. Tap to select, then review before sending.</small>}
          </div>}
          {picker === "Agent" && providers.map((a) => <button key={a.id} disabled={!a.available}
            onClick={() => { if (conversation) setSwitches(prev => ({...prev,[threadKey]:a.id})); else setProvider(a.id); pick("Model"); }}>
            {a.name}{a.available ? <ChevronRight size={16} /> : <small>{a.reason}</small>}
          </button>)}
          {picker === "Model" && <>
            <div className="modelSettings">
              <button type="button" className="modelAgent" disabled={!!conversation?.review || conversation?.status === "running"} onClick={() => pick("Agent")}>
                <span><small>Agent</small>{providers.find((provider) => provider.id === agentId)?.name ?? "Choose agent"}</span>
                <span aria-hidden="true">?</span>
              </button>
              {!["gateway","kilo","opencode"].includes(agentId) && <label>Task approval <select value={permission}
                onChange={event => setModes({ ...modes, [threadKey]: event.target.value })}>
                <option value="ask">Ask every time</option>
                <option value="smart">Smart approval</option>
                <option value="trust">Trust this session</option>
                {["opencode","kilo"].includes(agentId) && <option value="tools">Review tools</option>}
              </select></label>}
              {["gateway","kilo","opencode"].includes(agentId) && <>
                <fieldset className="accessOptions">
                  <legend>Project access</legend>
                  {[
                    ["chat", "Chat only", "Answer questions without opening files"],
                    ["read", "Read files", "Inspect and explain project files"],
                    ["create", "Create files", "Add files without replacing existing files"],
                    ["development", "Edit files and run tests", "Python and JavaScript in isolated Docker"],
                    ["advanced", "Edit, test and check syntax", "Development access with syntax checks"],
                  ].slice(0, ceiling + 1).map(([value, title, detail]) =>
                    <label key={value} className="accessOption">
                      <input type="radio" name="project-access" value={value} checked={access === value}
                        onChange={() => setFileModes({ ...fileModes, [threadKey]: value })} />
                      <span>{title}<small>{detail}</small></span>
                      {access === value && <Check size={16} aria-hidden="true" />}
                    </label>
                  )}
                </fieldset>
                <small className="accessNote">Each file or test action requires approval. Approved reads share file contents with the selected provider.</small>
              </>}
            </div>
            {!["gateway","kilo"].includes(agentId) && ["", ...models].map((name) => <button key={name} disabled={!!conversation?.review} onClick={() => {
              setModelChoices((prev) => ({ ...prev, [modelKey]: name })); sheet.current?.close();
            }}>{name.replace(/^(opencode|kilo)\//, "") || (["kilo","gateway"].includes(agentId) ? "Kilo Auto (free)" : "Provider default")}{name === model && <Check size={16} />}</button>)}
            {!["gateway","kilo"].includes(agentId) && <button disabled={!!conversation?.review} onClick={() => {
              const value = window.prompt("Provider model ID", model)?.trim();
              if (!value) return;
              if (!/^[a-zA-Z0-9][a-zA-Z0-9._:/-]{0,149}$/.test(value)) return window.alert("Invalid model ID");
              setModelChoices((prev) => ({ ...prev, [modelKey]: value })); sheet.current?.close();
            }}>Custom model ID…</button>}
          </>}
          {picker === "Options" && <>
            <button onClick={() => { sheet.current?.close(); setProject(""); openThread(""); }}><SquarePen size={16} />New thread</button>
            <button onClick={() => pick(agentId ? "Model" : "Agent")}>Agent and model <ChevronRight size={16} /></button>
            <button onClick={() => { setImportProject(conversation?.project || project); setImportProvider(agentId); setImportNativeId(""); setImportTitle(""); setImportError(""); scanSessions(); pick("Import"); }}>
              Import existing session <ChevronRight size={16} />
            </button>
            {conversation?.can_continue && conversation.status !== "running" && (
              <button onClick={() => {
                sheet.current?.close();
                write(lastRequest);
              }}>Continue conversation <ChevronRight size={16} /></button>
            )}
            {conversation && ["rename", "pinned", "archived", "delete"].map((action, i) =>
              <button key={action} disabled={action === "delete" && (conversation.status === "running" || !!conversation.queue?.length)}
                onClick={() => { sheet.current?.close(); editThread(action); if (action === "delete") showChat(false); }}>
                {["Rename", conversation.pinned ? "Unpin" : "Pin", conversation.archived ? "Restore" : "Archive", "Delete"][i]}
              </button>)}
          </>}
        </section>
      </dialog>

      <dialog className="pairPanel" aria-labelledby="pairTitle" ref={dialog} onCancel={close}>
        <div className="pairHead">
          <button className="iconbtn" aria-label="Back" onClick={close}><ArrowLeft/></button>
          <strong id="pairTitle">Add environment</strong>
          <button className="iconbtn" aria-label="Confirm pairing" form="pairForm" disabled={busy || !/^\d{6}$/.test(code)}><Check/></button>
        </div>
        <div className="scanner">
          {scan ? (
            <div>
              <video ref={video} muted playsInline />
              <button type="button" onClick={() => setScan(false)}>Stop scanning</button>
            </div>
          ) : (
            <button onClick={() => setScan(true)}><QrCode size={38} />Tap to scan</button>
          )}
          <p>Scan the QR code shown by AnyHelp on your laptop.</p>
        </div>
        <form id="pairForm" onSubmit={(e) => { e.preventDefault(); void approve(); }}>
          <label htmlFor="pairInput">Or enter a code or pairing link</label>
          <div className="pairInput"><Link2 size={20}/>
            <input id="pairInput" autoComplete="off" autoCapitalize="none" spellCheck={false}
              value={code} placeholder="6-digit code or link" onChange={e=>{setCode(pairingValue(e.target.value));fail("");}}/>
          </div>
          {code && !/^\d{6}$/.test(code) && <small>Enter all six digits or paste the complete link.</small>}
          <button className="submit" disabled={busy || (!!session && !/^\d{6}$/.test(code))}>
            <Plus size={16} />
            {busy ? "Pairing…" : session ? "Add environment" : "Sign in to pair"}
          </button>
        </form>
        {pair && error === "Not allowed" && session ? (
          <div role="alert">
            <p>AnyHelp could not verify access for {session.user.email}. Sign in again with an account allowed on this laptop.</p>
            <button className="secondary" type="button" onClick={login}>Choose Google account</button>
          </div>
        ) : pair && error && <p role="alert">{error}</p>}
      </dialog>
      {!pair && error && (
        <div role="alert" className="toast">
          {error}
          <button aria-label="Dismiss" onClick={() => fail("")}><X size={16} /></button>
        </div>
      )}
    </div>
  );
}
function CodeBlock({children}:{children?:React.ReactNode}) {
  const ref = useRef<HTMLPreElement>(null);
  const [label,setLabel] = useState("Copy code");
  return <div className="snippet"><button onClick={async()=>{
    try { await navigator.clipboard.writeText(ref.current?.textContent ?? ""); setLabel("Copied"); }
    catch {setLabel("Select code to copy");}
    setTimeout(()=>setLabel("Copy code"),1800);
  }}>{label}</button><pre ref={ref}>{children}</pre></div>
}
function duration(s:number) {
  return s<60 ? s.toFixed(1)+"s" : Math.floor(s/60)+"m "+Math.floor(s%60)+"s";
}
function usd(n:number) {
  return n>0 && n<0.0001 ? "<$0.0001" : "$"+n.toFixed(4);
}
function Usage({threads,open,logs,online,limits}:{limits:{used:number;minutes?:number;reset?:number}[];threads:Conversation[];open:(id:string)=>void;logs:string[];online:boolean}) {
  const [project,setProject]=useState("");
  const [provider,setProvider]=useState("");
  const [status,setStatus]=useState("");
  const [days,period]=useState(30);
  const [limitTab,showLimits]=useState(false);
  const [now,setNow]=useState(()=>Date.now());
  useEffect(()=>{const timer=setInterval(()=>setNow(Date.now()),60000);return ()=>clearInterval(timer)},[]);
  const [metric,choose]=useState<"seconds"|"tokens"|"cost">("seconds");
  const all=threads.flatMap(t=>(t.runs??[]).map(r=>({...r,thread:t})));
  const rows=all.filter(r=>(!days||r.at*1000>=now-days*86400000)&&(!status||r.status===status)&&(!project||r.thread.project===project)&&(!provider||r.provider===provider)).sort((a,b)=>b.at-a.at);
  const known=rows.filter(r=>r[metric]!=null);
  const format=(n:number)=>metric==="seconds"?duration(n):metric==="cost"?usd(n):n.toLocaleString();
  const groups=new Map<string,number>();
  for(const r of known){
    const name=(project?r.model||r.provider||"Unknown model":r.thread.project);
    groups.set(name,(groups.get(name)??0)+(r[metric]??0));
  }
  const max=Math.max(...groups.values(),0.000001);
  return <section className="activity"><div className="usage">
    <div className="metrics">{(["cost","tokens","seconds","limits"] as const).map((m,i)=><button key={m} aria-pressed={limitTab?m==="limits":metric===m} onClick={()=>{showLimits(m==="limits");if(m!=="limits")choose(m)}}>{["Cost","Tokens","Time","Limits"][i]}</button>)}</div>
    {!limitTab && <div className="metrics ranges">{[1,7,30,90,0].map(n=><button key={n} aria-pressed={days===n} onClick={()=>period(n)}>{n===1?"24h":n?n+"d":"All"}</button>)}</div>}
    {!online&&!threads.length?<p className="usageEmpty">Connect an environment to see usage.</p>:limitTab?<section className="summary"><b>Codex limits</b>
      {!limits.length && <p>No limits reported. Run a Codex Smart turn to refresh.</p>}
      {limits.map((w,i)=><div className="breakdown" key={i}>{w.minutes ? w.minutes/60+"h window" : "Usage"} - {w.used}% used
        <meter min="0" max="100" value={w.used}/>{w.reset&&<small>Resets {new Date(w.reset*1000).toLocaleString()}</small>}</div>)}
    </section>:<>
    <div className="scope">
      <select aria-label="Project" value={project} onChange={e=>setProject(e.target.value)}><option value="">All projects</option>
        {[...new Set(threads.map(t=>t.project))].map(p=><option key={p}>{p}</option>)}</select>
      <select aria-label="Provider" value={provider} onChange={e=>setProvider(e.target.value)}><option value="">All providers</option>
        {[...new Set(all.map(r=>r.provider))].map(p=>p&&<option key={p}>{p}</option>)}</select>
    </div>
    <div className="scope"><select aria-label="Run status" value={status} onChange={e=>setStatus(e.target.value)}><option value="">All outcomes</option>{[...new Set(all.map(r=>r.status))].map(s=><option key={s}>{s}</option>)}</select></div>
    <div className="summary"><strong>{known.length?format(known.reduce((n,r)=>n+(r[metric]??0),0)):"—"}</strong>
    <small>{known.length} of {rows.length} finished runs with data · {days===1?"24h":days?days+" days":"All time"}</small>
    {[...groups].sort((a,b)=>b[1]-a[1]).map(([name,n])=><div key={name} className="breakdown"><div>{name}<span>{format(n)}</span></div><meter min={0} max={max} value={n}/></div>)}
    </div>
    <small>Saved threads on this laptop. Missing usage is excluded. Costs are provider reports in USD, not invoices.</small>
    <h3>Recent runs</h3>
    {threads.filter(t=>!status&&["running","waiting for approval","cancelling"].includes(t.status)&&(!project||project===t.project)&&(!provider||provider===t.provider)).map(t=><button key={t.id} className="run" onClick={()=>open(t.id)}>{t.title}<small>{t.project} · {t.status}</small></button>)}
    {!rows.length&&<p>No finished runs for this selection.</p>}
    {rows.map((r,i)=><button key={i} className="run" onClick={()=>open(r.thread.id)}>
      <b>{r.thread.title}</b><small>{r.thread.project} · {r.provider||"Unrecorded agent"} {r.model} · {new Date(r.at*1000).toLocaleString()}</small>
      <span>{r.status} · {duration(r.seconds)} · {r.tokens?.toLocaleString()??"—"} tokens · {r.cost==null?"—":usd(r.cost)}</span>
    </button>)}
    </>}
    <details><summary>Connection history</summary>{logs.slice(-30).reverse().map((line,i)=><p key={i}>{line}</p>)}</details>
  </div></section>
}
