/*
FILE MANIFEST
File: MonsterHitRoll_Mentzer_Basic_v1_0_0.sql
Target: PEQUOD default SQL Server instance / DnD / Rules
Source: Mentzer Basic Dungeon Masters Rulebook, first printing May 1983,
        p49 (inside back cover), MONSTERS' HIT CHART; BON verified 29 Nov 2026.
        Historical source approval does not authorize activation in a new database.
Purpose: Store 14 printed bands x 16 descending AC values, not engine changes.
Version: 1.0.0 / RecordDate 2026-11-29.
Safety: source-checked inactive reference seed; no automatic runtime approval.
        Transactional, repeatable, no deletes or updates; conflicting rows abort.
*/
USE [DnD];
GO
SET XACT_ABORT ON;
SET QUOTED_IDENTIFIER ON;
IF SCHEMA_ID(N'Rules') IS NULL
    THROW 57830, 'Missing Rules schema; run Rules.sql first.', 1;

BEGIN TRY
    BEGIN TRAN;
    IF OBJECT_ID(N'Rules.MonsterHitRoll', N'U') IS NULL
    BEGIN
        CREATE TABLE [Rules].[MonsterHitRoll] (
            [RecordDate] date NOT NULL,
            [RulesetCode] nvarchar(80) NOT NULL,
            [HitDiceBand] tinyint NOT NULL,
            [HitDiceBandLabel] nvarchar(30) NOT NULL,
            [DefenderAC] smallint NOT NULL,
            [RequiredRoll] tinyint NOT NULL,
            [Active] bit NOT NULL,
            [SourceStatus] nvarchar(30) NOT NULL,
            [SourceReference] nvarchar(300) NOT NULL,
            CONSTRAINT [PK_MonsterHitRoll] PRIMARY KEY
                ([RecordDate], [RulesetCode], [HitDiceBand], [DefenderAC]),
            CONSTRAINT [CK_MonsterHitRoll_Band] CHECK ([HitDiceBand] BETWEEN 1 AND 14),
            CONSTRAINT [CK_MonsterHitRoll_AC] CHECK ([DefenderAC] BETWEEN -6 AND 9),
            CONSTRAINT [CK_MonsterHitRoll_Roll] CHECK ([RequiredRoll] BETWEEN 2 AND 20),
            CONSTRAINT [CK_MonsterHitRoll_Status] CHECK
                ([SourceStatus] IN (N'Draft', N'SourceChecked', N'Approved', N'Superseded')
                 AND ([Active] = 0 OR [SourceStatus] = N'Approved'))
        );
        CREATE UNIQUE INDEX [UX_MonsterHitRoll_OneActive]
            ON [Rules].[MonsterHitRoll] ([RulesetCode], [HitDiceBand], [DefenderAC])
            WHERE [Active] = 1;
    END;

    DECLARE @RecordDate date = '20261129';
    DECLARE @RulesetCode nvarchar(80) = N'MentzerBECMI';
    DECLARE @SourceReference nvarchar(300) =
        N'Mentzer Basic Dungeon Masters Rulebook, first printing May 1983, p49 (inside back cover), MONSTERS'' HIT CHART; BON source-verified 29 Nov 2026; owner approval.';
    DECLARE @Seed TABLE (
        [HitDiceBand] tinyint NOT NULL,
        [HitDiceBandLabel] nvarchar(30) NOT NULL,
        [DefenderAC] smallint NOT NULL,
        [RequiredRoll] tinyint NOT NULL,
        PRIMARY KEY ([HitDiceBand], [DefenderAC])
    );
    INSERT INTO @Seed ([HitDiceBand],[HitDiceBandLabel],[DefenderAC],[RequiredRoll])
    VALUES
    (1, N'up to 1', 9, 10),
    (1, N'up to 1', 8, 11),
    (1, N'up to 1', 7, 12),
    (1, N'up to 1', 6, 13),
    (1, N'up to 1', 5, 14),
    (1, N'up to 1', 4, 15),
    (1, N'up to 1', 3, 16),
    (1, N'up to 1', 2, 17),
    (1, N'up to 1', 1, 18),
    (1, N'up to 1', 0, 19),
    (1, N'up to 1', -1, 20),
    (1, N'up to 1', -2, 20),
    (1, N'up to 1', -3, 20),
    (1, N'up to 1', -4, 20),
    (1, N'up to 1', -5, 20),
    (1, N'up to 1', -6, 20),
    (2, N'1+ to 2', 9, 9),
    (2, N'1+ to 2', 8, 10),
    (2, N'1+ to 2', 7, 11),
    (2, N'1+ to 2', 6, 12),
    (2, N'1+ to 2', 5, 13),
    (2, N'1+ to 2', 4, 14),
    (2, N'1+ to 2', 3, 15),
    (2, N'1+ to 2', 2, 16),
    (2, N'1+ to 2', 1, 17),
    (2, N'1+ to 2', 0, 18),
    (2, N'1+ to 2', -1, 19),
    (2, N'1+ to 2', -2, 20),
    (2, N'1+ to 2', -3, 20),
    (2, N'1+ to 2', -4, 20),
    (2, N'1+ to 2', -5, 20),
    (2, N'1+ to 2', -6, 20),
    (3, N'2+ to 3', 9, 8),
    (3, N'2+ to 3', 8, 9),
    (3, N'2+ to 3', 7, 10),
    (3, N'2+ to 3', 6, 11),
    (3, N'2+ to 3', 5, 12),
    (3, N'2+ to 3', 4, 13),
    (3, N'2+ to 3', 3, 14),
    (3, N'2+ to 3', 2, 15),
    (3, N'2+ to 3', 1, 16),
    (3, N'2+ to 3', 0, 17),
    (3, N'2+ to 3', -1, 18),
    (3, N'2+ to 3', -2, 19),
    (3, N'2+ to 3', -3, 20),
    (3, N'2+ to 3', -4, 20),
    (3, N'2+ to 3', -5, 20),
    (3, N'2+ to 3', -6, 20),
    (4, N'3+ to 4', 9, 7),
    (4, N'3+ to 4', 8, 8),
    (4, N'3+ to 4', 7, 9),
    (4, N'3+ to 4', 6, 10),
    (4, N'3+ to 4', 5, 11),
    (4, N'3+ to 4', 4, 12),
    (4, N'3+ to 4', 3, 13),
    (4, N'3+ to 4', 2, 14),
    (4, N'3+ to 4', 1, 15),
    (4, N'3+ to 4', 0, 16),
    (4, N'3+ to 4', -1, 17),
    (4, N'3+ to 4', -2, 18),
    (4, N'3+ to 4', -3, 19),
    (4, N'3+ to 4', -4, 20),
    (4, N'3+ to 4', -5, 20),
    (4, N'3+ to 4', -6, 20),
    (5, N'4+ to 5', 9, 6),
    (5, N'4+ to 5', 8, 7),
    (5, N'4+ to 5', 7, 8),
    (5, N'4+ to 5', 6, 9),
    (5, N'4+ to 5', 5, 10),
    (5, N'4+ to 5', 4, 11),
    (5, N'4+ to 5', 3, 12),
    (5, N'4+ to 5', 2, 13),
    (5, N'4+ to 5', 1, 14),
    (5, N'4+ to 5', 0, 15),
    (5, N'4+ to 5', -1, 16),
    (5, N'4+ to 5', -2, 17),
    (5, N'4+ to 5', -3, 18),
    (5, N'4+ to 5', -4, 19),
    (5, N'4+ to 5', -5, 20),
    (5, N'4+ to 5', -6, 20),
    (6, N'5+ to 6', 9, 5),
    (6, N'5+ to 6', 8, 6),
    (6, N'5+ to 6', 7, 7),
    (6, N'5+ to 6', 6, 8),
    (6, N'5+ to 6', 5, 9),
    (6, N'5+ to 6', 4, 10),
    (6, N'5+ to 6', 3, 11),
    (6, N'5+ to 6', 2, 12),
    (6, N'5+ to 6', 1, 13),
    (6, N'5+ to 6', 0, 14),
    (6, N'5+ to 6', -1, 15),
    (6, N'5+ to 6', -2, 16),
    (6, N'5+ to 6', -3, 17),
    (6, N'5+ to 6', -4, 18),
    (6, N'5+ to 6', -5, 19),
    (6, N'5+ to 6', -6, 20),
    (7, N'6+ to 7', 9, 4),
    (7, N'6+ to 7', 8, 5),
    (7, N'6+ to 7', 7, 6),
    (7, N'6+ to 7', 6, 7),
    (7, N'6+ to 7', 5, 8),
    (7, N'6+ to 7', 4, 9),
    (7, N'6+ to 7', 3, 10),
    (7, N'6+ to 7', 2, 11),
    (7, N'6+ to 7', 1, 12),
    (7, N'6+ to 7', 0, 13),
    (7, N'6+ to 7', -1, 14),
    (7, N'6+ to 7', -2, 15),
    (7, N'6+ to 7', -3, 16),
    (7, N'6+ to 7', -4, 17),
    (7, N'6+ to 7', -5, 18),
    (7, N'6+ to 7', -6, 19),
    (8, N'7+ to 8', 9, 3),
    (8, N'7+ to 8', 8, 4),
    (8, N'7+ to 8', 7, 5),
    (8, N'7+ to 8', 6, 6),
    (8, N'7+ to 8', 5, 7),
    (8, N'7+ to 8', 4, 8),
    (8, N'7+ to 8', 3, 9),
    (8, N'7+ to 8', 2, 10),
    (8, N'7+ to 8', 1, 11),
    (8, N'7+ to 8', 0, 12),
    (8, N'7+ to 8', -1, 13),
    (8, N'7+ to 8', -2, 14),
    (8, N'7+ to 8', -3, 15),
    (8, N'7+ to 8', -4, 16),
    (8, N'7+ to 8', -5, 17),
    (8, N'7+ to 8', -6, 18),
    (9, N'8+ to 9', 9, 2),
    (9, N'8+ to 9', 8, 3),
    (9, N'8+ to 9', 7, 4),
    (9, N'8+ to 9', 6, 5),
    (9, N'8+ to 9', 5, 6),
    (9, N'8+ to 9', 4, 7),
    (9, N'8+ to 9', 3, 8),
    (9, N'8+ to 9', 2, 9),
    (9, N'8+ to 9', 1, 10),
    (9, N'8+ to 9', 0, 11),
    (9, N'8+ to 9', -1, 12),
    (9, N'8+ to 9', -2, 13),
    (9, N'8+ to 9', -3, 14),
    (9, N'8+ to 9', -4, 15),
    (9, N'8+ to 9', -5, 16),
    (9, N'8+ to 9', -6, 17),
    (10, N'9+ to 11', 9, 2),
    (10, N'9+ to 11', 8, 2),
    (10, N'9+ to 11', 7, 3),
    (10, N'9+ to 11', 6, 4),
    (10, N'9+ to 11', 5, 5),
    (10, N'9+ to 11', 4, 6),
    (10, N'9+ to 11', 3, 7),
    (10, N'9+ to 11', 2, 8),
    (10, N'9+ to 11', 1, 9),
    (10, N'9+ to 11', 0, 10),
    (10, N'9+ to 11', -1, 11),
    (10, N'9+ to 11', -2, 12),
    (10, N'9+ to 11', -3, 13),
    (10, N'9+ to 11', -4, 14),
    (10, N'9+ to 11', -5, 15),
    (10, N'9+ to 11', -6, 16),
    (11, N'11+ to 13', 9, 2),
    (11, N'11+ to 13', 8, 2),
    (11, N'11+ to 13', 7, 2),
    (11, N'11+ to 13', 6, 3),
    (11, N'11+ to 13', 5, 4),
    (11, N'11+ to 13', 4, 5),
    (11, N'11+ to 13', 3, 6),
    (11, N'11+ to 13', 2, 7),
    (11, N'11+ to 13', 1, 8),
    (11, N'11+ to 13', 0, 9),
    (11, N'11+ to 13', -1, 10),
    (11, N'11+ to 13', -2, 11),
    (11, N'11+ to 13', -3, 12),
    (11, N'11+ to 13', -4, 13),
    (11, N'11+ to 13', -5, 14),
    (11, N'11+ to 13', -6, 15),
    (12, N'13+ to 15', 9, 2),
    (12, N'13+ to 15', 8, 2),
    (12, N'13+ to 15', 7, 2),
    (12, N'13+ to 15', 6, 2),
    (12, N'13+ to 15', 5, 3),
    (12, N'13+ to 15', 4, 4),
    (12, N'13+ to 15', 3, 5),
    (12, N'13+ to 15', 2, 6),
    (12, N'13+ to 15', 1, 7),
    (12, N'13+ to 15', 0, 8),
    (12, N'13+ to 15', -1, 9),
    (12, N'13+ to 15', -2, 10),
    (12, N'13+ to 15', -3, 11),
    (12, N'13+ to 15', -4, 12),
    (12, N'13+ to 15', -5, 13),
    (12, N'13+ to 15', -6, 14),
    (13, N'15+ to 17', 9, 2),
    (13, N'15+ to 17', 8, 2),
    (13, N'15+ to 17', 7, 2),
    (13, N'15+ to 17', 6, 2),
    (13, N'15+ to 17', 5, 2),
    (13, N'15+ to 17', 4, 3),
    (13, N'15+ to 17', 3, 4),
    (13, N'15+ to 17', 2, 5),
    (13, N'15+ to 17', 1, 6),
    (13, N'15+ to 17', 0, 7),
    (13, N'15+ to 17', -1, 8),
    (13, N'15+ to 17', -2, 9),
    (13, N'15+ to 17', -3, 10),
    (13, N'15+ to 17', -4, 11),
    (13, N'15+ to 17', -5, 12),
    (13, N'15+ to 17', -6, 13),
    (14, N'17+ and up', 9, 2),
    (14, N'17+ and up', 8, 2),
    (14, N'17+ and up', 7, 2),
    (14, N'17+ and up', 6, 2),
    (14, N'17+ and up', 5, 2),
    (14, N'17+ and up', 4, 2),
    (14, N'17+ and up', 3, 3),
    (14, N'17+ and up', 2, 4),
    (14, N'17+ and up', 1, 5),
    (14, N'17+ and up', 0, 6),
    (14, N'17+ and up', -1, 7),
    (14, N'17+ and up', -2, 8),
    (14, N'17+ and up', -3, 9),
    (14, N'17+ and up', -4, 10),
    (14, N'17+ and up', -5, 11),
    (14, N'17+ and up', -6, 12);

    IF (SELECT COUNT(*) FROM @Seed) <> 224
        THROW 57831, 'Incomplete source chart.', 1;

    -- Lock the version before validation. A partial existing version must be
    -- reviewed, never silently repaired or extended after approval.
    DECLARE @ExistingCount int;
    SELECT @ExistingCount=COUNT(*) FROM [Rules].[MonsterHitRoll] WITH (UPDLOCK,HOLDLOCK)
    WHERE [RecordDate]=@RecordDate AND [RulesetCode]=@RulesetCode;
    IF @ExistingCount NOT IN (0,224)
        THROW 57834, 'Existing chart version is incomplete; manual review required.', 1;

    -- Exact values, labels and reconciled provenance must match. Never
    -- overwrite a chart or change approval flags.
    IF EXISTS (
        SELECT 1 FROM [Rules].[MonsterHitRoll] t
        LEFT JOIN @Seed s ON s.[HitDiceBand]=t.[HitDiceBand]
                          AND s.[DefenderAC]=t.[DefenderAC]
        WHERE t.[RulesetCode]=@RulesetCode AND t.[RecordDate]=@RecordDate
          AND (s.[HitDiceBand] IS NULL
               OR t.[HitDiceBandLabel]<>s.[HitDiceBandLabel]
               OR t.[RequiredRoll]<>s.[RequiredRoll]
               OR t.[SourceReference]<>@SourceReference)
    )
        THROW 57832, 'Existing chart version conflicts; manual review required.', 1;

    IF @ExistingCount = 224 AND NOT (
        (SELECT COUNT(*) FROM [Rules].[MonsterHitRoll]
         WHERE [RecordDate]=@RecordDate AND [RulesetCode]=@RulesetCode
           AND [Active]=0 AND [SourceStatus]=N'SourceChecked')=224
        OR (SELECT COUNT(*) FROM [Rules].[MonsterHitRoll]
         WHERE [RecordDate]=@RecordDate AND [RulesetCode]=@RulesetCode
           AND [Active]=1 AND [SourceStatus]=N'Approved')=224)
        THROW 57835, 'Unexpected mixed or superseded chart status; manual review required.', 1;

    IF @ExistingCount = 0
    INSERT INTO [Rules].[MonsterHitRoll]
        ([RecordDate],[RulesetCode],[HitDiceBand],[HitDiceBandLabel],
         [DefenderAC],[RequiredRoll],[Active],[SourceStatus],[SourceReference])
    SELECT @RecordDate,@RulesetCode,s.[HitDiceBand],s.[HitDiceBandLabel],
           s.[DefenderAC],s.[RequiredRoll],0,N'SourceChecked',@SourceReference
    FROM @Seed s
    WHERE NOT EXISTS (
        SELECT 1 FROM [Rules].[MonsterHitRoll] t WITH (UPDLOCK,HOLDLOCK)
        WHERE t.[RecordDate]=@RecordDate AND t.[RulesetCode]=@RulesetCode
          AND t.[HitDiceBand]=s.[HitDiceBand] AND t.[DefenderAC]=s.[DefenderAC]
    );
    IF (SELECT COUNT(*) FROM [Rules].[MonsterHitRoll]
        WHERE [RecordDate]=@RecordDate AND [RulesetCode]=@RulesetCode) <> 224
        THROW 57833, 'Stored source chart has unexpected row count.', 1;
    COMMIT TRAN;

    SELECT [RulesetCode],[RecordDate],COUNT(*) AS [ChartRows],
           COUNT(DISTINCT [HitDiceBand]) AS [Bands],
           COUNT(DISTINCT [DefenderAC]) AS [ArmorClasses],
           SUM(CONVERT(int,[Active])) AS [ActiveRows]
    FROM [Rules].[MonsterHitRoll]
    WHERE [RecordDate]=@RecordDate AND [RulesetCode]=@RulesetCode
    GROUP BY [RulesetCode],[RecordDate];

    SELECT [HitDiceBandLabel],[DefenderAC],[RequiredRoll]
    FROM [Rules].[MonsterHitRoll]
    WHERE [RecordDate]=@RecordDate AND [RulesetCode]=@RulesetCode
      AND [HitDiceBand] IN (1,2) AND [DefenderAC]=4
    ORDER BY [HitDiceBand];
END TRY
BEGIN CATCH
    IF XACT_STATE()<>0 ROLLBACK TRAN;
    THROW;
END CATCH;
GO
