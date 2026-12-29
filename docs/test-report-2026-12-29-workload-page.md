# The workload page with a real plant, 29 December 2026

NABS **2026.12.29.5**, demo company, invented data only. Looked at as the person who plans production, with the
three lines of the [bottleneck test](test-report-2026-12-29-bottleneck.md#the-plant) as machine groups: Vormontage
(8 h a day), Endmontage Nord (8 h) and Endmontage Süd (3 h), and three customer orders for 4, 6 and 3 machines, due 15 January.
Nothing in NABS was changed. This is feedback for the Core and UI agents, not a decision.

## What is good

- One look shows where it gets tight: red, with a warning sign, not by color alone.
- A click on a week names the orders in it with their hours, the largest first.
- Moving a step works: Nord went from 125 % to 100 %, Süd from 0 % to 67 %, at once.
- Groups, hours and other hours for a while are quick to enter. There are no routings to maintain.

## What misleads

Most important first. 1 to 3 should come before any planning feature: until then a planner cannot trust the page.

### 1. Finished machines are "not done in time"

![The order whose 4 machines are finished is shown as too late](images/workload-finished-but-late.png)

All 4 guards and all 4 machines of SO-00000051 were reported finished. After Nord was entered as closed the
page says for this order: **"Wird zu spät"**, done on 19 January, next step VF-GUARD, 20 h left. Nord is at 100 % in week 3, 16 of its
40 h for these machines. SO-00000052 has 2 of 6 machines finished and still counts with all its 30 h.

The page "Montageaufträge" knows better: 4 of 4, "Fertig". This is [point 2](test-report-2026-12-29-bottleneck.md#2-a-work-step-does-not-know-its-assembly-order)
of the list for the Core; here is what it does to the person who reads the page.

**Better:** link a step to its assembly order; open hours follow the open pieces, a finished order is done.

### 2. "Wird zu spät (0)" although the week is at 125 %

Nord had 50 h of work in a week of 40 h. All three orders said "Fertig am 14.01.2027", and none was too late. NABS
plans each order as if it were alone. That is described in the contract, but not on the page: 10 h do not fit, so at least
one of the three dates is wrong.

**Better, without planning a sequence:** mark orders with a step in a week over 100 % as at risk, for example "Woche zu
voll", count them in a filter of their own, and do not show "Fertig am" as if it were certain.

### 3. "Ohne Stunden" is mostly a false alarm

37 of 50 orders were marked, with "Auch diese Aufträge kosten Zeit". Compared with their assembly orders:

| Orders "Ohne Stunden" | |
|---|---|
| everything assembled already | 23 |
| no article with a bill of materials and no assembly order | 11 |
| **assembly really open** | **3** |

In the demo data as delivered it is 1 of 12. The three that matter are lost among the others, and they stand first in the list.

**Better:** mark only orders with open assembly, or with a bill of materials and no assembly order yet. Leave the others out of the page.

### 4. An open quotation shows 0 %

"Montage" says 0 % in week 53 with a hatched bar that is nearly full. The number counts orders only, the bar both. "Inbetriebnahme" in week 2 is at 100 % with orders and at 104 % with quotations; nothing on the page shows that.

**Better:** "0 % · 90 % mit Angeboten", or the second number below the first. The text for screen readers already says it.

## What is missing on the way to the solution

5. **From the full week to the change.** The week names the orders, but its link leads to the customer order. To move a step one closes
   the week, finds the order among 50, opens it, edits all its steps and picks a group from a list that does not say
   who has room. *Better:* "Verlegen" next to each order in the week, with the groups that can do the work and their free
   hours in that week. That needs to know [who can stand in](test-report-2026-12-29-bottleneck.md#3-nabs-does-not-know-which-group-can-stand-in-for-another).
6. **The effect before saving.** Only after saving does one see what became of the other group, and everybody else sees it, too
   ([point 4](test-report-2026-12-29-bottleneck.md#4-no-answer-to-what-if)).
7. **"zu" does not say why.** A breakdown and a holiday look the same; the reason that was entered shows only in the dialog of the group.
8. **Problems first.** The list is sorted by delivery date, so orders without any hours come first. Too late and at risk belong at the top.
