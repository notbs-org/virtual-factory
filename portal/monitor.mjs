// Only report observed changes. A snapshot is not a trace of individual packets.
export function lineChanges(old, now) {
  const result = [];
  if (!now.order || !now.watching) return result;
  const fresh = !old || old.order?.number !== now.order.number || old.connected !== now.connected;
  const add = (kind, value) => result.push({ kind, value, demo: !now.connected });
  if (fresh) add("order", now.order.number);
  if (fresh || old.plc !== now.plc) add("plc", now.plc || "idle");
  if (fresh || old.counted !== now.counted) add("sensor", now.counted);
  if (fresh || old.order.done !== now.order.done)
    add(now.connected ? "confirmed" : "local", now.order.done);
  return result;
}

export function workshopChanges(old, now) {
  if (now.preview) return [];
  const result = [];
  const before = old?.nabs, current = now.nabs;
  if (!before || before.away !== current.away || before.checked !== current.checked ||
      before.waiting !== current.waiting || before.differences !== current.differences ||
      before.refused !== current.refused || before.stuck !== current.stuck || before.unclear !== current.unclear) {
    const warning = current.away || current.waiting || current.differences || current.refused || current.stuck || current.unclear;
    result.push({kind: warning || !current.checked ? "pending" : "checked", value: current.checked || "–"});
  }
  for (const m of now.machines) {
    const last = old?.machines.find(x => x.name === m.name);
    if (last && m.status !== last.status) result.push({kind:"machine", value:m.name, status:m.status});
  }
  for (const key of ["pieces", "shipped", "orders"]) {
    if (!old || old.totals[key] !== now.totals[key]) result.push({kind:key, value:now.totals[key]});
  }
  return result;
}
