/* DAVOS all-five read-only inventory, extended from BON inspection: no approvals, mutations, or credentials.
   Execute with owner integrated auth for inspection only.
   Dedicated reader proof belongs to DES-001.7.14 / DES-037.1. */
SET NOCOUNT ON;
USE [DnD];
SELECT RecordDate, RulesetCode, MonsterCode, Active, SourceStatus, SourceReference,
       MonsterName, ArmorClass, HitDiceText, AttackPattern, DamagePattern, SaveAs, Morale,
       MovementTurnFeet, MovementRoundFeet, HouseRuleOverlayRefs,
       SpecialAttacksFeatures, SpecialEncounterFeatures
FROM Rules.Monster
WHERE RulesetCode=N'MentzerBECMI' AND MonsterCode IN(N'GNOLL',N'HOBGOBLIN',N'GOBLIN',N'BANDIT')
ORDER BY MonsterCode, RecordDate;
SELECT RecordDate,RulesetCode,SourceStatus,Active,COUNT(*) AS Cells
FROM Rules.MonsterHitRoll WHERE RulesetCode=N'MentzerBECMI'
GROUP BY RecordDate,RulesetCode,SourceStatus,Active;
SELECT DB_NAME() AS DatabaseName, OBJECT_ID(N'Test.MonsterTestScenario',N'U') AS ScenarioTable,
       OBJECT_ID(N'Test.MonsterTestCase',N'U') AS CaseTable;
IF OBJECT_ID(N'Test.MonsterTestScenario',N'U') IS NOT NULL
 EXEC sys.sp_executesql N'SELECT ScenarioCode,FixtureRevision,ScenarioStatus,ReadyForExecution,OriginReference,MonsterCount,PartyRosterJson,MonsterRosterJson,CountRollJson,SurpriseJson,SceneFactsJson,ExpectedHandoffJson FROM Test.MonsterTestScenario WHERE ScenarioCode IN (N''B1-S12'',N''B1-S15'',N''B1-S16'',N''B1-S20'',N''B1-S25'') ORDER BY ScenarioCode';
IF OBJECT_ID(N'Test.MonsterTestCase',N'U') IS NOT NULL
 EXEC sys.sp_executesql N'SELECT ScenarioCode,TestCaseCode,SequenceNo,TestRevision,TestPhase,TestStatus FROM Test.MonsterTestCase WHERE ScenarioCode IN (N''B1-S12'',N''B1-S15'',N''B1-S16'',N''B1-S20'',N''B1-S25'') ORDER BY ScenarioCode,SequenceNo';
USE [DnD_Test];
SELECT DB_NAME() AS DatabaseName, OBJECT_ID(N'Test.UATTestScenario',N'U') AS ScenarioTable,
       OBJECT_ID(N'Test.UATTestCase',N'U') AS CaseTable;
IF OBJECT_ID(N'Test.UATTestScenario',N'U') IS NOT NULL
 EXEC sys.sp_executesql N'SELECT ScenarioCode,FixtureRevision,SpecificationStatus,ReadyForExecution,OriginReference,MonsterCount FROM Test.UATTestScenario WHERE ScenarioCode IN (N''B1-S12'',N''B1-S15'',N''B1-S16'',N''B1-S20'',N''B1-S25'') ORDER BY ScenarioCode';
IF OBJECT_ID(N'Test.UATTestCase',N'U') IS NOT NULL
 EXEC sys.sp_executesql N'SELECT ScenarioCode,TestCaseCode,SequenceNo,TestRevision,TestPhase,SpecificationStatus,ReadyForExecution FROM Test.UATTestCase WHERE ScenarioCode IN (N''B1-S12'',N''B1-S15'',N''B1-S16'',N''B1-S20'',N''B1-S25'',N''STORY:AIDM-DES-001.7.1'',N''STORY:AIDM-DES-001.7.12.1'') ORDER BY ScenarioCode,SequenceNo,TestRevision';
