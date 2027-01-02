import { lineChanges, workshopChanges } from "./monitor.mjs";
import { guide } from "./guide.js";

const $ = selector => document.querySelector(selector);
const en = new URLSearchParams(location.search).get("lang") === "en";
const t = (de, english) => en ? english : de;
const locale = t("de-DE", "en-GB");
const link = path => path + (en ? "?lang=en" : "");
const routes = {
  "/": t("Werkstatt", "Workshop"),
  "/montagelinie": t("Montagelinie", "Assembly line"),
  "/planung": t("Produktionsplanung", "Production planning"),
  "/erklaerung": t("So funktioniert’s", "How it works")
};
const path = routes[location.pathname] ? location.pathname : "/";
const isLine = path === "/montagelinie";
const status = {
  run:t("Fertigt","Running"), setup:t("Rüstet","Setting up"), closed:t("Keine Schicht","Off shift"),
  free:t("Frei","Available"), down:t("Störung","Fault"), running:t("In Betrieb","Running"),
  held:t("Pausiert","On hold"), idle:t("Bereit","Ready"), done:t("Los fertig","Lot complete"),
  starting:t("Startet","Starting"), stopped:t("Gestoppt","Stopped")
};
const number = value => value.toLocaleString(locale);
const day = value => value ? new Date(value).toLocaleString(locale, {
  weekday:"short",day:"numeric",month:"short", ...(value.includes("T") ? {hour:"2-digit", minute:"2-digit"} : {timeZone:"UTC"})
}) : "–";
const make = (name, text, cls) => {
  const el = document.createElement(name);
  if (text != null) el.textContent = text;
  if (cls) el.className = cls;
  return el;
};
function table(head, rows) {
  const box = make("div", null, "scroll"), grid = make("table");
  const row = grid.createTHead().insertRow();
  for (const text of head) row.append(make("th",text));
  const body = grid.createTBody();
  for (const cells of rows) {
    const r = body.insertRow();
    for (const cell of cells) r.insertCell().append(cell ?? "–");
  }
  box.append(grid);
  return box;
}
function facts(rows) {
  const dl = make("dl");
  for (const [label,value] of rows) dl.append(make("dt",label),make("dd",value ?? "–"));
  return dl;
}
function signal(text, type="") {
  $("#status").textContent=text;
  $("#status").className=type;
}
document.documentElement.lang=t("de","en");
document.title=routes[path]+" · Virtual Factory · NABS";
$(".brand").href=link("/");
$("#language").href=path+(en ? "" : "?lang=en")+location.hash;
$("#language").hreflang=$("#language").textContent=t("EN","DE");
$("#language").title=t("English","Deutsch");
for (const [url,title] of Object.entries(routes)) {
  const a=make("a",title);
  a.href=link(url);
  if (url===path) a.setAttribute("aria-current","page");
  $("#nav").append(a);
}
$("#kicker").textContent=isLine ? "Virtual Factory GmbH  /  OIP" :
  path==="/erklaerung" ? "Virtual Factory  /  NABS" : "Virtuelle Werkstatt GmbH";
$("h1").textContent=routes[path];
$("#legal").textContent=t("Erfundene Geschäftsdaten · Unabhängige Demo mit Open Industry Project (OIP).",
  "Synthetic business data · Independent demo using Open Industry Project (OIP).");
$("#credits").textContent=t("Quellen & Lizenzen","Sources & licences");
const page=$("#page");

const descriptions={
  order:["SSE", t("Montageauftrag","Assembly order"),t("Aktueller Auftrag im Datenstrom.","Current order in the feed.")],
  plc:["SPS / PLC", t("Steuerung","Controller"),t("Der Zustand der simulierten SPS kommt über die Bridge.","The bridge reports the simulated PLC state.")],
  sensor:["MQTT", t("Lichtschranke · gezählt","Light barrier · counted"),t("Die SPS zählt Teile am Auslauf. Die Bridge empfängt den Zähler über MQTT.","The PLC counts parts at the exit. The bridge receives the counter over MQTT.")],
  confirmed:["REST",t("In NABS gebucht","Booked in NABS"),t("Bestätigte Gesamtmenge dieses Auftrags laut NABS.","Total completed quantity confirmed by NABS for this order.")],
  local:["Beispiel / Example",t("Lokal gezählt","Local total"),t("Die Buchung bleibt im Beispiel.","This booking stays in the example.")],
  checked:["REST",t("NABS-Abgleich","NABS comparison"),t("Stückzahlen und Arbeitsschritte stimmen zum angegebenen Zeitpunkt überein.","Quantities and operations matched at this time.")],
  pending:["REST",t("Abgleich offen · zuletzt geprüft","Pending · last check"),t("Der aktuelle Stand ist noch nicht bestätigt.","The current state is unconfirmed.")],
  machine:["SSE",t("Maschinenstatus","Machine state"),t("Statuswechsel in der Werkstatt.","State change in the workshop.")],
  pieces:["SSE",t("Gutstücke","Good parts"),t("Gesamtzahl aus der Simulation.","Total in the simulation.")],
  shipped:["SSE",t("Versandte Aufträge","Orders shipped"),t("Versandstand der Werkstatt.","Workshop shipment count.")],
  orders:["SSE",t("Kundenaufträge","Sales orders"),t("Aufträge seit Beginn der Simulation.","Orders since the simulation started.")]
};
function record(changes) {
  for (const change of changes) {
    const {kind,value,demo}=change;
    const [channel,title,detail]=descriptions[kind];
    const li=make("li"), item=make("details"), summary=make("summary");
    const label=kind==="plc" ? status[value] : kind==="machine" ? `${value} · ${status[change.status]}` : value;
    summary.append(make("time",new Date().toLocaleTimeString(locale)),make("b",channel),
      make("span",`${demo ? t("Beispiel · ","Example · ") : ""}${title}: ${label}`));
    item.append(summary,make("p",detail),make("code",JSON.stringify(change,null,2)));
    li.append(item);
    $("#items").prepend(li);
    if ($("#items").children.length>40) $("#items").lastChild.remove();
  }
}
function monitor() {
  $("#monitor").hidden=false;
  $("#monitor").textContent=t("Ereignisse","Events");
  $("#monitor").onclick=()=>$("#log").showModal();
  $("#close").ariaLabel=t("Schließen","Close");
  $("#logTitle").textContent=t("Live-Ereignisse","Live events");
  $("#logInfo").textContent=t("Bis zu 40 Beobachtungen seit dem Öffnen dieser Seite. Uhrzeit im Browser. Die Angaben stammen aus dem Live-Datenstrom, einzelne Zwischenschritte können fehlen. Der Zeitraffer bleibt außen vor.",
    "Up to 40 observations since opening this page, in browser time. Snapshots can skip intermediate steps. Time-lapse frames are excluded.");
  $("#protocols").href=link("/erklaerung")+"#technik";
  $("#protocols").textContent=t("Kommunikationswege ansehen →","Explore the protocols →");
}

let display, current, previous, source, selected;
function scene() {
  monitor();
  signal(t("Verbinde …","Connecting …"));
  page.innerHTML=`
    <div id="notice" hidden></div>
    <div class="grid">
      <section id="scene" class="${isLine?"cell":"hall"}">
        <canvas aria-label="${routes[path]} 3D"></canvas><div id="labels"></div>
        <div class="camera"><button id="home">${t("Gesamtansicht","Reset view")}</button>
          <button id="expand" aria-label="${t("Vollbild","Fullscreen")}">⛶</button></div>
        <div id="loading">${t("3D-Ansicht wird geladen …","Loading 3D view …")}</div>
        <div id="legend"></div>
      </section>
      <aside id="detail" class="panel"></aside>
    </div>
    <div class="sub"><span id="connection"></span><span>${t("Ziehen zum Drehen · Scrollen zum Zoomen","Drag to rotate · Scroll to zoom")}</span></div>
    <section id="numbers"></section><section id="list"></section>`;
  $("#expand").hidden=!document.fullscreenEnabled;
  $("#expand").onclick=()=>document.fullscreenElement ? document.exitFullscreen() : $("#scene").requestFullscreen();
  $("#home").onclick=()=>display?.home();
  if (!isLine) {
    for (const key of ["run","setup","down","free","closed"]) $("#legend").append(make("span",status[key],"dot "+key));
    $("#list").append(make("h2",t("Alle Arbeitsplätze","All workstations")),make("div",null,"machines"));
  }
  follow(false);
  loadScene();
}
async function loadScene() {
  try {
    display = isLine ? await (await import("./cell.js")).createCell($("canvas")) :
      await (await import("./hall.js")).createHall($("canvas"),$("#labels"),choose,"/hall.json");
    if (selected) display.select(selected);
    if (current) display.update(isLine ? current.frame : current);
    $("#loading").remove();
  } catch {
    $("#loading").textContent=t("3D braucht WebGL 2. Die Auftragsdaten bleiben verfügbar.","3D requires WebGL 2. Order data remains available.");
  }
}
function follow(preview) {
  source?.close();
  const feed=new EventSource(isLine ? "/events" : preview ? "/shop/preview" : "/shop/events");
  source=feed;
  feed.onmessage=event=>{
    if (source!==feed) return;
    current=JSON.parse(event.data);
    if (!current.preview) {
      record((isLine ? lineChanges : workshopChanges)(previous,current));
      previous=current;
    }
    if (isLine) line(current);
    else workshop(current);
    display?.update(isLine ? current.frame : current);
  };
  feed.addEventListener("end",()=>follow(false));
  feed.onerror=()=>{
    signal(t("Unterbrochen · verbinde erneut","Disconnected · reconnecting"),"warn");
    if (preview) return follow(false);
    // HTTP errors during maintenance close EventSource without a native retry.
    if (feed.readyState===EventSource.CLOSED)
      setTimeout(()=>{if (source===feed) follow(false);},5000);
  };
}
function stats(rows) {
  $("#numbers").replaceChildren(...rows.map(([n,title])=>{
    const box=make("div",title);
    box.prepend(make("strong",number(n)));
    return box;
  }));
}
function choose(name) {
  selected=name;
  display?.select(name);
  details(current.machines.find(m=>m.name===name));
  $("#detail").scrollIntoView({block:"nearest"});
}
function details(m) {
  const detail=$("#detail");
  detail.replaceChildren(make("div",m.group,"label"),make("h2",m.name),
    make("p",`${status[m.status]} · ${t("seit","since")} ${day(m.since)}`,"dot "+m.status));
  if (m.reason) detail.append(make("p",`${m.reason} · ${day(m.down_since)}`,"warn"));
  const w=m.work;
  if (w) {
    const times=key=>`${w.times[key].real} / ${w.times[key].planned} min`;
    detail.append(make("h3",w.article),make("span",`${w.number} · ${w.step}`),
      facts([[t("Gut / Soll","Good / Target"),`${w.good} / ${w.target}`],
        [t("Ausschuss / Nacharbeit","Scrap / Rework"),`${w.scrap} / ${w.rework}`],
        [t("Rüsten · Ist / Plan","Setup · actual / plan"),times("setup")],
        [t("Fertigen · Ist / Plan","Run · actual / plan"),times("run")],
        [t("Restzeit","Time left"),`${w.left} min`],[t("Fertig","Expected finish"),day(w.ends)],
        [t("Liefertermin","Delivery date"),day(w.due)]]));
  }
  const q=current.queues[m.group];
  const queue=make("details");
  queue.open=!!$("#detail").dataset.open && $("#detail").dataset.open===m.name;
  queue.ontoggle=()=>{ if (queue.isConnected) detail.dataset.open=queue.open ? m.name : ""; };
  queue.append(make("summary",`${t("Warteschlange","Queue")} · ${q.count}`));
  for (const job of q.first) queue.append(make("p",`${job.number} · ${job.quantity} × ${job.article} · ${day(job.due)}`));
  detail.append(queue);
}
function workshop(s) {
  const {machines,orders,totals,nabs}=s;
  const closed=machines.every(m=>m.status==="closed" || m.status==="down") && machines.some(m=>m.status==="closed");
  const preview=!!s.preview;
  const notice=$("#notice");
  if (!$("#lapse")) {
    notice.innerHTML=`<div><strong></strong><span></span></div><button id="lapse"></button>
      <a href="${link("/montagelinie")}">${t("Zur Montagelinie","Assembly line")} →</a>`;
  }
  notice.className=preview?"preview":closed?"closed":"available";
  notice.hidden=false;
  $("#notice strong").textContent=preview ? t("Zeitraffer · Vorschau","Time lapse · Preview") :
    closed ? t("Gerade ist keine Schicht.","The workshop is off shift.") : t("Werkstatt in Betrieb","Workshop on shift");
  $("#notice span").textContent=preview ? t("1 Sekunde = 10 Minuten. Keine Buchungen, neuen Aufträge oder Lieferungen.","1 second = 10 minutes. No bookings, new orders or deliveries.") :
    closed ? t("Nächster Schichtbeginn: ","Next shift: ")+nextStart(s.now) : t("Arbeitsplatz in der Halle oder Liste auswählen.","Select a workstation in the hall or list.");
  $("#lapse").textContent=preview ? t("Zurück zu Live","Back to live") : t("Zeitraffer starten","Start time lapse");
  $("#lapse").onclick=()=>follow(!preview);
  const trouble=!preview && (nabs.away || nabs.refused || nabs.stuck || nabs.unclear || nabs.differences);
  signal(`${preview ? t("Vorschau","Preview") : nabs.stale ? t("Veraltet","Stale") : "Live"} · ${day(s.now)}`,
    preview || trouble ? "warn" : "ok");
  $("#monitor").hidden=preview;
  $("#connection").textContent=preview ? t("Simulation auf einer Kopie","Simulation on a copy") :
    trouble ? t("NABS-Abgleich gestört","NABS reconciliation interrupted")+
      ` · ${nabs.waiting} ${t("offen","pending")} · ${nabs.refused} ${t("abgelehnt","refused")} · ${nabs.differences} ${t("Abweichungen","discrepancies")}` :
    nabs.waiting || !nabs.checked ? t("NABS-Abgleich läuft","Checking against NABS") :
    t("NABS · Stückzahlen und Arbeitsschritte geprüft um ","NABS · Quantities and operations checked at ")+nabs.checked.slice(11);
  selected ??= (machines.find(m=>m.status==="run") || machines.find(m=>m.work) || machines[0]).name;
  if (display && !$("#labels .chosen")) display.select(selected);
  details(machines.find(m=>m.name===selected));
  stats([[machines.filter(m=>["run","setup"].includes(m.status)).length,t("Aktive Plätze","Active stations")],
    [machines.filter(m=>m.status==="down").length,t("Störungen","Faults")],
    [orders.waiting+orders.working,t("In Arbeit","In progress")],[orders.material,t("Warten auf Material","Awaiting material")],
    [orders.outside,t("Außer Haus","Off site")],[totals.shipped,t("Versandt","Shipped")],
    [totals.pieces,t("Gutstücke","Good parts")],[totals.scrap,t("Ausschuss","Scrap")]]);
  const focus=document.activeElement?.dataset.machine;
  const oldScroll=$(".machines .scroll")?.scrollLeft || 0;
  $(".machines").replaceChildren(table([t("Arbeitsplatz","Workstation"),"Status",t("Auftrag","Order"),t("Arbeitsgang","Operation"),t("Gut / Soll","Good / Target"),t("Fertig","Finish"),t("Wartend","Queued")],
    machines.map(m=>{
      const b=make("button",m.name);
      b.dataset.machine=m.name;
      b.onclick=()=>choose(m.name);
      const w=m.work;
      return [b,make("span",status[m.status]+(m.reason ? ` · ${m.reason}` : ""),"dot "+m.status),
        w && `${w.number} · ${w.article}`,w?.step,w && `${w.good} / ${w.target}`,day(w?.ends),s.queues[m.group].count];
    })));
  $(".machines .scroll").scrollLeft=oldScroll;
  if (focus) $(`[data-machine="${CSS.escape(focus)}"]`)?.focus({preventScroll:true});
}
// This installation uses daily hours beginning at 06:00, Monday through Friday.
function nextStart(text) {
  const start=new Date(text+"Z");
  start.setUTCHours(6,0,0,0);
  while (start<=new Date(text+"Z") || [0,6].includes(start.getUTCDay())) start.setUTCDate(start.getUTCDate()+1);
  return start.toLocaleString(locale,{timeZone:"UTC",weekday:"long",hour:"2-digit",minute:"2-digit"})+t(" Uhr · Berlin"," · Berlin");
}
let lastOrder;
function line(s) {
  const o=s.order;
  if (!o) return;
  const live=s.connected && s.watching;
  signal(s.phase==="stopped" ? t("Linie gestoppt","Line stopped") :
    live ? t("NABS live · Nur ansehen","NABS live · View only") : t("Beispiel · Nur ansehen","Example · View only"),live && s.phase!=="stopped"?"ok":"warn");
  $("#legend").textContent=`${t("SPS","PLC")} · ${status[s.phase==="stopped"?"stopped":s.plc || "idle"]}  /  ${Math.floor(s.seconds)} s`;
  $("#connection").textContent=live ? t("Die Bridge meldet jedes Teil einzeln an NABS.","The bridge books each piece individually in NABS.") :
    t("Lokales Beispiel ohne ERP-Buchungen. Mit Zuschauern startet das nächste Los in NABS, sobald die Demo bereit ist.",
      "Local example without ERP bookings. With viewers, the next lot uses NABS once the demo is ready.");
  const key=JSON.stringify([o,live,s.link,s.counted,s.frame?.eyes.eyeOut,s.phase]);
  if (key===lastOrder) return;
  lastOrder=key;
  const detail=$("#detail"), progress=make("progress");
  progress.value=o.done;
  progress.max=o.total;
  progress.ariaLabel=t("Gebucht","Booked");
  detail.replaceChildren(make("div",`${t("Montageauftrag","Assembly order")} · ${o.number}`,"label"),
    make("h2",o.name),make("span",`${o.sku} · ${o.sales || ""}`),
    make("h3",`${o.done} / ${o.total} ${live?t("in NABS gebucht","booked in NABS"):t("lokal gebucht","booked locally")}`),progress,
    facts([[t("Lichtschranke","Light barrier"),s.frame?.eyes.eyeOut?t("Belegt","Blocked"):t("Frei","Clear")],
      [t("Gezählt","Counted"),s.counted],[t("Gebucht","Booked"),o.done]]),
    table([t("Teil","Part"),t("Je Stk.","Per unit"),t("Reserviert","Reserved"),t("Verbraucht","Used")],
      o.components.map(p=>[p.sku,p.per,p.reserved,p.consumed])));
  for (const p of o.components) detail.append(make("small",`${p.sku} · ${p.name}`));
  if (live && /^https:\/\/demo\.notbs\.org\/\?factory=[0-9a-f-]{36}$/.test(s.link)) {
    const a=make("a",t("Auftrag in NABS öffnen ↗","Open order in NABS ↗"),"cta");
    a.id="open-order"; a.href=s.link; a.target="_blank"; a.rel="noopener noreferrer"; detail.append(a);
  }
}

function planning() {
  const scenarios={
    breakdown:t("Eine Fräsmaschine fällt eine Woche aus","A milling machine fails for a week"),
    shift:t("Wo hilft eine zweite Schicht am meisten?","Where would a second shift help most?"),
    rush:t("Können wir einen Eilauftrag annehmen?","Can we accept a rush order?"),
    material:t("Das Material kommt zu spät","Materials arrive late"),
    forward:t("Einen Auftrag vorziehen","Move an order forward")
  };
  page.innerHTML=`<p class="lead">${t("Wie verändern sich die Liefertermine? NABS rechnet mit den Aufträgen der Werkstatt. Die Probe ändert weder Aufträge noch Schichtpläne.",
    "How would delivery dates change? NABS uses current workshop orders. Trials leave orders and schedules unchanged.")}</p>
    <div class="planning"><div id="buttons"></div><section id="answer" class="panel" role="status"></section></div>`;
  const answer=$("#answer");
  answer.append(make("h2",t("Was wäre, wenn …?","What if …?")),make("p",t("Wähle links oder oben einen der fünf Fälle. Die Berechnung kann einige Sekunden dauern.",
    "Select one of the five scenarios. Calculations may take a few seconds.")));
  for (const [key,label] of Object.entries(scenarios)) {
    const b=make("button",label);
    b.dataset.question=key;
    b.setAttribute("aria-pressed","false");
    b.onclick=async()=>{
      const buttons=[...$("#buttons").children];
      buttons.forEach(el=>{el.disabled=true;el.setAttribute("aria-pressed",el===b);});
      answer.replaceChildren(make("h2",t("NABS rechnet …","Calculating …")));
      try {
        const response=await fetch("/ask/"+key);
        if (!response.ok) throw Error();
        const a=await response.json();
        answer.replaceChildren(make("div",t("Probeberechnung · ohne Speicherung","Trial · no changes saved"),"label"),
          make("h2",en ? englishAnswer(key,a) : a.answer));
        if (a.note) answer.append(make("p",en ? notes[key] : a.note));
        if (a.changed!=null) statsInAnswer(answer,a);
        if (a.options) answer.append(table([t("Zweite Schicht","Second shift"),t("Verspätet","Late"),t("Geändert","Changed")],a.options.map(o=>[o.name,o.late,o.changed])));
        if (a.rows?.length) answer.append(table([t("Auftrag","Order"),t("Liefertermin","Due"),t("Bisher","Before"),t("Danach","After"),t("Folge","Result")],
          a.rows.map(r=>[r.number,r.due,r.before,r.after,r.late ? t("Zu spät","Late") : t("Rechtzeitig","On time")])));
      } catch {
        answer.replaceChildren(make("p",t("Berechnung gerade nicht verfügbar. Bitte in einer Minute erneut versuchen.","Calculation unavailable. Please try again in a minute.")));
      } finally { buttons.forEach(el=>{el.disabled=false;}); }
      if (matchMedia("(max-width: 800px)").matches) answer.scrollIntoView({block:"nearest"});
    };
    $("#buttons").append(b);
  }
}
function statsInAnswer(answer,a) {
  answer.append(facts([[t("Verspätete Aufträge · vorher → nachher","Late orders · before → after"),`${a.late_before} → ${a.late_after}`],
    [t("Geänderte Termine","Dates changed"),a.changed]]));
}
const notes={
  breakdown:"For one week the group has three machines instead of four. Available hours are reduced proportionally.",
  shift:"Up to four bottlenecks are compared with eight additional hours each weekday for five weeks.",
  rush:"The quotation takes priority today. Raw materials and hardening are excluded.",
  material:"Work starts in ten days at the earliest. Usual lead time is three days.",
  forward:"All remaining operations of this order go first at each machine."
};
function englishAnswer(key,a) {
  const diff=a.late_after-a.late_before;
  if (key==="breakdown") return diff>0 ? `Additional late orders: ${diff}.` : "No additional orders finish late.";
  if (key==="shift") return a.options ? `${a.answer.split(":")[0]} · ${a.late_after} late orders with an extra shift.` : "No eligible group has delayed orders waiting.";
  if (key==="material") {
    const [waiting,late]=a.answer.match(/\d+/g) || [];
    return waiting ? `Of ${waiting} orders waiting for materials, ${late} would finish late.` : "No orders are waiting for materials.";
  }
  if (key==="rush") {
    const [,qty,due,ready]=a.answer.match(/^(\d+) Wellen bis (.+?): fertig am (.+?),/) || [];
    return qty ? `${qty} shafts due ${due} · ready ${ready} · ${a.answer.includes("also zu spät")?"late":"on time"}.` : "No inquiry available.";
  }
  const [,order,after,before]=a.answer.match(/^(\S+) ist am (\S+) statt am (\S+) fertig/) || [];
  return order ? `${order}: ${before} → ${after} · ${a.answer.includes("immer noch")?"still late":"on time"}. Other orders delayed: ${a.later}.` : "No delayed order is waiting.";
}
if (path==="/planung") planning();
else if (path==="/erklaerung") guide(page,t,link);
else scene();
