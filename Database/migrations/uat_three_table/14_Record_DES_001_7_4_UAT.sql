/* BON 29 Nov 2026 — observed live model UAT, adjudicated. Append only.
   Raw harness 1 Pass, 7 Fail; BON adjudication 1 Pass, 5 Fail, 2 Blocked (fixture identity).
   No source DB changes, no approval, no bat/monster case changes. */
USE [DnD_Test];
GO
SET NOCOUNT ON;
SET XACT_ABORT ON;
DECLARE @S nvarchar(128)=N'STORY:AIDM-DES-001.7.4', @Story nvarchar(80)=N'AIDM-DES-001.7.4';
DECLARE @SHA char(40)='0ff6018a9334824b04b24b37e3a0222652e73942';
DECLARE @Run nvarchar(120)=N'DES-001.7.4-20261129-BON-PEQUOD-LIVE-01';
DECLARE @T TABLE(Suffix nvarchar(2) PRIMARY KEY,Result nvarchar(20),Observed nvarchar(max),Evidence nvarchar(max));
INSERT @T VALUES
(N'01',N'Fail',N'Correct -1 hit interpretation, but ACTION proposal included nonempty effect_id and fact_keys event_kind/actor_id/round_index absent from facts. Parser rejected Invalid modifier lifecycle; leader/chief subchecks not reached.',N'{"raw_harness_result":"Fail","provider_model":"gpt-4.1-mini-2025-04-14","provider_status":"completed","provider_response_ids":["resp_0fa76e1fd5a35d11016b0c40c0e85c87d290e0f12fa3e4ec42"]}'),
(N'02',N'Blocked',N'BON fixture supplied Goblin guidance while attacker identity/display remained Orc 1. Model declined Goblin-specific modifier; fixed hit10 and damage1 committed. Invalid test setup; not attributable to COSTA. Correct roster identity before retest.',N'{"raw_harness_result":"Fail","provider_model":"gpt-4.1-mini-2025-04-14","provider_status":"completed","provider_response_ids":["resp_0a5b483e6dd0fdd0016b0c40c4314087d29b19fefbe8e03964"]}'),
(N'03',N'Fail',N'Actual attacks reduced leader HP8 to4 to0. Verified DEAD event interpreted correctly in prose as ML8 to6, but structured MORALE_SCORE amount -2, COMBAT scope and unsupplied fact keys rejected. Normal check not reached.',N'{"raw_harness_result":"Fail","provider_model":"gpt-4.1-mini-2025-04-14","provider_status":"completed","provider_response_ids":["resp_0380cf22ec9c274c016b0c40c5f8fc87d2849a52552042e2bf","resp_03462f3a21c1e4d3016b0c40c73bf087d2876b49d65eb6e0ee","resp_06fedd5e8c51847a016b0c40c80d0087d2b931bf408766dbf1"]}'),
(N'04',N'Fail',N'Model acknowledged silver standard +1 hit but returned NO_MODIFIER incorrectly treating baseline +3 STR hit/damage as covering special effect. Actual modified hit14 rather than15; damage5 correct. Separate source provenance needed.',N'{"raw_harness_result":"Fail","provider_model":"gpt-4.1-mini-2025-04-14","provider_status":"completed","provider_response_ids":["resp_0d4db0d19fc21ffd016b0c40c9762087d2bac0ba7ad6f26a25"]}'),
(N'05',N'Blocked',N'BON fixture supplied novel siltwing narrative while attacker remained Orc 1. Model explicitly declined applicability for Orc. Actual miss committed; ONCE lifetime not tested. Correct roster identity and first-hit state before retest.',N'{"raw_harness_result":"Fail","provider_model":"gpt-4.1-mini-2025-04-14","provider_status":"completed","provider_response_ids":["resp_04dd87cccf688a49016b0c40ca8b3c87d2be3d82c2ad22e216"]}'),
(N'06',N'Fail',N'Model selected correct +2 damage ROUND but included expires_round=1 (only UNTIL_ROUND permits expiry) and unsupplied fact key round_index. Invalid lifecycle; other duration subchecks not reached.',N'{"raw_harness_result":"Fail","provider_model":"gpt-4.1-mini-2025-04-14","provider_status":"completed","provider_response_ids":["resp_01a47bb089048a93016b0c40cd6a2c87d2ac392aa7ecc41ad4"]}'),
(N'07',N'Pass',N'Live model explicitly returned NEEDS_RULING for unknown seal status; forged typed source rejected; no attack dice/HP consumed. Harness assertions passed.',N'{"raw_harness_result":"Pass","provider_model":"gpt-4.1-mini-2025-04-14","provider_status":"completed","provider_response_ids":["resp_013df58496516cfb016b0c40d0b72087d29308fbc9ddf5017f"]}'),
(N'08',N'Fail',N'Actual Meta player action produced correct +1 banner hit proposal but ACTION had nonempty effect_id and unsupplied scene_narrative fact key. Session returned NEEDS_RULING; downstream monster turns and baseline regression not reached in this case.',N'{"raw_harness_result":"Fail","provider_model":"gpt-4.1-mini-2025-04-14","provider_status":"completed","provider_response_ids":["resp_0d9538426b200658016b0c40d2eecc87d284f4911a8bf12163"]}');
BEGIN TRY
 BEGIN TRANSACTION;
 IF DB_NAME()<>N'DnD_Test' THROW 56991,'Wrong database.',1;
 IF (SELECT COUNT(*) FROM Test.UATTestCase WHERE ScenarioCode=@S AND TestRevision=1 AND LinkedStoryRef=@Story AND TestCaseCode IN(SELECT @Story+N'-UAT-'+Suffix FROM @T))<>8 THROW 56992,'Eight seeded story definitions required.',1;
 IF EXISTS(SELECT 1 FROM @T t JOIN Test.UATTestExecution e WITH(UPDLOCK,HOLDLOCK) ON e.ScenarioCode=@S AND e.TestCaseCode=@Story+N'-UAT-'+t.Suffix AND e.RunGroupCode=@Run WHERE e.TestRevision<>1 OR ISNULL(e.SourceSha,'')<>@SHA OR e.ResultStatus<>t.Result OR ISNULL(e.ObservedText,N'')<>t.Observed OR ISNULL(e.EvidenceJson,N'')<>t.Evidence OR e.ExecutionMode<>N'LIVE') THROW 56993,'Conflicting receipt; preserve existing evidence.',1;
 INSERT Test.UATTestExecution(ScenarioCode,TestCaseCode,TestRevision,RunGroupCode,TestedBy,EnvironmentName,SourceSha,ExecutionMode,ResultStatus,ObservedText,EvidenceRef,EvidenceJson,Notes)
 SELECT @S,@Story+N'-UAT-'+Suffix,1,@Run,N'BON',N'PEQUOD owner-operated independent live Responses model harness',@SHA,N'LIVE',Result,Observed,N'https://github.com/glade90/aidm/blob/ecea471ffd4288182e024e5011a12ac520931bd8/Database/migrations/uat_three_table/bon_des_001_7_4_uat.py',Evidence,N'Owner supplied complete terminal BON_RECEIPT exact clean SHA. Ten completed Responses API requests, mocked encounter, real fixed dice. Raw status in EvidenceJson; U02/U05 blocked on BON fixture identity. No direct live catalogue query. ExecutedUtc is registration time.'
 FROM @T t WHERE NOT EXISTS(SELECT 1 FROM Test.UATTestExecution e WITH(UPDLOCK,HOLDLOCK) WHERE e.ScenarioCode=@S AND e.TestCaseCode=@Story+N'-UAT-'+t.Suffix AND e.RunGroupCode=@Run);
 COMMIT TRANSACTION;
END TRY
BEGIN CATCH
 IF @@TRANCOUNT>0 ROLLBACK TRANSACTION;
 THROW;
END CATCH;
SELECT c.TestCaseCode,e.ExecutionId,e.ResultStatus,e.SourceSha FROM Test.UATTestCase c OUTER APPLY(SELECT TOP(1) ExecutionId,ResultStatus,SourceSha FROM Test.UATTestExecution e WHERE e.ScenarioCode=c.ScenarioCode AND e.TestCaseCode=c.TestCaseCode AND e.TestRevision=c.TestRevision ORDER BY e.ExecutionId DESC)e WHERE c.ScenarioCode=@S AND c.TestRevision=1 ORDER BY c.SequenceNo;
GO
