const el = id => document.getElementById(id);
const start = el("start");
const labels = { idle: "Bereit", starting: "Startet", running: "In Montage", done: "Abgeschlossen", stopped: "Gestoppt" };
const modes = { idle: "Bereit", running: "In Betrieb", held: "Pausiert", done: "Los fertig" };
let display, latest, previousOrder;

function showOrder(order) {
  const key = JSON.stringify(order);
  if (!order || key === previousOrder) return;
  previousOrder = key;
  el("article").textContent = order.name;
  el("number").textContent = order.number;
  el("sku").textContent = order.sku;
  el("sales").textContent = order.sales || "";
  el("done").textContent = el("booked").textContent = order.done;
  el("target").textContent = `von ${order.total} fertig`;
  el("percent").textContent = `${Math.round(order.done / order.total * 100)} %`;
  const bar = document.querySelector("progress");
  bar.max = order.total;
  bar.value = order.done;
  const rows = order.components.map(part => {
    const row = document.createElement("tr");
    const name = row.insertCell();
    name.textContent = part.name;
    const code = document.createElement("small");
    code.textContent = part.sku;
    name.append(code);
    for (const n of [part.per, part.reserved, part.consumed]) {
      row.insertCell().textContent = String(n).replace(".", ",") +
        (part.unit === "EA" ? "" : " " + part.unit.toLowerCase());
    }
    return row;
  });
  document.querySelector("tbody").replaceChildren(...rows);
}

function show(state) {
  latest = state;
  const { phase, connected, plc, frame, counted, seconds } = state;
  showOrder(state.order);
  el("company").hidden = connected && !state.company;
  el("company").textContent = state.company || "Musterwerk Maschinenbau GmbH · Beispiel";
  const link = el("open-order");
  link.hidden = !connected || !state.watching || !state.link?.startsWith("https://");
  if (!link.hidden) link.href = state.link;
  else link.removeAttribute("href");
  el("mode").textContent = state.watching ? (connected ? "NABS live · Nur ansehen" : "Beispiel · Nur ansehen") :
    connected ? "NABS · Live-Auftrag" : "Beispiel · Lokale Buchungen";
  el("status").className = "dot " + (phase === "stopped" ? "warn" : "ok");
  el("status").textContent = labels[phase];
  el("plc").textContent = "SPS · " + (phase === "stopped" ? "Stopp" : modes[plc || "idle"]);
  el("plc").className = "dot " + (phase === "stopped" || plc === "held" ? "warn" : "ok");
  document.querySelector("time").textContent = [seconds/60, seconds%60]
    .map(t => String(Math.floor(t)).padStart(2, "0")).join(":");
  el("counted").textContent = counted;
  el("eye").textContent = frame?.eyes.eyeOut ? "Belegt" : "Frei";
  start.hidden = connected || state.watching;
  start.disabled = !["idle", "done", "stopped"].includes(phase);
  start.querySelector("span").textContent = start.disabled ? labels[phase] + " …" :
    phase === "idle" ? "Produktion starten" : "Neuen Durchlauf starten";
  el("hint").textContent = {
    idle: connected ? "Der Bediener startet den Auftrag im Terminal." : "Sechs Stück · etwa eine Minute. Keine Buchung in einem ERP.",
    starting: "Die Simulation verbindet sich mit der Steuerung …",
    running: plc === "held" ? "Freigabe fehlt. Die Linie wartet." :
      "Die Lichtschranke zählt jedes Stück. Die Bridge meldet es einzeln fertig.",
    done: connected ? "Auftrag in NABS abgeschlossen." : "Beispiel abgeschlossen. Alle Stücke wurden lokal gebucht.",
    stopped: "Der Durchlauf wurde gestoppt. Bitte die Meldung im Terminal prüfen."
  }[phase];
  if (state.watching) {
    el("hint").textContent = phase === "stopped" ? "Die Simulation startet gleich neu." :
      connected ? (phase === "done" ? "Alle sechs Stück sind in NABS gebucht." :
        "Die Lichtschranke zählt jedes Stück. Die Bridge bucht es direkt in der NABS-Demofirma.") :
      state.company === null ? "Beispielbetrieb ohne ERP-Buchungen. Bei Zuschauern verbindet sich die Linie zum nächsten Auftrag mit NABS, sobald die Demo bereit ist." :
      phase === "done" ? "Sechs Stück fertig. Der nächste Beispielauftrag startet automatisch." :
      "Die Linie produziert fortlaufend sechs Stück je Auftrag. Alle Buchungen sind simuliert.";
  }
  display?.update(frame);
}

const events = new EventSource("/events");
events.onmessage = event => show(JSON.parse(event.data));
events.onerror = () => {
  el("status").className = "dot warn";
  el("status").textContent = "Getrennt";
  el("hint").textContent = "Verbindung unterbrochen. Der letzte Stand bleibt sichtbar.";
  start.disabled = true;
};
start.onclick = async () => {
  start.disabled = true;
  try {
    const result = await fetch("/start", { method: "POST", headers: { "X-Factory": "example" } });
    if (!result.ok && result.status !== 409) throw Error();
  } catch {
    el("hint").textContent = "Start fehlgeschlagen. Bitte die lokale Adresse prüfen.";
    start.disabled = false;
  }
};
el("expand").onclick = () => document.fullscreenElement ? document.exitFullscreen() :
  document.querySelector(".cell").requestFullscreen();
el("expand").hidden = !document.fullscreenEnabled;
el("home").onclick = () => display?.home();

try {
  const { createCell } = await import("./cell.js");
  display = await createCell(document.querySelector("canvas"));
  display.update(latest?.frame);
  el("loading").hidden = true;
} catch (error) {
  console.error(error);
  el("loading").textContent = "3D-Ansicht nicht verfügbar. Bitte WebGL 2 und die Verbindung prüfen.";
}
