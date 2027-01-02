import { createHall } from "./hall.js";

const $ = selector => document.querySelector(selector);
const STATUS = { run: "fertigt", setup: "rüstet", down: "steht still", free: "frei", closed: "keine Schicht" };
const QUESTIONS = { breakdown: "Eine Fräsmaschine fällt eine Woche aus", shift: "Wo hilft eine zweite Schicht am meisten?",
  rush: "Können wir einen Eilauftrag annehmen?", material: "Das Material kommt zu spät", forward: "Einen Auftrag vorziehen" };
let state, chosen, hall, source;

function make(tag, text, attributes = {}) {
  const node = document.createElement(tag);
  if (text != null) node.textContent = text;
  for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, value);
  return node;
}
const day = text => new Date(text+"T12:00").toLocaleDateString("de-DE", { weekday: "short", day: "2-digit", month: "2-digit" });
const time = text => text.slice(0, 10) === state.now.slice(0, 10) ? text.slice(11)+" Uhr" : `${day(text.slice(0, 10))} ${text.slice(11)}`;
const span = minutes => minutes < 60 ? `${minutes} min` : `${Math.floor(minutes/60)} h ${minutes%60} min`;
const count = number => number.toLocaleString("de-DE");

function choose(name) {
  chosen = name;
  hall?.select(name);
  show();
}

function machine(one) {
  const nodes = [make("h2", one.name), make("p", `${STATUS[one.status]} seit ${time(one.since)}`, { class: "status "+one.status }),
    make("p", `Gruppe ${one.group}`)];
  const wire = state.wires?.[one.id];
  if (wire) nodes.push(make("p", `Angebunden über ${{ opcua: "OPC UA", mqtt: "MQTT", rest: "REST" }[wire.protocol]}, ${
    !wire.every ? "meldet jede Änderung selbst" : `${wire.protocol === "mqtt" ? "meldet sich" : "abgefragt"} ${wire.every === 1 ? "jede Minute" : `alle ${wire.every} Minuten`}`}`));
  if (one.reason) nodes.push(make("p", `Störung: ${one.reason}, seit ${time(one.down_since)}`, { class: "reason" }));
  if (one.work) {
    const own = one.work, facts = make("dl");
    const add = (name, value, late) => { facts.append(make("dt", name), make("dd", value, late ? { class: "late" } : {})); };
    add("Auftrag", `${own.number}`);
    add("Artikel", own.article);
    add("Arbeitsgang", own.step);
    add("Gut / Soll", `${count(own.good)} / ${count(own.target)}`);
    add("Ausschuss · Nacharbeit", `${count(own.scrap)} · ${count(own.rework)}`);
    for (const [name, { planned, real }] of [["Rüsten", own.times.setup], ["Fertigen", own.times.run]])
      add(`${name}, Ist / Plan`, `${span(real)} / ${span(planned)}`);
    add("Restzeit", span(own.left));
    if (own.ends) add("Voraussichtlich fertig", time(own.ends));
    add("Liefertermin", day(own.due), own.ends && own.ends.slice(0, 10) >= own.due);
    nodes.push(facts, make("progress", null, { value: own.good, max: own.target, "aria-label": "Gute Stücke" }));
    if (own.link) {
      const line = make("p");
      line.append(make("a", "Auftrag in NABS öffnen", { href: own.link, target: "_blank", rel: "noopener noreferrer" }));
      nodes.push(line);
    }
  }
  const queue = state.queues[one.group];
  nodes.push(make("h3", queue.count ? `${queue.count === 1 ? "1 Auftrag wartet" : `${queue.count} Aufträge warten`} vor ${one.group}` : `Vor ${one.group} wartet nichts`));
  if (queue.count) {
    const list = make("ol");
    for (const job of queue.first) list.append(make("li", `${job.number}: ${count(job.quantity)} × ${job.article}, bis ${day(job.due)}`));
    nodes.push(list);
  }
  if (state.nabs) nodes.push(make("p", connection(state.nabs)[0], { class: "erp" }));
  return nodes;
}

/** How the shop and NABS get on, and whether somebody has to look after it. "gleich" only right after a comparison without anything open. */
function connection(nabs) {
  const many = (number, one, more) => `${count(number)} ${number === 1 ? one : more}`;
  const trouble = [nabs.stuck && `${many(nabs.stuck, "Buchung wird", "Buchungen werden")} wiederholt, weil NABS ablehnt`,
    nabs.refused && `${many(nabs.refused, "Buchung", "Buchungen")} von NABS abgelehnt`,
    nabs.unclear && `${many(nabs.unclear, "Maschinenmeldung", "Maschinenmeldungen")} unklar: bitte prüfen`,
    nabs.differences && many(nabs.differences, "Abweichung", "Abweichungen")].filter(Boolean);
  if (nabs.away) trouble.unshift(`NABS ist nicht erreichbar. Die Werkstatt arbeitet weiter, ${many(nabs.waiting, "Meldung wartet", "Meldungen warten")}`);
  if (trouble.length) return [trouble.join(" · "), true];
  if (!nabs.checked) return ["Noch nicht mit NABS verglichen", false];
  if (nabs.short) return [`Mit NABS verbunden · ${many(nabs.short, "Fertigmeldung wartet", "Fertigmeldungen warten")} auf Material`, false];
  if (nabs.waiting) return [`Mit NABS verbunden · ${many(nabs.waiting, "Meldung", "Meldungen")} unterwegs`, false];
  return [`Mit NABS verbunden · Stückzahlen und Arbeitsschritte gleich, verglichen ${time(nabs.checked)}`, false];
}
function put(node, text) {
  if (node.textContent !== text) node.textContent = text;
}

function show() {
  if (!state) return;
  $("#clock").textContent = new Date(state.now).toLocaleString("de-DE", { weekday: "long", day: "numeric", month: "long", hour: "2-digit", minute: "2-digit" })+" Uhr";
  const { nabs, orders, totals } = state;
  const [link, bad] = state.preview ? ["Zeitraffer, nicht mit NABS verbunden", false] : connection(nabs);
  put($("#link"), link);
  $("#link").classList.toggle("bad", bad);
  document.body.classList.toggle("lapse", !!state.preview);
  const date = state.preview && new Date(state.preview+"T12:00").toLocaleDateString("de-DE", { weekday: "long", day: "numeric", month: "long" });
  put($("#notice"), state.preview ? `Zeitraffer: Vorschau auf ${date}. Nichts davon ist in NABS gebucht. 1 Sekunde = 10 Minuten.`
    : state.machines.every(m => m.status === "closed" || m.status === "down") ? "Gerade ist keine Schicht. Der Zeitraffer zeigt den nächsten Arbeitstag." : "");
  const one = state.machines.find(m => m.name === chosen);
  $("#machine").replaceChildren(...(one ? machine(one) : [make("h2", "Maschine wählen"), make("p", "Klicken Sie in der Halle oder in der Liste auf eine Maschine.")]));
  const working = state.machines.filter(m => m.status === "run" || m.status === "setup").length;
  $("#numbers").replaceChildren(...[
    [working, "Maschinen und Plätze arbeiten"], [state.machines.filter(m => m.status === "down").length, "stehen mit Störung"],
    [orders.waiting+orders.working, "Aufträge in Arbeit"], [orders.outside, "außer Haus"], [orders.material, "warten auf Rohteile"],
    [totals.shipped, "Aufträge versandt"], [totals.pieces, "gute Stücke"], [totals.scrap, "Ausschuss"]
  ].map(([value, name]) => { const box = make("div", name); box.prepend(make("strong", count(value))); return box; }));
  const focused = document.activeElement?.dataset?.machine;
  $("#table").replaceChildren(...state.machines.map(m => {
    const row = make("tr"), cell = make("td"), button = make("button", m.name, { type: "button", "data-machine": m.name });
    button.addEventListener("click", () => { choose(m.name); $("#machine").scrollIntoView({ block: "nearest" }); });
    cell.append(button);
    const status = make("td");
    status.append(make("span", STATUS[m.status]+(m.reason ? `: ${m.reason}` : ""), { class: "status "+m.status }));
    row.append(cell, status, ...[m.work && `${m.work.number} ${m.work.article}`, m.work?.step, m.work && `${count(m.work.good)} / ${count(m.work.target)}`,
      m.work?.ends && time(m.work.ends), state.queues[m.group].count].map(text => make("td", text ?? "–")));
    return row;
  }));
  if (focused) document.querySelector(`[data-machine="${focused}"]`)?.focus({ preventScroll: true });
  $("#yard").hidden = $("#gate").hidden = !state.yard;
  if (state.yard) showYard(state.yard);
  hall?.update(state);
}

const TRUCK = { expected: "unterwegs", waiting: "am Tor", unloaded: "abgeladen, wird gezählt", counted: "gezählt, wird eingelagert", stored: "eingelagert" };
const TASK = { unload: "lädt ab", check: "zählt und prüft", store: "lagert ein" };
/** Trucks, people and shelves. What lies on a shelf is what NABS says. */
function showYard(yard) {
  const mistakes = load => [load.short && `${count(load.short)} zu wenig`, load.broken && `${count(load.broken)} beschädigt`, load.wrong && "falscher Artikel", load.surplus && `${count(load.surplus)} zu viel`].filter(Boolean);
  $("#people").textContent = yard.people.map(one => `${one.name} ${one.task ? `${TASK[one.task]} (${one.number}, noch ${span(one.left)})` : yard.open ? "ist frei" : "hat Pause oder Feierabend"}`).join(" · ");
  const { trucks, pieces, short, broken, wrong, surplus } = yard.totals;
  $("#came").textContent = `Bisher ${count(trucks)} LKW mit ${count(pieces)} guten Rohteilen. Reklamiert: ${count(short)} zu wenig, ${count(broken)} beschädigt, ${count(wrong)} falsch, ${count(surplus)} zu viel.`;
  const aside = [...document.querySelectorAll("#yard .scroll")].map(one => one.scrollLeft);
  $("#trucks").replaceChildren(yard.trucks.length ? table(["LKW zu Bestellung", "Ankunft", "Stand", "Ladung", "Beanstandet"], yard.trucks.map(one => [one.number, time(one.arrived ?? one.due),
    one.status === "waiting" && yard.people.some(own => own.task === "unload" && own.number === one.number) ? "wird abgeladen" : TRUCK[one.status],
    one.loads.length === 1 ? `${count(one.loads[0].ordered)} × ${one.loads[0].article}` : `${one.loads.length} Artikel, ${one.pallets} Paletten`,
    one.loads.flatMap(load => mistakes(load).map(text => `${load.article}: ${text}`)).join(", ") || "–"])) : make("p", "Gerade ist kein LKW unterwegs."));
  $("#shelves").replaceChildren(yard.shelves.length ? table(["Rohteil", "Regal", "Bestand", "davon noch am Tor", "bestellt"],
    yard.shelves.map(one => [one.article, one.shelf || "–", count(one.stock), count(one.gate), count(one.on_order)])) : make("p", "Noch nicht von NABS gelesen."));
  document.querySelectorAll("#yard .scroll").forEach((one, n) => { one.scrollLeft = aside[n] ?? 0; });
}

for (const [name, title] of Object.entries(QUESTIONS)) {
  const button = make("button", title, { type: "button", "aria-pressed": "false" });
  button.addEventListener("click", () => ask(name, button));
  $("#buttons").append(button);
}
async function ask(name, button) {
  const all = [...document.querySelectorAll("#buttons button")];
  all.forEach(b => { b.disabled = true; b.setAttribute("aria-pressed", b === button); });
  $("#answer").replaceChildren(make("p", "NABS rechnet …"));
  try {
    const response = await fetch("/ask/"+name);
    if (!response.ok) throw new Error(response.status);
    const answer = await response.json(), nodes = [make("strong", answer.answer)];
    if (answer.note) nodes.push(make("small", answer.note));
    if (answer.options) nodes.push(table(["Zweite Schicht", "Danach zu spät", "Termine ändern sich"], answer.options.map(o => [o.name, o.late, o.changed])));
    if (answer.rows?.length) nodes.push(table(["Auftrag", "Liefertermin", "Fertig bisher", "Fertig dann", "Folge"],
      answer.rows.map(r => [r.number, r.due, r.before, r.after, r.late === r.was_late ? r.late ? "bleibt zu spät" : "–" : r.late ? "jetzt zu spät" : "jetzt rechtzeitig"])));
    if (answer.changed > answer.rows?.length) nodes.push(make("p", `Insgesamt ändern sich ${answer.changed} Aufträge.`));
    $("#answer").replaceChildren(...nodes);
  } catch {
    $("#answer").replaceChildren(make("p", "NABS antwortet gerade nicht. Bitte in einer Minute noch einmal fragen."));
  }
  all.forEach(b => { b.disabled = false; });
  button.focus();
}
function table(names, rows) {
  const box = make("div", null, { class: "scroll", tabindex: "0", role: "region", "aria-label": names[0] }), own = make("table"), head = make("tr"), body = make("tbody"), top = make("thead");
  head.append(...names.map(name => make("th", name)));
  body.append(...rows.map(row => { const line = make("tr"); line.append(...row.map(cell => make("td", cell))); return line; }));
  top.append(head);
  own.append(top, body);
  box.append(own);
  return box;
}

/** The shop as it is, or its next working day in time lapse, which ends by itself. */
function follow(lapse) {
  source?.close();
  source = new EventSource(lapse ? "/preview" : "/events");
  source.onmessage = event => { state = JSON.parse(event.data); show(); };
  source.addEventListener("end", () => follow(false));
  source.onerror = () => {
    if (lapse) return follow(false);
    $("#link").textContent = "Die Verbindung zur Werkstatt ist unterbrochen. Sie kommt von selbst zurück.";
    $("#link").classList.add("bad");
  };
  $("#lapse").textContent = lapse ? "Zurück zur Gegenwart" : "Zeitraffer: nächster Arbeitstag";
  $("#lapse").onclick = () => follow(!lapse);
}
follow(false);
$("#home").addEventListener("click", () => hall?.home());
$("#gate").addEventListener("click", () => hall?.goods());
createHall($("canvas"), $("#labels"), choose).then(made => { hall = made; $("#loading").remove(); show(); }, error => {
  console.error(error);
  $("#loading").textContent = "Die 3D-Ansicht braucht WebGL. Die Liste unten zeigt dasselbe.";
});
