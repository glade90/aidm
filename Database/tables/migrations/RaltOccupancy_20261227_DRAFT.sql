/* AIDM-DES-001.3.2 - PROPOSAL ONLY. NOT APPROVED, NOT APPLIED, NOT YET EXECUTED ON ANY SERVER.

   Adds one new characters.CharacterAppearance version for Ralt (adventure B1) that carries his approved occupied
   dimensions, exactly as MovementOccupancy_Profile_20261213_v1_0_0.sql did for Alho, Evro and Sho-Rembo.
   No column, constraint, rule or other character is changed. The 2026-10-18 version is kept, inactive.

   THE OWNER MUST SUPPLY THE FOUR VALUES BELOW. Ralt's appearance record says "exact height not established", so no
   value is proposed here. For reference, the values already approved on 13 Dec 2026 are, in feet (D1, D2, height):
   Alho 5, 5, 5.5; Evro 5, 5, 6.5; Sho-Rembo 5, 5, 3.

   How to run, after approval and with a verified fresh backup, on an isolated restore first:
     1. Fill in the four values. With @Apply = 0 the script does everything, shows the result and rolls back.
     2. Set @Apply = 1 to keep it. Running it again changes nothing.
     3. Put 2026-12-27 in the private review: movement_review_ralt.actors.ralt.appearance_record_date.
*/
SET NOCOUNT ON; SET XACT_ABORT ON;
DECLARE @D1 decimal(9,2) = NULL,          -- occupied width in feet
        @D2 decimal(9,2) = NULL,          -- occupied depth in feet, not more than @D1
        @Z  decimal(9,2) = NULL,          -- height in feet
        @Approval nvarchar(600) = NULL,   -- the owner's approval, e.g. who approved it, when and where
        @Apply bit = 0;
DECLARE @New date = '20261227', @Old date = '20261018';

IF @D1 IS NULL OR @D2 IS NULL OR @Z IS NULL OR LEN(LTRIM(RTRIM(ISNULL(@Approval, N'')))) = 0
    THROW 58100, 'Owner-approved dimensions and approval reference are required. Nothing was changed.', 1;
IF @D2 <= 0 OR @D1 < @D2 OR @Z <= 0
    THROW 58101, 'Invalid dimensions. Nothing was changed.', 1;
IF COL_LENGTH(N'characters.CharacterAppearance', N'OccupancyApprovalReference') IS NULL
    THROW 58102, 'The occupancy columns are missing. Apply MovementOccupancy_Profile_20261213 first.', 1;

BEGIN TRY
    BEGIN TRAN;
    IF NOT EXISTS (SELECT 1 FROM characters.Character WITH (UPDLOCK, HOLDLOCK)
                   WHERE CharacterName = N'Ralt' AND Active = 1 AND InitialClass = N'Magic-User' AND Race = N'Human')
        THROW 58103, 'Active Ralt identity is missing or different.', 1;

    IF EXISTS (SELECT 1 FROM characters.CharacterAppearance WITH (UPDLOCK, HOLDLOCK)
               WHERE CharacterName = N'Ralt' AND Adventure = N'B1' AND RecordDate = @New)
    BEGIN
        IF NOT EXISTS (SELECT 1 FROM characters.CharacterAppearance
                       WHERE CharacterName = N'Ralt' AND Adventure = N'B1' AND RecordDate = @New AND Active = 1
                         AND OccupiedD1Feet = @D1 AND OccupiedD2Feet = @D2 AND OccupiedZFeet = @Z
                         AND OccupancyApprovalReference = @Approval)
            THROW 58104, 'A different Ralt version already exists for this date. Review it; nothing was changed.', 1;
        PRINT N'Already applied; nothing to do.';
    END
    ELSE
    BEGIN
        IF (SELECT COUNT(*) FROM characters.CharacterAppearance
            WHERE CharacterName = N'Ralt' AND Adventure = N'B1' AND Active = 1) <> 1
           OR NOT EXISTS (SELECT 1 FROM characters.CharacterAppearance
                          WHERE CharacterName = N'Ralt' AND Adventure = N'B1' AND RecordDate = @Old AND Active = 1
                            AND OccupiedZFeet IS NULL)
            THROW 58105, 'The active Ralt appearance is not the expected 2026-10-18 version.', 1;

        UPDATE characters.CharacterAppearance SET Active = 0
        WHERE CharacterName = N'Ralt' AND Adventure = N'B1' AND RecordDate = @Old;

        INSERT characters.CharacterAppearance
            (RecordDate, CharacterName, Adventure, Active, HeightDescription, BuildDescription, HairColor, HairDescription,
             FacialHair, EyeColor, FaceDescription, Scars, OverallImpression, AppearanceNotes,
             OccupiedD1Feet, OccupiedD2Feet, OccupiedZFeet, OccupancyApprovalReference)
        SELECT @New, CharacterName, Adventure, 1, HeightDescription, BuildDescription, HairColor, HairDescription,
             FacialHair, EyeColor, FaceDescription, Scars, OverallImpression, AppearanceNotes, @D1, @D2, @Z, @Approval
        FROM characters.CharacterAppearance
        WHERE CharacterName = N'Ralt' AND Adventure = N'B1' AND RecordDate = @Old;
        IF @@ROWCOUNT <> 1 THROW 58106, 'Expected exactly one new Ralt version.', 1;
    END;

    SELECT RecordDate, CharacterName, Adventure, Active, OccupiedD1Feet, OccupiedD2Feet, OccupiedZFeet, OccupancyApprovalReference
    FROM characters.CharacterAppearance WHERE CharacterName = N'Ralt' AND Adventure = N'B1' ORDER BY RecordDate;

    IF @Apply = 1 BEGIN COMMIT; PRINT N'COMMITTED.'; END
    ELSE BEGIN ROLLBACK; PRINT N'PREVIEW ONLY: rolled back.'; END;
END TRY
BEGIN CATCH
    IF XACT_STATE() <> 0 ROLLBACK;
    THROW;
END CATCH;
