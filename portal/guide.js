// Only static, translated editorial content is interpolated here.
export function guide(page,t,link) {
  const steps=[
    ["M4 3h16v18H4z M8 8h8M8 12h8M8 16h4", t("Auftrag annehmen","Accept the order"),
      t("Ein Kunde bestellt Wellen aus Stahl. Menge und Liefertermin geben der Werkstatt das Ziel vor.","A customer orders steel shafts. Quantity and delivery date set the target.")],
    ["M2 7l10-5 10 5v10l-10 5-10-5z M2 7l10 5 10-5M12 12v10M7 5l10 5",t("Rohteile sichern","Secure materials"),
      t("Die Werkstatt prüft den Bestand. Sind Rohteile knapp, wartet der Auftrag auf die nächste Lieferung.","The workshop checks stock. If blanks are scarce, the order waits for the next delivery.")],
    ["M3 4h18v16H3z M3 9h18M8 2v4M16 2v4M7 13h5M12 16h5",t("Kapazität prüfen","Check capacity"),
      t("Sägen, Drehen und Prüfen brauchen Maschinenzeit. Probiere aus, wie eine zusätzliche Schicht die Termine verändert.","Sawing, turning and inspection take machine time. Try an extra shift to see how dates change.")],
    ["M3 5h18v15H3z M7 5v7h10V5M12 5v4M7 16h3M16 16h1",t("Rüsten und fertigen","Set up and run"),
      t("Wähle einen Arbeitsplatz. Vergleiche die geplante Rüstzeit mit der tatsächlichen Zeit und beobachte den Stückzähler.","Select a workstation to compare planned and actual setup time and follow the piece count.")],
    ["M4 12l5 5L20 5 M3 21h18",t("Qualität prüfen","Check quality"),
      t("Gutstücke gehen weiter. Nacharbeit bindet erneut Kapazität. Ausschuss zählt nicht zur fertigen Menge.","Good parts move on. Rework uses capacity again. Scrap is excluded from finished quantities.")],
    ["M2 6h12v11H2zM14 10h4l4 4v3h-8 M5 19a2 2 0 1 0 4 0a2 2 0 1 0-4 0 M16 19a2 2 0 1 0 4 0a2 2 0 1 0-4 0",t("Buchen und versenden","Book and ship"),
      t("Der Connector meldet fertige Mengen an NABS. Der Versand schließt den Weg bis zum Kunden ab.","The connector reports completed quantities to NABS. Shipment completes the journey to the customer.")]
  ];
  page.innerHTML=`
    <article class="guide">
      <h2>${t("Vom Kundenauftrag zum fertigen Produkt","From sales order to finished product")}</h2>
      <p class="lead">${t("Zwei Simulationen, zwei getrennte Firmen. In der Werkstatt verfolgst du viele Aufträge über Wochen. An der Montagelinie siehst du jede einzelne Buchung eines Loses.",
        "Two simulations, two separate companies. Follow weeks of orders in the workshop or watch each individual booking on the assembly line.")}</p>
      <a href="#technik">${t("Direkt zu den Kommunikationsprotokollen","Jump to communication protocols")} ↓</a>
      <ol class="steps">${steps.map(([icon,title,text],i)=>`<li><svg viewBox="0 0 24 24" aria-hidden="true"><path d="${icon}"/></svg>
        <h3>${title}</h3><p>${text}</p><a href="${link(i===2?"/planung":"/")}">${i===2?t("Planung testen","Try planning"):t("Zur Werkstatt","Open workshop")} →</a></li>`).join("")}</ol>
      <section class="feature"><div class="label">BG-4004 · ${t("Montagelinie","Assembly line")}</div>
        <h2>${t("Gezählt oder schon gebucht?","Counted or already booked?")}</h2>
        <p>${t("Zwei Roboter montieren sechs Schutzeinrichtungen pro Los. Die Lichtschranke zählt ein Teil. Erst nach der Bestätigung von NABS steigt der gebuchte Bestand. Pro Stück werden vier Zaunelemente, ein Näherungsschalter und 16 Stellfüße verbraucht.",
        "Two robots assemble six safety guards per lot. The light barrier counts each part. Bookings advance after NABS confirms the operation. Each unit consumes four fence panels, one proximity switch and 16 levelling feet.")}</p>
        <p>${t("Ohne Zuschauer oder bei Wartung läuft ein lokales Beispiel. Mit Zuschauern kann das nächste Los in der Demofirma starten. Ein begonnenes ERP-Los läuft auch dann zu Ende, wenn du gehst. Alle Besucher teilen sich die Linie und bewegen nur ihre eigene Kamera.",
        "Without viewers or during maintenance the line runs a local example. With viewers the next lot can start in the demo company. An ERP lot finishes even if you leave. Everyone sees the same line and controls only their own camera.")}</p>
        <a href="${link("/montagelinie")}">${t("Montage beobachten","Watch assembly")} →</a>
      </section>
      <section id="technik">
        <h2>${t("Unter der Haube","Under the hood")}</h2>
        <p>${t("Öffne „Ereignisse“ in einer Live-Ansicht. Ein Klick auf eine Zeile erklärt die beobachtete Änderung. Der Browser erhält ausgewählte Zustände über HTTPS. Zugangsdaten und interne Rohprotokolle bleiben auf dem Server.",
          "Open Events in a live view. Select a row to explain a change. The browser receives selected states over HTTPS. Credentials and raw logs stay on the server.")}</p>
        <div class="flows">
          <div><h3>${t("Werkstatt","Workshop")}</h3><b>${t("36 Arbeitsplätze","36 workstations")}</b>
          <span>↕ ${t("Simulation","Simulation")}</span><b>Connector · SQLite</b><span>↕ HTTPS / REST / JSON</span><b>NABS · ${t("Werkstatt","Workshop")}</b></div>
          <div><h3>${t("Montagelinie","Assembly line")}</h3><b>OIP · ${t("SPS","PLC")}</b>
          <span>↕ MQTT</span><b>Bridge</b><span>↕ HTTPS / REST / JSON</span><b>NABS · ${t("Demo","Demo")}</b></div>
        </div>
        <div class="flow">${t("Beide Ansichten","Both views")} → HTTPS / SSE → Three.js / WebGL 2</div>
        ${[
          ["HTTPS · REST · JSON · OAuth 2.0",t("Technische Zugänge authentifizieren sich über OAuth 2.0. Der Connector und die Bridge senden strukturierte Daten an die NABS-API. Die Planung hat einen eigenen Lesezugang und nutzt workload:try für unverbindliche Berechnungen.",
          "Service clients authenticate via OAuth 2.0. The connector and bridge send structured data to the NABS API. Planning has separate read access and uses workload:try for temporary calculations.")],
          ["MQTT · SPS / PLC · Structured Text",t("OIP führt die Steuerung der Montagelinie aus. Die Bridge übergibt Auftrag und Freigabe über MQTT. Die Steuerung meldet den Zähler zurück. Der Browser hat keinen Zugang zum MQTT-Broker.",
          "OIP runs the assembly line controller. The bridge sends the order and release via MQTT. The controller reports its counter. The browser cannot access the MQTT broker.")],
          ["OPC UA · MQTT · REST",t("Factory unterstützt optional Maschinen mit eigenen Protokollen. In dieser Werkstatt meldet die Simulation direkt an den Connector. MQTT ist hier an der Montagelinie aktiv.",
          "Factory optionally supports machines with their own protocols. In this workshop the simulation reports directly to the connector. MQTT is active on the assembly line.")],
          ["SQLite · "+t("Wiederanlauf","Recovery"),t("Ein Journal bewahrt den Simulationsstand und offene Meldungen auf. Nach einer Unterbrechung werden dieselben IDs erneut verwendet, um Doppelbuchungen zu vermeiden. Das führende ERP ist NABS.",
          "A journal keeps simulation state and pending reports. Retries reuse identifiers to prevent duplicate bookings. NABS is the system of record.")],
          ["SSE · Three.js · WebGL 2",t("Server-Sent Events liefern Zustände an den Browser. Three.js zeichnet die 3D-Szene lokal. Der Zeitraffer spielt eine Kopie des nächsten Arbeitstags ab. Neue Aufträge und Lieferungen dieses Tages fehlen darin.",
          "Server-Sent Events carry snapshots to the browser. Three.js renders the scene locally. Time lapse plays a copy of the next working day and excludes new orders and deliveries for that day.")]
        ].map(([label,body])=>`<details><summary>${label}</summary><p>${body}</p></details>`).join("")}
        <p>${t("Alle Geschäftsdaten sind erfunden. Die öffentliche NABS-Demo wird nachts zurückgesetzt. Die Werkstatt hat ihr eigenes ERP und läuft über Nacht weiter.",
        "All business data is fictional. The public NABS demo resets nightly. The workshop uses its own ERP and continues overnight.")}</p>
      </section>
    </article>`;
  if (location.hash==="#technik") document.getElementById("technik").scrollIntoView();
}
