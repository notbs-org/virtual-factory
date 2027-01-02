import test from "node:test";
import assert from "node:assert/strict";
import {lineChanges, workshopChanges} from "./monitor.mjs";

test("counting is separate from booking, including after switching lots", () => {
  const live = {watching:true, connected:true, order:{number:"AO-1",done:1}, counted:1};
  const counted = {...live, counted:2};
  assert.deepEqual(lineChanges(live,counted).map(x=>x.kind), ["sensor"]);
  const done = {...counted, order:{number:"AO-1",done:2}};
  assert.deepEqual(lineChanges(counted,done).map(x=>x.kind), ["confirmed"]);
  assert.deepEqual(lineChanges(done,done), []);
  const example = lineChanges(done,{...done, connected:false, link:"private", frame:{secret:1}});
  assert.ok(example.every(x=>x.demo && x.kind!=="confirmed"));
  assert.ok(!JSON.stringify(example).match(/private|secret/));
});

test("no preview bookings, no claims of agreement with reports pending", () => {
  const state={nabs:{checked:"12:00"},machines:[{name:"A", status:"free"}],totals:{pieces:1}};
  assert.deepEqual(workshopChanges(null,{...state,preview:"2027-01-04"}),[]);
  assert.equal(workshopChanges(null,state)[0].kind,"checked");
  for (const key of ["away","waiting","refused","stuck","unclear","differences"])
    assert.equal(workshopChanges(state,{...state,nabs:{...state.nabs,[key]:1}})[0].kind,"pending");
  assert.deepEqual(workshopChanges(state,state),[]);
});
