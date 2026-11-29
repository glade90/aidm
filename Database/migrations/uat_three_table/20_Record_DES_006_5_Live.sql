/* BON DES-006.5 genuine model U09 receipt. Append only. MIXED = live provider with owner-approved synthetic verified rules and fixed dice. */
USE [DnD_Test];
GO
SET NOCOUNT ON;
SET XACT_ABORT ON;
DECLARE @S nvarchar(128)=N'STORY:AIDM-DES-006.5',@Story nvarchar(80)=N'AIDM-DES-006.5';
DECLARE @SHA char(40)='29efd6a7051c4da6f3afba9e26e273a6fe26843d';
DECLARE @Run nvarchar(120)=N'DES-006.5-20261129-BON-PEQUOD-LIVE-01';
DECLARE @T TABLE(Suffix nvarchar(2) PRIMARY KEY,Result nvarchar(20),Observed nvarchar(max),Evidence nvarchar(max),Notes nvarchar(max));
INSERT @T VALUES
(N'09',N'Pass',N'Actual HTTP combat with genuine OpenAI Responses model: 5 completed calls, including 2 condition proposals matching independently verified candidates. Alho hits Orc1 HP6->5, ASLEEP applied seq11 and expires seq29 at 10s; Orc2 hits Evro HP8->7, POISONED applied seq24 and expires seq57 at 20s. Two clock receipts, no extra damage/time, player-safe narration and status, exactly-once transitions/expiry.',N'{"phase":"live","raw_harness_result":"Pass","receipt_file":"Pasted text(20261129-172134).txt","source_sha":"29efd6a7051c4da6f3afba9e26e273a6fe26843d","configured_model":"gpt-4.1-mini","resolved_model":"gpt-4.1-mini-2025-04-14","provider_requests":5,"completed":5,"total_tokens":2394,"provider_receipts":[{"task":"INTENT","id":"resp_0693f194952135ec016b0c5ef13d2087d2b117afe9780392f2"},{"task":"CONDITION_PROPOSAL","id":"resp_017601ad1942dbed016b0c5ef2908887d2b2f9f06c30d82d3b","returned":{"actor_id":"orc-01","condition_code":"ASLEEP","operation":"APPLY","source_rule_ref":"BON.synthetic.verified-rule"}},{"task":"CONDITION_PROPOSAL","id":"resp_0d0d1c1d2b1f4091016b0c5ef4d97887d28917f6c289a87c0b","returned":{"actor_id":"evro","condition_code":"POISONED","operation":"APPLY","source_rule_ref":"BON.synthetic.verified-rule"}},{"task":"NARRATE","id":"resp_01ebc4ee8e946932016b0c5ef66fa487d2bb2d2cc202566d0b"},{"task":"NARRATE","id":"resp_05c0785341450209016b0c5ef7b24887d2972df76eeea54a2c"}],"encounter_id":"enc-3a2a53fc98a1486fb7d546e3defcb8d1","clock_id":"clock-4d17683de7d44ea991196940b3e55990","clock_deltas":[10,10],"clock_source_events":[27,55],"conditions":[{"source_actor":"alho","actor":"orc-01","code":"ASLEEP","verified_rule_event":10,"transition":11,"expiry":29,"deadline":10},{"source_actor":"orc-02","actor":"evro","code":"POISONED","verified_rule_event":23,"transition":24,"expiry":57,"deadline":20}],"rule_source":"BON.synthetic.verified-rule","duration_authority":"independent Python rules fixture; model has no duration field"}',N'Genuine provider plus controlled synthetic independent rules, per approved scope; no actual poison or Sleep mechanics claimed.');
BEGIN TRY
 BEGIN TRANSACTION;
 IF DB_NAME()<>N'DnD_Test' THROW 57071,'Wrong database.',1;
 IF (SELECT COUNT(*) FROM Test.UATTestCase WHERE ScenarioCode=@S AND TestRevision=1 AND LinkedStoryRef=@Story AND TestCaseCode IN(@Story+N'-UAT-01',@Story+N'-UAT-02',@Story+N'-UAT-03',@Story+N'-UAT-04',@Story+N'-UAT-05',@Story+N'-UAT-06',@Story+N'-UAT-07',@Story+N'-UAT-08',@Story+N'-UAT-09'))<>9 THROW 57072,'Nine seeded story definitions required.',1;
 IF EXISTS(SELECT 1 FROM @T t JOIN Test.UATTestExecution e WITH(UPDLOCK,HOLDLOCK) ON e.ScenarioCode=@S AND e.TestCaseCode=@Story+N'-UAT-'+t.Suffix AND e.RunGroupCode=@Run WHERE e.TestRevision<>1 OR ISNULL(e.SourceSha,'')<>@SHA OR e.ResultStatus<>t.Result OR ISNULL(e.ObservedText,N'')<>t.Observed OR ISNULL(e.EvidenceJson,N'')<>t.Evidence OR e.ExecutionMode<>N'MIXED') THROW 57073,'Conflicting receipt; preserve evidence.',1;
 INSERT Test.UATTestExecution(ScenarioCode,TestCaseCode,TestRevision,RunGroupCode,TestedBy,EnvironmentName,SourceSha,ExecutionMode,ResultStatus,ObservedText,EvidenceRef,EvidenceJson,Notes)
 SELECT @S,@Story+N'-UAT-'+Suffix,1,@Run,N'BON',N'PEQUOD owner-operated independent live provider verification',@SHA,N'MIXED',Result,Observed,N'https://github.com/glade90/aidm/blob/4a60c6969988c49c9e011e78eb2a37218de94323/Database/migrations/uat_three_table/bon_des_006_5_uat.py',Evidence,Notes+N' Owner BON_RECEIPT exact clean candidate. ExecutedUtc is registration time.'
 FROM @T t WHERE NOT EXISTS(SELECT 1 FROM Test.UATTestExecution e WITH(UPDLOCK,HOLDLOCK) WHERE e.ScenarioCode=@S AND e.TestCaseCode=@Story+N'-UAT-'+t.Suffix AND e.RunGroupCode=@Run);
 COMMIT TRANSACTION;
END TRY
BEGIN CATCH
 IF @@TRANCOUNT>0 ROLLBACK TRANSACTION;
 THROW;
END CATCH;
SELECT c.TestCaseCode,e.ExecutionId,COALESCE(e.ResultStatus,N'NotRun') LatestResult,e.SourceSha FROM Test.UATTestCase c OUTER APPLY(SELECT TOP(1) ExecutionId,ResultStatus,SourceSha FROM Test.UATTestExecution e WHERE e.ScenarioCode=c.ScenarioCode AND e.TestCaseCode=c.TestCaseCode AND e.TestRevision=c.TestRevision ORDER BY e.ExecutionId DESC)e WHERE c.ScenarioCode=@S AND c.TestRevision=1 ORDER BY c.SequenceNo;
GO
