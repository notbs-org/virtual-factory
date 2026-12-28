(* An assembly line: a carrier stops at two robots, each fits one part, the counting eye counts the
   finished unit. One job at a time. Order is "<units to make>;<name of the job>", for example
   "6;AO-00000007;4". The line takes a new Order when it is free; the same one again changes
   nothing. The line works only while Release is above 0 and changes at least every 5 seconds.
   Otherwise the job is held: belts and feeders stop, a robot finishes its move and starts no other;
   the count stays.
   Report says "<order>;<good units>;<state>" with the state idle, running, held or done.
   Each is one variable, so a count is never read together with another job's name. *)
VAR_INPUT
  Order : STRING;
  Release : DINT;
  Eye : BOOL;
  AtStation1, AtStation2 : BOOL;
  PartAReady, PartBReady : BOOL;
  Robot1Ready, Robot1Done, Robot2Ready, Robot2Done : BOOL;
  Carriers, PartsA, PartsB : DINT;
END_VAR
VAR_OUTPUT
  Report : STRING := ';0;idle';
  Belt1Run, Belt2Run, OutfeedRun, FeederARun, FeederBRun : BOOL;
  CarrierFeed, PartAFeed, PartBFeed : BOOL;
  Robot1Go, Robot2Go : BOOL;
  Light : INT;
END_VAR
VAR
  Active : STRING;
  Target, Good, Supplied : DINT;
  Running, Making, Moving : BOOL;
  Fitted1, Fitted2, Station2Taken : BOOL;
  Unit, Finished1, Finished2 : R_TRIG;
  Left1, Left2 : F_TRIG;
  Renewed : DINT;
  Silence : TON;
  RunOut : TOF;
END_VAR

IF NOT Running AND Order <> Active AND FIND(Order, ';') > 1 THEN
  Active := Order;
  Target := STRING_TO_DINT(LEFT(Order, FIND(Order, ';') - 1));
  Good := 0;
  Supplied := Carriers;
  Running := Target > 0;
END_IF;

Unit(CLK := Eye);
IF Unit.Q AND Running THEN
  Good := Good + 1;
  Running := Good < Target;
END_IF;

Silence(IN := Release = Renewed, PT := T#5s);
Renewed := Release;
Making := Running AND Release > 0 AND NOT Silence.Q;

(* the last unit still travels to the end *)
RunOut(IN := Running, PT := T#3s);
Moving := Making OR (RunOut.Q AND NOT Running);

(* every unit takes one carrier and one part from each feeder *)
CarrierFeed := Making AND Carriers - Supplied < Target;
PartAFeed := Making AND PartsA < Supplied + Target;
PartBFeed := Making AND PartsB < Supplied + Target;
FeederARun := Moving AND NOT PartAReady;
FeederBRun := Moving AND NOT PartBReady;

(* a robot starts when a carrier and its part are there *)
Finished1(CLK := Robot1Done);
Finished2(CLK := Robot2Done);
IF Finished1.Q THEN Fitted1 := TRUE; END_IF;
IF Finished2.Q THEN Fitted2 := TRUE; END_IF;
Robot1Go := Making AND AtStation1 AND PartAReady AND Robot1Ready AND NOT Fitted1 AND NOT Belt1Run;
Robot2Go := Making AND AtStation2 AND PartBReady AND Robot2Ready AND NOT Fitted2 AND NOT Belt2Run;

(* a carrier leaves with its part, station 1 only into a free station 2 *)
Left1(CLK := AtStation1);
Left2(CLK := AtStation2);
IF Left2.Q THEN Fitted2 := FALSE; Station2Taken := FALSE; END_IF;
IF Left1.Q THEN Fitted1 := FALSE; Station2Taken := TRUE; END_IF;
Belt1Run := Moving AND (NOT AtStation1 OR (Fitted1 AND NOT Station2Taken));
Belt2Run := Moving AND (NOT AtStation2 OR Fitted2);
OutfeedRun := Moving;

IF Making THEN Light := 1; ELSE Light := 2; END_IF;

Report := CONCAT(Active, ';');
Report := CONCAT(Report, DINT_TO_STRING(Good));
IF Making THEN
  Report := CONCAT(Report, ';running');
ELSIF Running THEN
  Report := CONCAT(Report, ';held');
ELSIF Active = '' THEN
  Report := CONCAT(Report, ';idle');
ELSE
  Report := CONCAT(Report, ';done');
END_IF;
