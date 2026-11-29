/* BON DES-006.5 offline receipt 29 Nov 2026. Append only. Raw failures 01/02 adjudicated fixture-blocked, retained in evidence. U09 not run. */
USE [DnD_Test];
GO
SET NOCOUNT ON;
SET XACT_ABORT ON;
DECLARE @S nvarchar(128)=N'STORY:AIDM-DES-006.5',@Story nvarchar(80)=N'AIDM-DES-006.5';
DECLARE @SHA char(40)='29efd6a7051c4da6f3afba9e26e273a6fe26843d';
DECLARE @Run nvarchar(120)=N'DES-006.5-20261129-BON-PEQUOD-OFFLINE-01';
DECLARE @T TABLE(Suffix nvarchar(2) PRIMARY KEY,Result nvarchar(20),Observed nvarchar(max),Evidence nvarchar(max),Notes nvarchar(max));
INSERT @T VALUES
(N'01',N'Blocked',N'wrong independent PC/monster transition',N'{"phase":"offline","raw_harness_result":"Fail","source_sha":"29efd6a7051c4da6f3afba9e26e273a6fe26843d","receipt_file":"Pasted text(20261129-171353).txt","detail":"BON fixture gave ASLEEP to Orc1 then expected Orc1 to hit. Engine correctly skipped it; Orc2 hit Evro HP8->7; intended source not triggered. No production failure established."}',N'BON fixture gave ASLEEP to Orc1 then expected Orc1 to hit. Engine correctly skipped it; Orc2 hit Evro HP8->7; intended source not triggered. No production failure established.'),
(N'02',N'Blocked',N'Shared U01/U02 battle: wrong independent PC/monster transition',N'{"phase":"offline","raw_harness_result":"Fail","source_sha":"29efd6a7051c4da6f3afba9e26e273a6fe26843d","receipt_file":"Pasted text(20261129-171353).txt","detail":"Same shared battle; actual Orc1 ASLEEP from Alho hit HP6->5, expiry at 10s and public message demonstrated. Retest shared battle."}',N'Same shared battle; actual Orc1 ASLEEP from Alho hit HP6->5, expiry at 10s and public message demonstrated. Retest shared battle.'),
(N'03',N'Pass',N'Forged event, wrong code/target/source/operation, unauthorised duration and wrong independently supplied target rejected; real committed hit preserved; miss cannot issue condition.',N'{"phase":"offline","raw_harness_result":"Pass","source_sha":"29efd6a7051c4da6f3afba9e26e273a6fe26843d","receipt_file":"Pasted text(20261129-171353).txt","detail":"Controlled invalid inputs through actual HTTP and direct bridge."}',N'Controlled invalid inputs through actual HTTP and direct bridge.'),
(N'04',N'Pass',N'One actor, distinct verified instances, independent provenance and 10/20s deadlines.',N'{"phase":"offline","raw_harness_result":"Pass","source_sha":"29efd6a7051c4da6f3afba9e26e273a6fe26843d","receipt_file":"Pasted text(20261129-171353).txt","detail":"Alho instances bon-instance-first and bon-instance-second."}',N'Alho instances bon-instance-first and bon-instance-second.'),
(N'05',N'Pass',N'Authentic 10s receipt expires first same-actor status exactly once; second remains.',N'{"phase":"offline","raw_harness_result":"Pass","source_sha":"29efd6a7051c4da6f3afba9e26e273a6fe26843d","receipt_file":"Pasted text(20261129-171353).txt","detail":"Direct real clock and bridge; Orc expiry also observed in shared HTTP case."}',N'Direct real clock and bridge; Orc expiry also observed in shared HTTP case.'),
(N'06',N'Pass',N'Second same-actor deadline expires in recovery; actual R1 10+590 and R2 10+10+580; shared expedition 1200s crosses 700 deadline; 61-round clock 610+0; exceptional closures unchanged.',N'{"phase":"offline","raw_harness_result":"Pass","source_sha":"29efd6a7051c4da6f3afba9e26e273a6fe26843d","receipt_file":"Pasted text(20261129-171353).txt","detail":"Actual receipt sequences 10,590;10,10,580; external verified expedition +600; direct long boundary 61 rounds, 0 top-up; pursuit/interrupted/aborted 0 top-up."}',N'Actual receipt sequences 10,590;10,10,580; external verified expedition +600; direct long boundary 61 rounds, 0 top-up; pursuit/interrupted/aborted 0 top-up.'),
(N'07',N'Pass',N'Indefinite through 600s; unverified removal rejected; authoritative REMOVE and exact replay succeed once.',N'{"phase":"offline","raw_harness_result":"Pass","source_sha":"29efd6a7051c4da6f3afba9e26e273a6fe26843d","receipt_file":"Pasted text(20261129-171353).txt","detail":"Alho bon-instance-indef; verified remove ACTIVE v1 to REMOVED v2."}',N'Alho bon-instance-indef; verified remove ACTIVE v1 to REMOVED v2.'),
(N'08',N'Pass',N'Exact action/clock replay, stale/duplicate/conflicting/forged inputs rejected; hidden status suppressed; tied exchange commits before status and terminal accounting.',N'{"phase":"offline","raw_harness_result":"Pass","source_sha":"29efd6a7051c4da6f3afba9e26e273a6fe26843d","receipt_file":"Pasted text(20261129-171353).txt","detail":"Tied HTTP batch seq33 then transitions34/35 then terminal accounting36; 10+590; no premature condition."}',N'Tied HTTP batch seq33 then transitions34/35 then terminal accounting36; 10+590; no premature condition.');
BEGIN TRY
 BEGIN TRANSACTION;
 IF DB_NAME()<>N'DnD_Test' THROW 57071,'Wrong database.',1;
 IF (SELECT COUNT(*) FROM Test.UATTestCase WHERE ScenarioCode=@S AND TestRevision=1 AND LinkedStoryRef=@Story AND TestCaseCode IN(SELECT @Story+N'-UAT-'+Suffix FROM @T UNION ALL SELECT @Story+N'-UAT-09'))<>9 THROW 57072,'Nine seeded story definitions required.',1;
 IF EXISTS(SELECT 1 FROM @T t JOIN Test.UATTestExecution e WITH(UPDLOCK,HOLDLOCK) ON e.ScenarioCode=@S AND e.TestCaseCode=@Story+N'-UAT-'+t.Suffix AND e.RunGroupCode=@Run WHERE e.TestRevision<>1 OR ISNULL(e.SourceSha,'')<>@SHA OR e.ResultStatus<>t.Result OR ISNULL(e.ObservedText,N'')<>t.Observed OR ISNULL(e.EvidenceJson,N'')<>t.Evidence OR e.ExecutionMode<>N'SYNTHETIC') THROW 57073,'Conflicting receipt; preserve evidence.',1;
 INSERT Test.UATTestExecution(ScenarioCode,TestCaseCode,TestRevision,RunGroupCode,TestedBy,EnvironmentName,SourceSha,ExecutionMode,ResultStatus,ObservedText,EvidenceRef,EvidenceJson,Notes)
 SELECT @S,@Story+N'-UAT-'+Suffix,1,@Run,N'BON',N'PEQUOD owner-operated independent offline verification',@SHA,N'SYNTHETIC',Result,Observed,N'https://github.com/glade90/aidm/blob/127db4b743b14c6b153cdd194f9bb68925ce7e69/Database/migrations/uat_three_table/bon_des_006_5_uat.py',Evidence,Notes+N' Owner BON_RECEIPT exact clean candidate. ExecutedUtc is registration time.'
 FROM @T t WHERE NOT EXISTS(SELECT 1 FROM Test.UATTestExecution e WITH(UPDLOCK,HOLDLOCK) WHERE e.ScenarioCode=@S AND e.TestCaseCode=@Story+N'-UAT-'+t.Suffix AND e.RunGroupCode=@Run);
 COMMIT TRANSACTION;
END TRY
BEGIN CATCH
 IF @@TRANCOUNT>0 ROLLBACK TRANSACTION;
 THROW;
END CATCH;
SELECT c.TestCaseCode,e.ExecutionId,COALESCE(e.ResultStatus,N'NotRun') LatestResult,e.SourceSha FROM Test.UATTestCase c OUTER APPLY(SELECT TOP(1) ExecutionId,ResultStatus,SourceSha FROM Test.UATTestExecution e WHERE e.ScenarioCode=c.ScenarioCode AND e.TestCaseCode=c.TestCaseCode AND e.TestRevision=c.TestRevision ORDER BY e.ExecutionId DESC)e WHERE c.ScenarioCode=@S AND c.TestRevision=1 ORDER BY c.SequenceNo;
GO
