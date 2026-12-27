(* One job at a time. Order is "<parts to make>;<name of the job>", for example "6;AO-00000007;4".
   The line takes a new Order when it is free; the same one again changes nothing. The infeed
   supplies the parts, the photo eye counts them, and Report says "<order>;<good parts>;<state>"
   with the state idle, running or done.
   Each is one variable, so a count is never read together with another job's name. *)
VAR_INPUT
  Order : STRING;
  Eye : BOOL;
  Supplied : DINT;
END_VAR
VAR_OUTPUT
  Report : STRING := ';0;idle';
  BeltRun : BOOL;
  Infeed : BOOL;
END_VAR
VAR
  Active : STRING;
  Target : DINT;
  Good : DINT;
  SuppliedBefore : DINT;
  Running : BOOL;
  PartSeen : R_TRIG;
  RunOut : TOF;
END_VAR

IF NOT Running AND Order <> Active AND FIND(Order, ';') > 1 THEN
  Active := Order;
  Target := STRING_TO_DINT(LEFT(Order, FIND(Order, ';') - 1));
  Good := 0;
  SuppliedBefore := Supplied;
  Running := Target > 0;
END_IF;

PartSeen(CLK := Eye);
IF PartSeen.Q AND Running THEN
  Good := Good + 1;
  Running := Good < Target;
END_IF;

(* the last part still travels to the sink *)
RunOut(IN := Running, PT := T#3s);
BeltRun := RunOut.Q;
Infeed := Running AND Supplied - SuppliedBefore < Target;

Report := CONCAT(Active, ';');
Report := CONCAT(Report, DINT_TO_STRING(Good));
IF Running THEN
  Report := CONCAT(Report, ';running');
ELSIF Active = '' THEN
  Report := CONCAT(Report, ';idle');
ELSE
  Report := CONCAT(Report, ';done');
END_IF;
