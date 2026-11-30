/* BON targeted integration delta for PR39, exact candidate 8a3381ea.
   Run from that checkout with SQLCMD -b -I. Outer transaction prevents
   accidental persistence if a seed rerun changes existing approved rows. */
:ON ERROR EXIT
USE [DnD];
GO
SET NOCOUNT ON;
SET XACT_ABORT ON;
SET QUOTED_IDENTIFIER ON;
BEGIN TRANSACTION;
SELECT RecordDate,RulesetCode,HitDiceBand,HitDiceBandLabel,DefenderAC,RequiredRoll,Active,SourceStatus,SourceReference
INTO #BON_Before0714 FROM Rules.MonsterHitRoll WITH (UPDLOCK,HOLDLOCK);
IF (SELECT COUNT(*) FROM #BON_Before0714 WHERE RecordDate='20261129' AND RulesetCode=N'MentzerBECMI' AND Active=1 AND SourceStatus=N'Approved')<>224
 THROW 57190,'Expected approved active 224-cell chart before rerun.',1;
GO
:r Database\tables\migrations\MonsterHitRoll_Mentzer_Basic_v1_0_0.sql
IF @@TRANCOUNT<>1 THROW 57191,'Unexpected seed transaction state.',1;
IF EXISTS(SELECT * FROM #BON_Before0714 EXCEPT SELECT RecordDate,RulesetCode,HitDiceBand,HitDiceBandLabel,DefenderAC,RequiredRoll,Active,SourceStatus,SourceReference FROM Rules.MonsterHitRoll)
 OR EXISTS(SELECT RecordDate,RulesetCode,HitDiceBand,HitDiceBandLabel,DefenderAC,RequiredRoll,Active,SourceStatus,SourceReference FROM Rules.MonsterHitRoll EXCEPT SELECT * FROM #BON_Before0714)
 THROW 57192,'Seed changed stored chart rows or metadata.',1;
IF (SELECT COUNT(*) FROM #BON_Before0714)<>(SELECT COUNT(*) FROM Rules.MonsterHitRoll) THROW 57193,'Row count changed.',1;
ROLLBACK TRANSACTION;
PRINT N'BON PR39 delta PASS: exact before/after chart row equality, approved status retained; outer transaction rolled back.';
GO
