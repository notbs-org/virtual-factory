(* One job at a time: write JobId and Target, then Start. The infeed supplies Target parts, the
   photo eye counts them, and Report says "<job>;<good parts>;<idle|running|done>".
   Report is one variable, so the count can never be read together with another job's name.
   Start takes a job only once: sending it again after a lost message changes nothing. *)
VAR
  JobId : STRING;
  Target : DINT;
  Start : BOOL;
  Report : STRING := ';0;idle';
END_VAR
VAR_INPUT
  Eye : BOOL;
  Supplied : DINT;
END_VAR
VAR_OUTPUT
  BeltRun : BOOL;
  Infeed : BOOL;
END_VAR
VAR
  ActiveJob : STRING;
  ActiveTarget : DINT;
  Good : DINT;
  SuppliedBefore : DINT;
  Running : BOOL;
  PartSeen : R_TRIG;
  RunOut : TOF;
END_VAR

IF Start THEN
  Start := FALSE;
  IF NOT Running AND Target > 0 AND JobId <> ActiveJob THEN
    ActiveJob := JobId;
    ActiveTarget := Target;
    Good := 0;
    SuppliedBefore := Supplied;
    Running := TRUE;
  END_IF;
END_IF;

PartSeen(CLK := Eye);
IF PartSeen.Q AND Running THEN
  Good := Good + 1;
  Running := Good < ActiveTarget;
END_IF;

(* the last part still travels to the sink *)
RunOut(IN := Running, PT := T#3s);
BeltRun := RunOut.Q;
Infeed := Running AND Supplied - SuppliedBefore < ActiveTarget;

Report := CONCAT(ActiveJob, ';');
Report := CONCAT(Report, DINT_TO_STRING(Good));
IF Running THEN
  Report := CONCAT(Report, ';running');
ELSIF ActiveJob = '' THEN
  Report := CONCAT(Report, ';idle');
ELSE
  Report := CONCAT(Report, ';done');
END_IF;
