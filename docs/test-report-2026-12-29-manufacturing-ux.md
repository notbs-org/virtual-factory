# Usability of Manufacturing, 29 December 2026

NABS **2026.12.29.7**, demo company, invented data only, German interface. Looked at as the people who plan, build and
report: bills of materials, workload, assembly orders and "Bauen", with three customer orders for the
[three lines](test-report-2026-12-29-bottleneck.md#the-plant). Ten pages at 1440 px and at 390 px, an automatic accessibility
check (axe, WCAG 2.2 AA) on each, then the tasks clicked through. Nothing in NABS was changed.
This is feedback for the Core and UI agents, not a decision.

## In short

Each page is tidy. What is missing is the thread between them: a worker cannot see **what to build next**, a planner cannot get
from a full week **to the change**, and the way out of "parts missing" can end at a page that says nothing is missing.

## What is good

- An assembly order says what is at risk, why, and by when: "frühestens am 24.02. fertig, nach dem Liefertermin 26.01.".
- "Fertig melden" is short, fills in the open quantity and says for how many pieces the parts suffice. A report can be taken back where it stands.
- "Bauen" answers "what do I need for this" in one step, up to the draft purchase orders.
- `AO-00000005` in the search opens that order at once.
- Accessibility: one finding on the 20 views (below). No page is wider than a phone; the machine group stays in view while the weeks scroll. The dark mode of the workload is readable.

## What to improve, most important first

### 1. "Was fehlt" leads to "nothing is missing"

![The page behind the button: every part has 0 missing](images/assembly-whats-missing.png)

AO-00000005 says "Teile fehlen · 0 von 6 baubar". Its main button "Was fehlt" opens the customer order in Sales, where every line
has "Fehlt 0" and the text is "Für diesen Auftrag muss nichts bestellt werden". What is missing are 6 guards, and they are
being built in AO-00000006. The button is made for parts one buys. AO-00000001 has a related gap: its next step is
"1 × BG-4001 bauen", but the two highlighted buttons are "Was fehlt" and "Liefertermin vorschlagen"; the right one, "Vormontieren", is far down in the table.

**Better:** the main button follows the reason: "AO-00000006 öffnen" when the part is being built, "Vormontieren" when it has to be, "Was fehlt" only when
something has to be bought. One highlighted button per page, as the UI rules ask.

### 2. The list of assembly orders does not say what to do next

![Eight assembly orders, six of them "In Montage"](images/assembly-orders-list.png)

- **No date.** Neither the delivery date nor the planned start is there, so nobody can tell what is urgent.
- **"In Montage" for everything.** AO-00000005 cannot be started, AO-00000006 can, nobody has touched either: same word, same symbol.
- **Oldest first, finished ones included.** The page loads 50 orders by number. After some months the first page is history.
- **Text search covers only the loaded rows** (read in the code, `assembly-orders.ts`): an article name on a later page is not found until "load more".

**Better:** open orders by default, by delivery date, with the states "Wartet auf Teile", "Kann gebaut werden", "Begonnen", "Fertig". That is the
worker's to-do list, without a new page. The API needs the date and "how many can be built" in the list, and the search on the server.

### 3. Assembly order and workload do not know each other

The assembly order shows no machine group, no hours and no planned day. The workload names it, but only as text without a link.
A click on an order in a full week opens the order file at "Chronik"; the work steps are behind another tab. This is the visible side of
[point 2](test-report-2026-12-29-bottleneck.md#2-a-work-step-does-not-know-its-assembly-order) for the Core.

**Better:** "Endmontage Nord · 24 h · KW 2" on the assembly order, a link back from the workload, and "Verlegen" in the week itself.

### 4. The workload page

The [report on that page](test-report-2026-12-29-workload-page.md) still holds; in the code of .7 only the messages of the forms and the width of the table changed. In addition:

- **0 % everywhere.** 71 of the 84 cells say "0 %"; 57 of them have no quotation either. *Better:* leave empty weeks empty or gray.
- **The keyboard needs 92 stops** to get from "+ Maschinengruppe" past the table to the orders. *Better:* one stop for the table and arrow keys inside, or only weeks with work as buttons.
- **On the phone** two to three weeks are visible and overload further right is hidden. *Better:* a line on top, "Zu voll: Fräsen KW 2, KW 3, Endmontage Nord KW 2", as links. It would help on the desktop, too.
- **1 ×** below the name does not say what it counts. *Better:* "1 Platz · 40 Std./Woche".

### 5. "Bauen" and "Montageaufträge" are hard to tell apart

Both are about building and both have "Fertig melden". "Bauen" is for stock, but does not say so. It claims "Es wurde noch nichts fertig
gemeldet" although assembly orders were reported finished the same minute.

**Better:** call it "Auf Lager bauen", and say "Noch nichts auf Lager gebaut".

### 6. Bills of materials

- **Old version first.** For BG-4001 "Bauen" offers v1.0 above v1.1; Enter takes the old one. *Better:* newest released version first, older ones marked.
- **Search opens something else.** In the bill of materials list, `MCH-1001` and Enter opens the product file of machine MCH-1001-000001. *Better:* with the page as context, a hit on this page comes first.
- **Two rows of tabs and five symbols without words** on one page. *Better:* names on the buttons, rare ones in the three-dot menu.
- **"Artikel öffnen" and "Fertig melden" are plain links**, elsewhere they are buttons with a symbol. "Fertig melden" also stands there while the page says "Noch nicht bereit".
- **One row per version** makes the list long. *Better:* one row per article with its current version.

### 7. Small things

- Reporting a guard finished says it is "versandbereit". The four guards of AO-00000004 go into AO-00000003. *Better:* "für AO-00000003 reserviert".
- Once the guards are finished, the next step "Einbauen in AO-…" is a link in the margin. *Better:* make it the main button.
- In "Was fehlt" name and number run together: "Test VF-GUARDVF-GUARD".
- The same order is "Offen" in the order file and "In Montage" elsewhere, and the order file shows the stage "Beschaffung" although nothing is to be bought.
- A link to a bill of materials or a customer order without the company in the address says "Dieser Link gehört zu einer Firma, in der du das nicht öffnen darfst", even for the administrator of the only company. Assembly orders open without it.
- axe: the info symbol at "Gültig am" in the list of bills of materials is too small to hit (target size).

## Checked again on 2026.12.29.8

The same orders and clicks on 2026.12.29.8. Manufacturing, Inventory and Sales did not change in that release; the workload got a
chart next to the figures.

| Point | 2026.12.29.8 |
|---|---|
| 1 "Was fehlt" leads to "nothing is missing" | open |
| 2 list of assembly orders | open |
| 3 assembly order without group, hours, day | open |
| 4 "0 %" everywhere | **solved in the chart**, unchanged in the figures |
| 4 keyboard (94 stops now), weeks on the phone, "1 ×" | open |
| 5 "Bauen" | open |
| 6 old version first, search opens a product file | open |
| 7 "versandbereit", link without the company | open |
| [Workload page](test-report-2026-12-29-workload-page.md), 1: finished machines are "Wird zu spät" | open |
| Workload page, 2: "Wird zu spät (0)" with a week at 125 % | open |
| Workload page, 3: "Ohne Stunden" (12 of 22) | open |
| Workload page, 4: quotations | **solved in the chart** up to a full week, see below |

![The chart: columns against a dashed line for the full week](images/workload-chart.png)

The chart is the better view: empty weeks are empty, 137 % stands higher than 125 %, the full week is a line, the choice survives a reload.
No findings from axe; phone and dark mode work. Four things would make it better:

- **Overload by quotations has no number.** "Inbetriebnahme" in week 4 is at 189 % with them, without a warning or a figure. "Fräsen" in week 3 says 132 % on top of a column of 168 %.
- **It is tall.** Seven groups take more than a screen, the orders come after that. *Better:* rows half as high.
- **Which view is on** is hard to see: both buttons look nearly the same.
- **The chart should be the default.** Who does not find the button still sees "0 %" everywhere.

## Checked again on 2026.12.29.9 and .10

The same orders and clicks, plus the 330 orders of the [workshop](test-report-2026-12-29-workshop.md). **Most of this report is solved.**
2026.12.29.10 changed only the interface; the open points below are the same there.

| Point | 2026.12.29.9 and .10 |
|---|---|
| 1 "Was fehlt" leads to "nothing is missing" | **solved**: the main button is "AO-00000358 öffnen", the order that builds the missing part |
| 2 list of assembly orders | **solved**: open ones by delivery date, "30 von 30 baubar", "Kann gebaut werden" or "Wartet auf Teile" |
| 3 assembly order without group, hours, day | **solved**: "Endmontage Nord · 24 h · KW 2", as a link |
| 4 "0 %" everywhere, "1 ×", overload hidden on the phone | **solved**: empty weeks are empty, "2 Plätze · 80 Std./Woche", a line "Zu voll" with links |
| 4 keyboard | open: 127 stops with 19 groups and a full shop (94 before with fewer groups, so not comparable) |
| 5 "Bauen" | **solved**: "Auf Lager bauen", "Noch nichts auf Lager gebaut" |
| 6 old version first | **solved**: v1.1 first, the other marked "ältere Version" |
| 6 search in the bills of materials opens a product file | open |
| 7 "versandbereit" | **solved**: "für AO-00000359 reserviert" |
| 7 link without the company | solved for bills of materials, **open for customer orders** |
| [Workload page](test-report-2026-12-29-workload-page.md), 1: finished machines are "Wird zu spät" | **solved** |
| Workload page, 2: "Wird zu spät (0)" with a full week | **solved**: "Woche zu voll" and "frühestens 11.01.2027" |
| Workload page, 3: "Ohne Stunden" | **solved**: 5 of 363 |

![An assembly order that waits names the order that builds its part](images/assembly-next-step.png)

![The workload with the line of full weeks](images/workload-too-full.png)

No findings from axe on the chart at 1360 px, on the phone and in dark mode, nor on the customer order and the assembly order in .10.
There an order that waits for all its parts no longer offers "Fertig melden". Still open:

- **The chart is not the default.** With a new browser the figures come first.
- **Overload by quotations still has no number**: "Inbetriebnahme" in week 4 stands high above the line without a figure, and is not in the line "Zu voll".
- **Rows are 110 px high.** With 19 groups the orders are three screens further down. *Better:* half as high.
- **"Woche zu voll" marks 133 of 363 orders** in a full shop. That is honest, but too many to act on; see [the queue](test-report-2026-12-29-workshop.md#for-the-core).

**2026.12.30.1:** the same points are open, no new findings from axe. The board "Auftragsdurchlauf" is looked at in the
[workshop report](test-report-2026-12-29-workshop.md#checked-again-on-202612302). **2026.12.30.2:** no change on these pages.

## Order of work on 2026.12.29.8

| | Point | Who |
|---|---|---|
| first | 1 main button by reason; 7 wording | UI |
| first | 6 newest version first | UI |
| next | 2 list with date and "can be built" | Core, then UI |
| next | 4 chart as default with a number for quotations, line with overload, keyboard | UI |
| then | 3 step linked to its assembly order | Core, then UI |
| then | 5 name, 6 the rest | UI |
