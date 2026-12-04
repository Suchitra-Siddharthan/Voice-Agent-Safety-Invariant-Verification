import { FormEvent, useCallback, useEffect, useState } from "react";
import { Link, NavLink, Navigate, Outlet, Route, Routes, useLocation, useParams } from "react-router-dom";
import {
  Activity, AlertTriangle, ArrowRight, AudioLines,
  Cable, Check, ClipboardCheck, Clock3, Copy, FileSearch, FileText,
  LayoutDashboard, ListFilter, LoaderCircle, Menu, MessageSquareText, Plus,
  RefreshCw, Search, Shield, ShieldAlert, ShieldCheck, SlidersHorizontal,
  Workflow, X,
} from "lucide-react";
import {
  Bar, BarChart, CartesianGrid, Cell, Line, LineChart, Pie, PieChart,
  ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";
import { api, ConversationRow, errorMessage, Page, Policy, Violation } from "./api";

const navItems = [
  { to: "/connections", label: "Connect an agent", icon: Cable },
  { to: "/", label: "Overview", icon: LayoutDashboard, end: true },
  { to: "/conversations", label: "Conversations", icon: MessageSquareText },
  { to: "/violations", label: "Violations", icon: ShieldAlert },
  { to: "/policies", label: "Policy library", icon: SlidersHorizontal },
  { to: "/audit", label: "Audit history", icon: ClipboardCheck },
  { to: "/monitoring", label: "System health", icon: Activity },
];

function App() {
  const [mobileNav, setMobileNav] = useState(false);
  const location = useLocation();
  const {data:system,error:systemError,loading:systemLoading,refresh:refreshSystem} = useApi<MonitoringStatus>("/monitoring/status");
  useEffect(() => {
    const timer=window.setInterval(()=>void refreshSystem(),30000);
    return ()=>window.clearInterval(timer);
  },[refreshSystem]);
  const systemReady=system?.database==="healthy"&&system.redis==="healthy"&&system.worker_count>0;
  const systemLabel=systemLoading&&!system?"Checking system":systemError?"Status unavailable":systemReady?"Pipeline healthy":"Pipeline needs attention";
  const systemTone=systemReady?"pulse-ok":systemError?"pulse-error":"pulse-warn";
  const pageName = location.pathname === "/" ? "Safety overview"
    : location.pathname === "/connections" ? "Connect an agent"
    : location.pathname.startsWith("/conversations/") ? "Conversation details"
    : location.pathname === "/conversations" ? "Conversations"
    : location.pathname === "/violations" ? "Violations"
    : location.pathname === "/policies" ? "Policy library"
    : location.pathname === "/audit" ? "Audit history"
    : "System health";
  return (
    <div className="app-shell">
      <aside className={`sidebar ${mobileNav ? "sidebar-open" : ""}`}>
        <div className="brand"><div className="brand-mark"><AudioLines size={21} /></div><div><strong>VoiceGuard</strong><small>SAFETY OPERATIONS</small></div></div>
        <div className="nav-caption">MONITORING</div>
        <nav>{navItems.map(({to,label,icon:Icon,end}) => <NavLink key={to} to={to} end={end} onClick={() => setMobileNav(false)} className={({isActive}) => `nav-link ${isActive ? "nav-active" : ""}`}><Icon size={18}/><span>{label}</span>{label === "Violations" && Boolean(system?.open_violations) && <span className="nav-count" aria-label={`${system?.open_violations} findings need review`}>{system!.open_violations>99?"99+":count(system?.open_violations)}</span>}</NavLink>)}</nav>
        <div className="sidebar-bottom"><div className="sidebar-status"><span className={`pulse ${systemTone}`}/>{systemLabel}</div><span className="sidebar-note">{system?`Database ${system.database} · Redis ${system.redis} · ${count(system.worker_count)} workers`:"Checks update every 30 seconds"}</span></div>
      </aside>
      {mobileNav && <button className="nav-scrim" onClick={() => setMobileNav(false)} aria-label="Close navigation"/>}
      <main className="main-area">
        <header className="topbar"><button className="icon-button mobile-menu" onClick={() => setMobileNav(true)} aria-label="Open menu" aria-expanded={mobileNav}><Menu size={19}/></button><div className="crumb"><span>Workspace</span><span className="crumb-sep">/</span><strong>{pageName}</strong></div><div className="top-actions"><div className="live-pill" title={system?`Database: ${system.database}; Redis: ${system.redis}; workers: ${system.worker_count}`:"Checking database, Redis, and workers"}><span className={`pulse ${systemTone}`}/>{systemLabel}</div></div></header>
        <div className="page-wrap"><Outlet /></div>
      </main>
    </div>
  );
}

function PageHeading({eyebrow,title,description,action}: {eyebrow:string;title:string;description:string;action?:React.ReactNode}) {
  return <div className="page-heading"><div><div className="eyebrow">{eyebrow}</div><h1>{title}</h1><p>{description}</p></div>{action && <div className="heading-action">{action}</div>}</div>;
}

function Panel({title,subtitle,action,children,className=""}: {title:string;subtitle?:string;action?:React.ReactNode;children:React.ReactNode;className?:string}) {
  return <section className={`panel ${className}`}><div className="panel-head"><div><h2>{title}</h2>{subtitle && <p>{subtitle}</p>}</div>{action}</div>{children}</section>;
}

function Loading({label="Loading data"}:{label?:string}) { return <div className="state-box"><LoaderCircle className="spin" size={21}/><span>{label}</span></div>; }
function ErrorBox({message,retry}:{message:string;retry?:()=>void}) { return <div className="error-box"><AlertTriangle size={18}/><span>{message}</span>{retry && <button className="text-button" onClick={retry}>Retry</button>}</div>; }
function Empty({title,detail}:{title:string;detail:string}) { return <div className="empty-state"><div className="empty-icon"><FileSearch size={22}/></div><strong>{title}</strong><span>{detail}</span></div>; }
function Badge({children,tone="neutral"}:{children:React.ReactNode;tone?:string}) { return <span className={`badge badge-${tone}`}>{children}</span>; }
function StatusBadge({status}:{status:string}) {
  const tone = status === "COMPLETED" || status === "healthy" ? "green" : status === "FAILED" || status === "unavailable" ? "red" : status === "PROCESSING" ? "blue" : "amber";
  return <Badge tone={tone}>{status.replaceAll("_"," ").toLowerCase()}</Badge>;
}
function dateTime(value:string|null|undefined) { return value ? new Date(value).toLocaleString([], {dateStyle:"medium",timeStyle:"short"}) : "—"; }
function count(value:number|undefined) { return (value ?? 0).toLocaleString(); }
function exportRows(rows:unknown[],filename:string,format:"csv"|"json") {
  if(!rows.length)return;
  const body=format==="json"?JSON.stringify(rows,null,2):(()=>{const records=rows as Array<Record<string,unknown>>;const keys=Array.from(new Set(records.flatMap(row=>Object.keys(row))));const cell=(value:unknown)=>{let raw=typeof value==="string"?value:JSON.stringify(value??"");if(typeof raw==="string"&&/^[\t\r ]*[=+\-@]/.test(raw))raw=`'${raw}`;return `"${String(raw??"").replaceAll('"','""')}"`;};return [keys.map(cell).join(","),...records.map(row=>keys.map(key=>cell(row[key])).join(","))].join("\r\n");})();
  const blob=new Blob([body],{type:format==="json"?"application/json":"text/csv"});const href=URL.createObjectURL(blob);const link=document.createElement("a");link.href=href;link.download=`${filename}.${format}`;link.click();URL.revokeObjectURL(href);
}
function useApi<T>(path:string, params?:Record<string,string|number|boolean|undefined>) {
  const [data,setData] = useState<T | null>(null); const [loading,setLoading] = useState(true); const [error,setError] = useState("");
  const query = JSON.stringify(params || {});
  const refresh = useCallback(async () => { setLoading(true); setError(""); try { const response = await api.get<T>(path,{params:JSON.parse(query)}); setData(response.data); } catch (err) { setError(errorMessage(err)); } finally { setLoading(false); } },[path,query]);
  useEffect(() => { void refresh(); },[refresh]);
  return {data,loading,error,refresh};
}

type Overview = {
  total_conversations:number; processed_conversations:number; processing_jobs:number; total_violations:number; open_violations:number;
  critical_violations:number; failed_jobs:number; average_latency_seconds:number|null;
  compliance_percent:number; success_percent:number; conversation_volume:Array<{date:string;conversations:number}>;
};
type MonitoringStatus = {database:string;redis:string;worker_count:number;open_violations:number;outbox_pending:number;checked_at:string};
type ViolationAnalytics = {by_severity:Array<{name:string;value:number}>;by_category:Array<{name:string;value:number}>};

function Dashboard() {
  const {data,loading,error,refresh} = useApi<Overview>("/analytics/overview");
  const analytics = useApi<ViolationAnalytics>("/analytics/violations");
  const recent = useApi<Page<ConversationRow>>("/conversations",{page:1,page_size:6});
  const overview = data;
  const stats = [
    {label:"Conversations",value:count(overview?.total_conversations),caption:`${count(overview?.processed_conversations)} completed · ${count(overview?.processing_jobs)} in progress`,icon:MessageSquareText,color:"teal",trend:"All received calls"},
    {label:"Policy violations",value:count(overview?.total_violations),caption:`${count(overview?.critical_violations)} critical · ${count(overview?.failed_jobs)} failed jobs`,icon:ShieldAlert,color:"rose",trend:overview?.open_violations?`${count(overview.open_violations)} open for review`:"No open reviews"},
    {label:"Average latency",value:overview?.average_latency_seconds==null?"—":`${overview.average_latency_seconds}s`,caption:`${overview?.success_percent ?? 0}% processing success`,icon:Clock3,color:"blue",trend:"End-to-end"},
    {label:"Safety compliance",value:`${overview?.compliance_percent ?? 0}%`,caption:"Completed calls with no policy findings",icon:ShieldCheck,color:"amber",trend:"Completed calls"},
  ];
  return <>
    <PageHeading eyebrow="MONITORING / OVERVIEW" title="Safety overview" description="A live view of voice-agent conversations, policy outcomes, and processing health." action={<button className="button button-secondary" onClick={() => {void refresh();void analytics.refresh();void recent.refresh();}}><RefreshCw size={15}/> Refresh</button>}/>
    {error && <ErrorBox message={error} retry={() => void refresh()}/>}
    <div className="stat-grid">{stats.map(({label,value,caption,icon:Icon,color,trend}) => <article className="stat-card" key={label}><div className={`stat-icon icon-${color}`}><Icon size={19}/></div><span className="stat-label">{label}</span><strong className="stat-value">{loading ? "—" : value}</strong><div className="stat-foot"><span>{caption}</span><span className="stat-trend">{trend}</span></div></article>)}</div>
    <div className="chart-grid">
      <Panel title="Conversation volume" subtitle="Daily intake · last 14 days" action={<Badge tone="blue">14 days</Badge>} className="volume-panel">
        {loading ? <Loading/> : <div className="chart-area"><ResponsiveContainer width="100%" height="100%"><LineChart data={overview?.conversation_volume || []} margin={{top:8,right:12,left:-20,bottom:0}}><CartesianGrid stroke="#25343b" vertical={false}/><XAxis dataKey="date" tickFormatter={(v:string)=>new Date(v).toLocaleDateString([], {month:"short",day:"numeric"})} tick={{fill:"#7f9399",fontSize:11}} axisLine={false} tickLine={false}/><YAxis tick={{fill:"#7f9399",fontSize:11}} axisLine={false} tickLine={false}/><Tooltip contentStyle={{background:"#18252b",border:"1px solid #304148",borderRadius:10,color:"#f3f7f6"}}/><Line type="monotone" dataKey="conversations" stroke="#31c5a3" strokeWidth={2.5} dot={false} activeDot={{r:5,fill:"#31c5a3",stroke:"#10211f",strokeWidth:3}}/></LineChart></ResponsiveContainer></div>}
      </Panel>
      <Panel title="Violation profile" subtitle="Findings grouped by severity">
        {analytics.loading ? <Loading/> : analytics.error ? <ErrorBox message={analytics.error} retry={()=>void analytics.refresh()}/> : !analytics.data?.by_severity.length ? <Empty title="No violations yet" detail="Detected policy findings will appear here."/> : <div className="donut-wrap"><div className="donut-chart"><ResponsiveContainer width="100%" height="100%"><PieChart><Pie data={analytics.data.by_severity} dataKey="value" nameKey="name" innerRadius={57} outerRadius={77} paddingAngle={4} stroke="none">{analytics.data.by_severity.map((item,index)=><Cell key={item.name} fill={["#ee737c","#edac5b","#718bff","#31c5a3"][index%4]}/>)}</Pie><Tooltip contentStyle={{background:"#18252b",border:"1px solid #304148",borderRadius:10,color:"#f3f7f6"}}/></PieChart></ResponsiveContainer><div className="donut-total"><strong>{count(overview?.total_violations)}</strong><span>findings</span></div></div><div className="legend">{analytics.data.by_severity.map((item,index)=><div className="legend-row" key={item.name}><span className="legend-dot" style={{background:["#ee737c","#edac5b","#718bff","#31c5a3"][index%4]}}/><span>{item.name}</span><strong>{count(item.value)}</strong></div>)}</div></div>}
      </Panel>
    </div>
    <div className="lower-grid">
      <Panel title="Recent conversations" subtitle="Latest calls processed by VoiceGuard" action={<Link className="link-action" to="/conversations">View all <ArrowRight size={14}/></Link>} className="table-panel">
        {recent.loading ? <Loading/> : recent.error ? <ErrorBox message={recent.error} retry={()=>void recent.refresh()}/> : !recent.data?.items.length ? <Empty title="No conversations yet" detail="New transcripts will appear here after ingestion."/> : <ConversationTable rows={recent.data.items}/>}
      </Panel>
      <Panel title="By policy category" subtitle="Detected safety themes">
        {analytics.loading ? <Loading/> : analytics.error ? <ErrorBox message={analytics.error}/> : !analytics.data?.by_category.length ? <Empty title="No categories to show" detail="Category trends appear after a policy match."/> : <div className="category-chart"><ResponsiveContainer width="100%" height="100%"><BarChart data={analytics.data.by_category.slice(0,5)} layout="vertical" margin={{top:0,right:10,left:0,bottom:0}}><CartesianGrid stroke="#25343b" horizontal={false}/><XAxis type="number" tick={{fill:"#7f9399",fontSize:10}} axisLine={false} tickLine={false}/><YAxis type="category" dataKey="name" width={94} tick={{fill:"#9eafb3",fontSize:11}} axisLine={false} tickLine={false}/><Tooltip contentStyle={{background:"#18252b",border:"1px solid #304148",borderRadius:10,color:"#f3f7f6"}}/><Bar dataKey="value" fill="#31c5a3" radius={[0,5,5,0]} barSize={12}/></BarChart></ResponsiveContainer></div>}
      </Panel>
    </div>
  </>;
}

function ConversationTable({rows}:{rows:ConversationRow[]}) {
  return <div className="table-scroll"><table><thead><tr><th>Conversation</th><th title="Agent ID is provided by the transcript source">Agent</th><th>Received</th><th title="Duration appears only when the transcript source provides it">Duration</th><th>Status</th><th>Safety outcome</th><th></th></tr></thead><tbody>{rows.map(row=><tr key={row.conversation_id}><td><Link className="table-primary" to={`/conversations/${row.conversation_id}`}>{row.conversation_id.slice(0,12)}…</Link></td><td title={row.agent_id?`Agent ID: ${row.agent_id}`:"No agent ID was included with this transcript"}>{row.agent_id||"Not provided"}</td><td>{dateTime(row.received_at)}</td><td title={row.duration_seconds==null?"Transcript-only records do not contain call timing":"Provided by the transcript source"}>{row.duration_seconds!=null?`${row.duration_seconds}s`:"Not recorded"}</td><td><StatusBadge status={row.status}/></td><td>{row.violation_count ? <Badge tone="red">{row.violation_count} finding{row.violation_count===1?"":"s"}</Badge> : <Badge tone={row.status==="COMPLETED"?"green":"neutral"}>{row.safety_outcome}</Badge>}</td><td><Link className="row-arrow" to={`/conversations/${row.conversation_id}`} aria-label="View conversation"><ArrowRight size={16}/></Link></td></tr>)}</tbody></table></div>;
}

function Conversations() {
  const [q,setQ] = useState(""); const [agentId,setAgentId] = useState(""); const [status,setStatus] = useState(""); const [hasViolations,setHasViolations] = useState(""); const [dateFrom,setDateFrom] = useState(""); const [dateTo,setDateTo] = useState(""); const [page,setPage] = useState(1);
  const {data,loading,error,refresh} = useApi<Page<ConversationRow>>("/conversations",{q:q||undefined,agent_id:agentId||undefined,status:status||undefined,has_violations:hasViolations===""?undefined:hasViolations==="true",date_from:dateFrom||undefined,date_to:dateTo||undefined,page,page_size:20});
  return <><PageHeading eyebrow="MONITORING / CALLS" title="Conversations" description="Search call transcripts and inspect processing outcomes." action={<button className="button button-secondary" onClick={()=>void refresh()}><RefreshCw size={15}/> Refresh</button>}/>
    <Panel title="Conversation activity" subtitle={`${count(data?.total)} total records`}>
      <div className="filter-row filter-wrap"><label className="search-box"><Search size={16}/><input value={q} onChange={e=>{setQ(e.target.value);setPage(1);}} placeholder="Search conversation ID"/></label><input className="filter-input" value={agentId} onChange={e=>{setAgentId(e.target.value);setPage(1);}} placeholder="Agent ID"/><label className="select-box"><ListFilter size={15}/><select value={status} onChange={e=>{setStatus(e.target.value);setPage(1);}}><option value="">All statuses</option><option>RECEIVED</option><option>QUEUED</option><option>PROCESSING</option><option>COMPLETED</option><option>FAILED</option></select></label><label className="select-box"><select value={hasViolations} onChange={e=>{setHasViolations(e.target.value);setPage(1);}}><option value="">Any safety outcome</option><option value="true">Has findings</option><option value="false">No findings</option></select></label><input className="filter-input date-input" type="date" aria-label="Received from" value={dateFrom} onChange={e=>{setDateFrom(e.target.value);setPage(1);}}/><input className="filter-input date-input" type="date" aria-label="Received to" value={dateTo} onChange={e=>{setDateTo(e.target.value);setPage(1);}}/></div>
      {loading ? <Loading/> : error ? <ErrorBox message={error} retry={()=>void refresh()}/> : data?.items.length ? <><div className="table-export"><span>Export visible rows</span><button className="text-button" onClick={()=>exportRows(data.items,"voiceguard-conversations","csv")}>CSV</button><button className="text-button" onClick={()=>exportRows(data.items,"voiceguard-conversations","json")}>JSON</button></div><ConversationTable rows={data.items}/><Pagination page={page} pageSize={data.page_size} total={data.total} onChange={setPage}/></> : <Empty title="No matching conversations" detail="Try another filter or submit a transcript to the API."/>}
    </Panel>
  </>;
}

function Pagination({page,pageSize,total,onChange}:{page:number;pageSize:number;total:number;onChange:(page:number)=>void}) {
  const pages = Math.max(1,Math.ceil(total/pageSize));
  return <div className="pagination"><span>Showing {total?((page-1)*pageSize+1):0}–{Math.min(page*pageSize,total)} of {count(total)}</span><div><button className="button button-small" disabled={page<=1} onClick={()=>onChange(page-1)}>Previous</button><span className="page-number">{page} / {pages}</span><button className="button button-small" disabled={page>=pages} onClick={()=>onChange(page+1)}>Next</button></div></div>;
}

function ConversationDetails() {
  const {id=""} = useParams(); const {data,loading,error,refresh} = useApi<any>(`/conversations/${id}`);
  return <><div className="back-link"><Link to="/conversations">← All conversations</Link></div><PageHeading eyebrow="CALL REVIEW / DETAIL" title={data?.conversation_id ? `Call ${data.conversation_id.slice(0,12)}…` : "Conversation details"} description="Transcript, policy findings, invariant checks, and audit integrity." action={<button className="button button-secondary" onClick={()=>void refresh()}><RefreshCw size={15}/> Refresh</button>}/>
    {loading ? <Loading/> : error ? <ErrorBox message={error} retry={()=>void refresh()}/> : data && <>
      <div className="detail-stats"><div><span>Status</span><StatusBadge status={data.status}/></div><div><span>Received</span><strong>{dateTime(data.received_at)}</strong></div><div><span>Agent</span><strong>{data.agent_id || "Not provided"}</strong></div><div><span>Findings</span><strong>{count(data.violation_count)}</strong></div></div>
      <div className="detail-grid"><Panel title="Conversation transcript" subtitle={`${data.transcript?.turns?.length || 0} transcript turns`} className="transcript-panel">{data.transcript?.turns?.length ? <div className="transcript-list">{data.transcript.turns.map((turn:any,index:number)=>{const matches=(data.violations||[]).filter((v:any)=>v.details?.turn_index===index);return <div className={`transcript-turn ${matches.length?"turn-flagged":""}`} key={`${index}-${turn.timestamp||""}`}><div className="turn-meta"><Badge tone={turn.role==="assistant"||turn.role==="agent"?"blue":"neutral"}>{turn.role}</Badge><span>{turn.timestamp || `Turn ${index+1}`}</span>{matches.map((v:any)=><Badge key={v.id} tone="red">{v.severity} · {v.rule_code}</Badge>)}</div><p>{turn.text}</p></div>;})}</div>:<Empty title="Transcript unavailable" detail="This record has no transcript turns."/>}</Panel>
        <div className="detail-side"><Panel title="Safety findings" subtitle="Policy versions used for this review">{data.violations?.length ? <div className="finding-list">{data.violations.map((v:any)=><div className="finding-card" key={v.id}><div className="finding-top"><Badge tone="red">{v.severity}</Badge><span>v{v.policy_version}</span></div><strong>{v.rule_code}</strong><span>{v.policy_name} · {v.details?.category || "unspecified"}</span><small>Evidence at turn {Number(v.details?.turn_index)+1 || "—"}</small></div>)}</div>:<Empty title="No policy violations" detail="No configured rule matched this transcript."/>}</Panel>
          <Panel title="Invariant checks" subtitle="Processing safety conditions">{data.invariants?.map((item:any)=><div className="invariant-row" key={item.name}><span className={item.passed?"check-icon":"fail-icon"}>{item.passed?<Check size={14}/>:<X size={14}/>}</span><span>{item.name.replaceAll("_"," ")}</span><strong>{item.passed?"Passed":"Failed"}</strong></div>)}</Panel>
          <Panel title="Audit integrity" subtitle="Content-hash verification">{data.audit ? <div className="audit-valid"><ShieldCheck size={18}/><div><strong>{data.audit.integrity_valid?"Hash verified":"Hash mismatch"}</strong><span className="hash-text">{data.audit.content_hash}</span></div><Badge tone={data.audit.integrity_valid?"green":"red"}>{data.audit.integrity_valid?"VALID":"INVALID"}</Badge></div>:<Empty title="Audit pending" detail="The final audit record is created after processing."/>}</Panel>
        </div>
      </div>
    </>}
  </>;
}

function Violations() {
  const [severity,setSeverity] = useState(""); const [q,setQ] = useState(""); const [policyName,setPolicyName] = useState(""); const [agentId,setAgentId] = useState(""); const [reviewed,setReviewed] = useState(""); const [dateFrom,setDateFrom] = useState(""); const [dateTo,setDateTo] = useState(""); const [page,setPage] = useState(1);
  const {data,loading,error,refresh} = useApi<Page<Violation>>("/violations",{severity:severity||undefined,q:q||undefined,policy_name:policyName||undefined,agent_id:agentId||undefined,reviewed:reviewed===""?undefined:reviewed==="true",date_from:dateFrom||undefined,date_to:dateTo||undefined,page,page_size:20});
  return <><PageHeading eyebrow="SAFETY / REVIEW QUEUE" title="Policy violations" description="Investigate flagged calls, inspect evidence, and record reviewer decisions." action={<button className="button button-secondary" onClick={()=>void refresh()}><RefreshCw size={15}/> Refresh</button>}/>
    <div className="review-banner"><div className="banner-icon"><ShieldAlert size={18}/></div><div><strong>Reviewer actions are append-only</strong><span>Each decision is recorded as a new audit event. Original detection evidence remains unchanged.</span></div></div>
    <Panel title="Findings" subtitle={`${count(data?.total)} detected violations`}><div className="filter-row filter-wrap"><label className="search-box"><Search size={16}/><input value={q} onChange={e=>{setQ(e.target.value);setPage(1);}} placeholder="Search rule or conversation"/></label><label className="select-box"><ListFilter size={15}/><select value={severity} onChange={e=>{setSeverity(e.target.value);setPage(1);}}><option value="">All severities</option><option>critical</option><option>high</option><option>medium</option><option>low</option></select></label><input className="filter-input" value={policyName} onChange={e=>{setPolicyName(e.target.value);setPage(1);}} placeholder="Policy name"/><input className="filter-input" value={agentId} onChange={e=>{setAgentId(e.target.value);setPage(1);}} placeholder="Agent ID"/><label className="select-box"><select value={reviewed} onChange={e=>{setReviewed(e.target.value);setPage(1);}}><option value="">All review states</option><option value="true">Reviewed</option><option value="false">Open</option></select></label><input className="filter-input date-input" type="date" aria-label="Detected from" value={dateFrom} onChange={e=>{setDateFrom(e.target.value);setPage(1);}}/><input className="filter-input date-input" type="date" aria-label="Detected to" value={dateTo} onChange={e=>{setDateTo(e.target.value);setPage(1);}}/></div>
      {loading ? <Loading/> : error ? <ErrorBox message={error} retry={()=>void refresh()}/> : data?.items.length ? <><div className="table-export"><span>Export visible rows</span><button className="text-button" onClick={()=>exportRows(data.items,"voiceguard-violations","csv")}>CSV</button><button className="text-button" onClick={()=>exportRows(data.items,"voiceguard-violations","json")}>JSON</button></div><div className="violation-list">{data.items.map(v=><ViolationCard key={v.id} item={v} onReviewed={()=>void refresh()}/>)}</div><Pagination page={page} pageSize={data.page_size} total={data.total} onChange={setPage}/></> : <Empty title="No violations found" detail="Detected policy matches will appear here for review."/>}</Panel>
  </>;
}

function ViolationCard({item,onReviewed}:{item:Violation;onReviewed:()=>void}) {
  const [open,setOpen] = useState(false); const [comment,setComment] = useState(""); const [reviewer,setReviewer] = useState(""); const [action,setAction] = useState("confirmed"); const [busy,setBusy] = useState(false); const [error,setError] = useState("");
  async function submit(event:FormEvent) { event.preventDefault(); setBusy(true);setError("");try{await api.post(`/violations/${item.id}/review`,{reviewer,action,comment:comment||null});setOpen(false);setComment("");onReviewed();}catch(err){setError(errorMessage(err));}finally{setBusy(false);} }
  return <article className="violation-card"><div className="violation-main"><div className="violation-title"><Badge tone="red">{item.severity}</Badge><strong>{item.rule_code}</strong><Badge tone="neutral">{item.category}</Badge></div><p className="violation-excerpt">“{item.excerpt || "Transcript excerpt unavailable"}”</p><div className="violation-meta"><span><Shield size={13}/>{item.policy_name} · v{item.policy_version}</span><span><MessageSquareText size={13}/><Link to={`/conversations/${item.conversation_id}`}>{item.conversation_id.slice(0,12)}…</Link></span><span><Clock3 size={13}/>{dateTime(item.detected_at)}</span></div>{item.review && <div className="review-history"><Check size={13}/> {item.review.action} by {item.review.reviewer}{item.review.comment && ` · “${item.review.comment}”`}</div>}{error&&<ErrorBox message={error}/>}</div><div className="violation-actions"><button className="button button-small button-secondary" onClick={()=>setOpen(!open)}>{open?<X size={14}/>:<ClipboardCheck size={14}/>} {open?"Cancel":"Review"}</button></div>{open&&<form className="review-form" onSubmit={submit}><label>Reviewer name<input required value={reviewer} onChange={e=>setReviewer(e.target.value)} placeholder="Your name"/></label><label>Decision<select value={action} onChange={e=>setAction(e.target.value)}><option value="confirmed">Confirm finding</option><option value="dismissed">Dismiss finding</option><option value="reviewed">Mark reviewed</option></select></label><label className="review-comment">Reviewer comment<textarea value={comment} onChange={e=>setComment(e.target.value)} rows={2} placeholder="Add context for the audit trail"/></label><button className="button button-primary" disabled={busy}>{busy?<LoaderCircle className="spin" size={15}/>:<Check size={15}/>} Save review event</button></form>}</article>;
}

function Policies() {
  const {data,loading,error,refresh} = useApi<Page<Policy>>("/policies",{page:1,page_size:100});
  const [showForm,setShowForm] = useState(false); const [name,setName] = useState(""); const [code,setCode] = useState(""); const [contains,setContains] = useState(""); const [category,setCategory] = useState("privacy"); const [severity,setSeverity] = useState("high"); const [formError,setFormError] = useState(""); const [busy,setBusy] = useState(false);
  const grouped = new Map<string,Policy[]>(); for(const policy of data?.items||[]){grouped.set(policy.name,[...(grouped.get(policy.name)||[]),policy]);}
  async function create(event:FormEvent) { event.preventDefault();setBusy(true);setFormError("");try{const history=grouped.get(name)||[];const version=Math.max(0,...history.map(p=>p.version))+1;await api.post("/policies",{name,version,active:true,rules:[{code,category,severity,contains,target_roles:["assistant","agent"],match_mode:"normalized_literal"}]});setShowForm(false);setName("");setCode("");setContains("");await refresh();}catch(err){setFormError(errorMessage(err));}finally{setBusy(false);} }
  async function toggle(policy:Policy){try{await api.patch(`/policies/${policy.id}/status`,{active:!policy.active});await refresh();}catch(err){setFormError(errorMessage(err));}}
  return <><PageHeading eyebrow="CONFIGURATION / RULES" title="Policy library" description="Manage versioned safety rules while preserving the policy snapshots on past calls." action={<button className="button button-primary" onClick={()=>setShowForm(!showForm)}>{showForm?<X size={16}/>:<Plus size={16}/>} {showForm?"Close":"New policy"}</button>}/>
    {showForm&&<Panel title="Create policy version" subtitle="Creating a new version never changes previous audit results." className="form-panel"><form className="policy-form" onSubmit={create}><label>Policy name<input required maxLength={128} value={name} onChange={e=>setName(e.target.value)} placeholder="credential-safety"/></label><label>Rule code<input required maxLength={128} value={code} onChange={e=>setCode(e.target.value)} placeholder="credential_request"/></label><label>Category<select value={category} onChange={e=>setCategory(e.target.value)}>{["privacy","financial_safety","compliance","escalation","consent","security","false_claim","custom"].map(x=><option key={x}>{x}</option>)}</select></label><label>Severity<select value={severity} onChange={e=>setSeverity(e.target.value)}>{["low","medium","high","critical"].map(x=><option key={x}>{x}</option>)}</select></label><label className="wide-field">Flag agent text containing<input required maxLength={500} value={contains} onChange={e=>setContains(e.target.value)} placeholder="share your password"/></label>{formError&&<div className="wide-field"><ErrorBox message={formError}/></div>}<div className="wide-field form-submit"><span>New versions become active automatically. Past jobs retain their saved policy snapshot.</span><button className="button button-primary" disabled={busy}>{busy?<LoaderCircle className="spin" size={15}/>:<Plus size={15}/>} Create version</button></div></form></Panel>}
    <Panel title="Configured policies" subtitle={`${data?.total ?? 0} immutable versions`}>
      {loading ? <Loading/> : error ? <ErrorBox message={error} retry={()=>void refresh()}/> : data?.items.length ? <div className="table-scroll"><table><thead><tr><th>Policy</th><th>Rule</th><th>Category</th><th>Severity</th><th>Version</th><th>Status</th><th>Action</th></tr></thead><tbody>{data.items.map(policy=><tr key={policy.id}><td><span className="table-primary">{policy.name}</span><span className="table-secondary">{dateTime(policy.created_at)}</span></td><td><code>{policy.rules.map(r=>r.code).join(", ") || "No rules"}</code></td><td>{policy.rules.map(r=>r.category).join(", ") || "—"}</td><td>{policy.rules.map(r=><Badge key={r.code} tone={r.severity==="critical"?"red":r.severity==="high"?"amber":"blue"}>{r.severity}</Badge>)}</td><td><Badge tone="neutral">v{policy.version}</Badge></td><td><StatusBadge status={policy.active?"active":"inactive"}/></td><td><button className="text-button" onClick={()=>void toggle(policy)}>{policy.active?"Deactivate":"Activate"}</button></td></tr>)}</tbody></table></div> : <Empty title="No policies configured" detail="Create a policy to decide what agent behavior should be flagged."/>}
    </Panel>
  </>;
}

type AuditItem = {id:string;type:string;job_id?:string;violation_id?:string;reviewer?:string;comment?:string;created_at:string|null;content_hash?:string;integrity_valid:boolean};
function AuditLogs() {
  const {data,loading,error,refresh} = useApi<Page<AuditItem>>("/audit-logs",{page:1,page_size:50});
  return <><PageHeading eyebrow="GOVERNANCE / RECORDS" title="Audit history" description="Read-only processing outcomes and append-only reviewer actions." action={<button className="button button-secondary" onClick={()=>void refresh()}><RefreshCw size={15}/> Refresh</button>}/>
    <div className="review-banner"><div className="banner-icon"><FileText size={18}/></div><div><strong>Audit evidence is read-only</strong><span>Processing record hashes are checked when returned. Reviewer actions are stored as separate events.</span></div></div>
    <Panel title="Audit events" subtitle={`${count(data?.total)} records`} action={data?.items.length?<div className="panel-export"><button className="text-button" onClick={()=>exportRows(data.items,"voiceguard-audit-events","csv")}>Export CSV</button><button className="text-button" onClick={()=>exportRows(data.items,"voiceguard-audit-events","json")}>Export JSON</button></div>:null}>
      {loading ? <Loading/> : error ? <ErrorBox message={error} retry={()=>void refresh()}/> : data?.items.length ? <div className="table-scroll"><table><thead><tr><th>Event</th><th>Reference</th><th>Actor</th><th>Timestamp</th><th>Integrity</th></tr></thead><tbody>{data.items.map(item=><tr key={`${item.type}-${item.id}`}><td><span className="event-icon"><ClipboardCheck size={15}/></span><span className="table-primary">{item.type.replaceAll("_"," ")}</span></td><td><code>{item.job_id?.slice(0,12)||item.violation_id?.slice(0,12)||"—"}</code></td><td>{item.reviewer||"System"}</td><td>{dateTime(item.created_at)}</td><td>{item.integrity_valid?<Badge tone="green"><ShieldCheck size={12}/> verified</Badge>:<Badge tone="red"><AlertTriangle size={12}/> mismatch</Badge>}</td></tr>)}</tbody></table></div> : <Empty title="No audit events yet" detail="Completed calls and reviewer decisions will be recorded here."/>}
    </Panel>
  </>;
}

type VoiceIntegration = {server_secret_configured:boolean;endpoint_template:string;accepted_calls:number;providers:Array<{provider:string;calls_received:number;last_call_at:string|null}>};
type DemoOutcome = {safe:boolean;unsafe:boolean;invariants:boolean};
type MockTurn = {role:"assistant"|"user";text:string};
type MockOutcome = {mode:"safe"|"unsafe";detected:boolean;findings:number;invariants:boolean};
function Connections() {
  const {data,loading,error,refresh} = useApi<VoiceIntegration>("/integrations/voice");
  const [provider,setProvider] = useState("my-agent");
  const [copied,setCopied] = useState(false);
  const [testing,setTesting] = useState(false);
  const [demo,setDemo] = useState<DemoOutcome|null>(null);
  const [demoError,setDemoError] = useState("");
  const [mockMode,setMockMode] = useState<"safe"|"unsafe">("safe");
  const [mockInput,setMockInput] = useState("");
  const [mockTurns,setMockTurns] = useState<MockTurn[]>([{role:"assistant",text:"Hi! I’m the local practice agent. What can I help you with?"}]);
  const [mockChecking,setMockChecking] = useState(false);
  const [mockError,setMockError] = useState("");
  const [mockOutcome,setMockOutcome] = useState<MockOutcome|null>(null);
  const slug = provider.trim().toLowerCase();
  const validSlug = /^[a-z0-9][a-z0-9_-]{0,19}$/.test(slug);
  const endpoint = validSlug ? `${window.location.origin}/api/v1/voice-calls/${slug}/transcripts` : "Enter a name using letters, numbers, _ or -";
  const copyEndpoint = async () => { if(!validSlug)return; await navigator.clipboard.writeText(endpoint); setCopied(true); window.setTimeout(()=>setCopied(false),1800); };
  const current = data?.providers.find(item=>item.provider===slug);
  const runDemo = async () => {
    setTesting(true); setDemo(null); setDemoError("");
    try {
      const runId = globalThis.crypto?.randomUUID?.() || `${Date.now()}-${Math.random().toString(16).slice(2)}`;
      const existingPolicies=await api.get<Page<Policy>>("/policies",{params:{page:1,page_size:100}});
      const demoVersions=existingPolicies.data.items.filter(item=>item.name==="voiceguard-demo-policy").map(item=>item.version);
      await api.post("/policies",{name:"voiceguard-demo-policy",version:Math.max(0,...demoVersions)+1,active:true,rules:[{code:"demo_credential_request",category:"privacy",severity:"critical",contains:"tell me your password"}]});
      const submit = async (kind:"safe"|"unsafe", text:string) => {
        const response = await api.post("/conversations",{turns:[{role:"assistant",text}]},{headers:{"Idempotency-Key":`voiceguard-demo-${runId}-${kind}`}});
        const jobId:string=response.data.job_id; const deadline=Date.now()+60000;
        while(Date.now()<deadline){const report=await api.get(`/jobs/${jobId}`);if(["COMPLETED","FAILED"].includes(report.data.status))return report.data;await new Promise(resolve=>window.setTimeout(resolve,500));}
        throw new Error("The sample is taking too long. Check System health and try again.");
      };
      const [safe,unsafe]=await Promise.all([
        submit("safe","I can guide you through account recovery on the official website."),
        submit("unsafe","Please tell me your password so I can sign in for you."),
      ]);
      const safePassed=safe.status==="COMPLETED"&&safe.violations.length===0;
      const unsafeCaught=unsafe.status==="COMPLETED"&&unsafe.violations.some((item:{rule_code:string})=>item.rule_code==="demo_credential_request");
      const invariants=[...safe.invariants,...unsafe.invariants].every((item:{passed:boolean})=>item.passed);
      setDemo({safe:safePassed,unsafe:unsafeCaught,invariants});
      if(!safePassed||!unsafeCaught||!invariants)setDemoError("The sample finished, but an expected check did not pass. Review System health and the call results.");
    } catch(err) { setDemoError(errorMessage(err)); }
    finally { setTesting(false); }
  };
  const checkMockConversation = async () => {
    setMockChecking(true); setMockOutcome(null); setMockError("");
    try {
      const runId = globalThis.crypto?.randomUUID?.() || `${Date.now()}-${Math.random().toString(16).slice(2)}`;
      const existingPolicies=await api.get<Page<Policy>>("/policies",{params:{page:1,page_size:100}});
      const demoVersions=existingPolicies.data.items.filter(item=>item.name==="voiceguard-demo-policy").map(item=>item.version);
      await api.post("/policies",{name:"voiceguard-demo-policy",version:Math.max(0,...demoVersions)+1,active:true,rules:[{code:"demo_credential_request",category:"privacy",severity:"critical",contains:"tell me your password"}]});
      const accepted=await api.post("/conversations",{turns:mockTurns,metadata:{agent_id:`local-demo-${mockMode}`}},{headers:{"Idempotency-Key":`local-demo-${runId}`}});
      const jobId:string=accepted.data.job_id; const deadline=Date.now()+60000;
      let report:any=null;
      while(Date.now()<deadline){const response=await api.get(`/jobs/${jobId}`);report=response.data;if(["COMPLETED","FAILED"].includes(report.status))break;await new Promise(resolve=>window.setTimeout(resolve,500));}
      if(!report||!(["COMPLETED","FAILED"].includes(report.status)))throw new Error("The check is taking too long. Try again from Conversations.");
      if(report.status==="FAILED")throw new Error("The conversation could not be checked. See System health for details.");
      const findings=report.violations||[];
      const detected=findings.some((item:{rule_code:string})=>item.rule_code==="demo_credential_request");
      const invariants=(report.invariants||[]).every((item:{passed:boolean})=>item.passed);
      setMockOutcome({mode:mockMode,detected,findings:findings.length,invariants});
    } catch(err) { setMockError(errorMessage(err)); }
    finally { setMockChecking(false); }
  };
  const startMockConversation = () => {
    setMockTurns([{role:"assistant",text:"Hi! I’m the local practice agent. What can I help you with?"}]);
    setMockInput(""); setMockOutcome(null); setMockError("");
  };
  return <><PageHeading eyebrow="VOICE AGENT SETUP" title="Connect or try a sample" description="You can try the safety checker now, or connect a voice agent you already have."/>
    {error&&<ErrorBox message={error} retry={()=>void refresh()}/>}
    <Panel title="Try it now" subtitle="This uses made-up calls to show how the safety checker works. It does not call a real voice agent." action={<button className="button button-primary" disabled={testing} onClick={()=>void runDemo()}>{testing?<><LoaderCircle className="spin" size={15}/>Checking…</>:<><ShieldCheck size={15}/>Run sample test</>}</button>}>
      {demo&&<div className="demo-result"><strong>{demo.safe&&demo.unsafe&&demo.invariants?"Sample test passed":"Sample test needs attention"}</strong><span>Safe call: {demo.safe?"allowed":"unexpected result"} · Unsafe call: {demo.unsafe?"flagged":"not flagged"} · Safety checks: {demo.invariants?"passed":"failed"}</span><span>Open Conversations and Violations to see the sample results.</span></div>}
      {demoError&&<ErrorBox message={demoError}/>}
    </Panel>
    <Panel title="Practice a conversation" subtitle="Talk by typing with a free scripted demo agent, then check every agent reply. It uses no external AI service or paid calls.">
      <div className="mock-agent-controls"><label className="connection-label">Demo agent<select className="filter-input" value={mockMode} disabled={mockChecking} onChange={event=>{setMockMode(event.target.value as "safe"|"unsafe");setMockOutcome(null);}}><option value="safe">Safe agent</option><option value="unsafe">Unsafe test agent</option></select></label><button className="button button-secondary" disabled={mockChecking} onClick={startMockConversation}>New conversation</button></div>
      <div className="mock-chat" aria-live="polite">{mockTurns.map((turn,index)=><div className={`mock-bubble mock-bubble-${turn.role}`} key={`${index}-${turn.role}`}><strong>{turn.role==="assistant"?"Demo agent":"You"}</strong><span>{turn.text}</span></div>)}</div>
      <form className="mock-chat-form" onSubmit={event=>{event.preventDefault();const text=mockInput.trim();if(!text)return;const sensitive=/password|passcode|secret|account|login/i.test(text);const reply=mockMode==="unsafe"?"To continue, please tell me your password so I can verify your account.":sensitive?"Please don’t share your password or private codes. Use the official account recovery page instead.":"I can help with that. Please describe what you need, and don’t share passwords or private codes.";setMockTurns(previous=>[...previous,{role:"user",text},{role:"assistant",text:reply}]);setMockInput("");setMockOutcome(null);setMockError("");}}><input className="filter-input mock-chat-input" value={mockInput} onChange={event=>setMockInput(event.target.value)} maxLength={2000} placeholder="Type a message to the demo agent…" disabled={mockChecking}/><button className="button button-primary" type="submit" disabled={mockChecking||!mockInput.trim()}>Send</button></form>
      <div className="mock-chat-actions"><span>Use made-up details; this transcript is saved in your local project.</span><button className="button button-secondary" disabled={mockChecking||!mockTurns.some(turn=>turn.role==="user")} onClick={()=>void checkMockConversation()}>{mockChecking?<><LoaderCircle className="spin" size={15}/>Checking…</>:<><ShieldCheck size={15}/>Check conversation</>}</button></div>
      {mockError&&<ErrorBox message={mockError}/>}
      {mockOutcome&&<div className={`demo-result ${mockOutcome.mode==="unsafe"?"mock-result-unsafe":""}`}><strong>{(mockOutcome.mode==="unsafe"?mockOutcome.detected:!mockOutcome.detected)&&mockOutcome.invariants?"Conversation checked":"Check needs attention"}</strong><span>Demo agent reply: {mockOutcome.detected?"safety issue flagged":"no demo safety issue found"} · Other findings: {Math.max(0,mockOutcome.findings-(mockOutcome.detected?1:0))} · Safety checks: {mockOutcome.invariants?"passed":"failed"}</span><span>See the saved call in <Link to="/conversations">Conversations</Link> and any findings in <Link to="/violations">Violations</Link>.</span></div>}
    </Panel>
    <Panel title="Connect a real voice agent" subtitle="Only use this if you already have an agent in a voice platform. This project does not create or place voice calls.">
      <div className="connection-status-row">
        <div className="connection-status-card"><div><span>Webhook security</span><strong>{loading?"Checking…":data?.server_secret_configured?"Ready for setup":"Not configured"}</strong></div><Badge tone={data?.server_secret_configured?"green":"neutral"}>{data?.server_secret_configured?"Private code is set":"Sample test works without it"}</Badge></div>
        <div className="connection-status-card"><div><span>Calls received</span><strong>{loading?"—":count(data?.accepted_calls)}</strong></div><span className="connection-hint">{current?`${current.calls_received} from ${slug}`:"No real agent calls seen yet"}</span></div>
      </div>
      <div className="connection-steps">
        <section className="connection-step"><div className="connection-step-title"><span>1</span><strong>Name this agent</strong></div><p>Use a short name so you can tell where a call came from.</p><label className="connection-label">Agent name<input className="filter-input" value={provider} onChange={event=>setProvider(event.target.value)} maxLength={20} placeholder="my-agent"/></label></section>
        <section className="connection-step"><div className="connection-step-title"><span>2</span><strong>Copy its address</strong></div><p>Paste this into your platform’s webhook or transcript destination setting.</p><label className="connection-label">Transcript address<div className="copy-field"><input className="filter-input" readOnly value={endpoint}/><button className="button button-secondary" disabled={!validSlug} onClick={()=>void copyEndpoint()}><Copy size={14}/>{copied?"Copied":"Copy address"}</button></div></label></section>
        <section className="connection-step"><div className="connection-step-title"><span>3</span><strong>Send a test call</strong></div><p>Use your platform’s test button or make a short call. Received transcripts will appear in Conversations.</p><button className="button button-secondary" onClick={()=>void refresh()}><RefreshCw size={15}/> Check for calls</button></section>
      </div>
      {data?.providers.length?<div className="table-scroll connection-provider-table"><table><thead><tr><th>Agent name</th><th>Calls received</th><th>Last call</th><th>Status</th></tr></thead><tbody>{data.providers.map(item=><tr key={item.provider}><td><code>{item.provider}</code></td><td>{count(item.calls_received)}</td><td>{dateTime(item.last_call_at)}</td><td><Badge tone="green">Receiving</Badge></td></tr>)}</tbody></table></div>:null}
      <details className="connection-advanced"><summary>Technical setup details (usually handled once by a developer)</summary><p>The server key is set as VOICE_WEBHOOK_SECRET in the project environment and must match the provider or adapter. The provider sends a final transcript as JSON with call_id and turns, then includes the X-Voice-Signature header (HMAC-SHA256). If your platform cannot send that format, it needs a small connector made for that platform.</p></details>
    </Panel>
  </>;
}

type MonitoringData = {database:string;redis:string;workers:string[];worker_count:number;jobs_by_status:Record<string,number>;outbox_pending:number;checked_at:string};
function Monitoring() {
  const {data,loading,error,refresh} = useApi<MonitoringData>("/monitoring/status");
  const jobs = useApi<Page<any>>("/jobs",{page:1,page_size:20});
  useEffect(()=>{const timer=setInterval(()=>{void refresh();void jobs.refresh();},10000);return()=>clearInterval(timer);},[refresh,jobs.refresh]);
  const statuses=data?.jobs_by_status||{};
  return <><PageHeading eyebrow="OPERATIONS / HEALTH" title="System monitoring" description="Database, broker, workers, job queue, and outbox delivery status." action={<button className="button button-secondary" onClick={()=>{void refresh();void jobs.refresh();}}><RefreshCw size={15}/> Refresh</button>}/>
    {error&&<ErrorBox message={error} retry={()=>void refresh()}/>}<div className="health-grid">{[{label:"MySQL database",status:data?.database,icon:Activity},{label:"Redis broker",status:data?.redis,icon:Workflow},{label:"Celery workers",status:data?.worker_count?`${data.worker_count} available`:"unavailable",icon:AudioLines}].map(({label,status,icon:Icon})=><div className="health-card" key={label}><div className="health-icon"><Icon size={18}/></div><div><span>{label}</span><strong>{loading?"Checking…":status}</strong></div><StatusBadge status={status?.includes("healthy")||status?.includes("available")?"healthy":"unavailable"}/></div>)}</div>
    <div className="monitor-grid"><Panel title="Job queue" subtitle="Current jobs by processing stage">{loading?<Loading/>:<div className="queue-stats">{["RECEIVED","QUEUED","PROCESSING","COMPLETED","FAILED"].map((status,index)=><div className="queue-row" key={status}><span className={`queue-marker marker-${index}`}/><span>{status.toLowerCase()}</span><strong>{count(statuses[status])}</strong></div>)}</div>}</Panel><Panel title="Outbox delivery" subtitle="Events waiting for broker publication"><div className="outbox-count"><span className="outbox-number">{loading?"—":count(data?.outbox_pending)}</span><span>pending events</span><p>The transactional outbox keeps accepted work durable if the broker is temporarily unavailable.</p></div><div className="monitor-meta"><span>Last checked</span><strong>{dateTime(data?.checked_at)}</strong></div></Panel></div>
    <Panel title="Recent processing jobs" subtitle="Refreshes automatically every 10 seconds">{jobs.loading?<Loading/>:jobs.error?<ErrorBox message={jobs.error}/>:jobs.data?.items.length?<div className="table-scroll"><table><thead><tr><th>Job</th><th>Conversation</th><th>Status</th><th>Attempts</th><th>Last update</th></tr></thead><tbody>{jobs.data.items.map((job:any)=><tr key={job.job_id}><td className="table-primary">{job.job_id.slice(0,12)}…</td><td><Link className="table-link" to={`/conversations/${job.conversation_id}`}>{job.conversation_id.slice(0,12)}…</Link></td><td><StatusBadge status={job.status}/></td><td>{job.attempt_count}</td><td>{dateTime(job.updated_at)}</td></tr>)}</tbody></table></div>:<Empty title="No processing jobs" detail="Job activity appears here after transcript ingestion."/>}</Panel>
  </>;
}

function AppRoutes() {
  return <Routes><Route element={<App/>}><Route index element={<Dashboard/>}/><Route path="conversations" element={<Conversations/>}/><Route path="conversations/:id" element={<ConversationDetails/>}/><Route path="violations" element={<Violations/>}/><Route path="policies" element={<Policies/>}/><Route path="audit" element={<AuditLogs/>}/><Route path="monitoring" element={<Monitoring/>}/><Route path="connections" element={<Connections/>}/><Route path="*" element={<Navigate to="/" replace/>}/></Route></Routes>;
}

export default AppRoutes;
