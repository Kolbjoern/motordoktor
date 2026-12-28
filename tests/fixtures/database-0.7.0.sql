BEGIN TRANSACTION;
CREATE TABLE car (
            id TEXT PRIMARY KEY,
            created_utc TEXT NOT NULL,
            utc_offset INTEGER NOT NULL,
            name TEXT NOT NULL,
            vin TEXT UNIQUE,
            make TEXT NOT NULL,
            model TEXT NOT NULL,
            year INTEGER,
            engine TEXT NOT NULL,
            registration TEXT NOT NULL,
            notes TEXT NOT NULL,
            protocol TEXT NOT NULL
        );
INSERT INTO "car" VALUES('9a8d5153-5997-4a16-b316-0b93dd257e64','2027-01-04T17:30:00+00:00',60,'Test','JTMZZZ00' || 'X00000111','Toyota','RAV4',2014,'','','Made up','6');
CREATE TABLE code (
            session_id TEXT NOT NULL,
            kind TEXT NOT NULL,
            unit TEXT NOT NULL,
            position INTEGER NOT NULL,
            code TEXT NOT NULL,
            PRIMARY KEY (session_id, kind, unit, position),
            FOREIGN KEY (session_id, kind, unit) REFERENCES unit_reply (session_id, kind, unit)
        );
INSERT INTO "code" VALUES('3405245e-adab-43d7-9885-a32c14bc0bdd','stored','7E8',0,'P0401');
INSERT INTO "code" VALUES('3405245e-adab-43d7-9885-a32c14bc0bdd','stored','7E8',1,'P2463');
CREATE TABLE detail (
            session_id TEXT NOT NULL REFERENCES session (id),
            kind TEXT NOT NULL,
            outcome TEXT NOT NULL,
            PRIMARY KEY (session_id, kind)
        );
INSERT INTO "detail" VALUES('3405245e-adab-43d7-9885-a32c14bc0bdd','status','answered');
INSERT INTO "detail" VALUES('3405245e-adab-43d7-9885-a32c14bc0bdd','freeze_frame','can_error');
CREATE TABLE freeze_frame (
            id TEXT PRIMARY KEY,
            session_id TEXT NOT NULL REFERENCES session (id),
            unit TEXT NOT NULL,
            outcome TEXT NOT NULL,
            code TEXT NOT NULL,
            UNIQUE (session_id, unit)
        );
INSERT INTO "freeze_frame" VALUES('18f94504-c747-465e-8a69-bba3158bb4aa','3405245e-adab-43d7-9885-a32c14bc0bdd','7E8','answered','P0401');
INSERT INTO "freeze_frame" VALUES('ddf75735-39d0-4988-8829-404987314f9f','3405245e-adab-43d7-9885-a32c14bc0bdd','7E9','answered','');
CREATE TABLE freeze_value (
            frame_id TEXT NOT NULL REFERENCES freeze_frame (id),
            value INTEGER NOT NULL,
            outcome TEXT NOT NULL,
            data TEXT NOT NULL,
            PRIMARY KEY (frame_id, value)
        );
INSERT INTO "freeze_value" VALUES('18f94504-c747-465e-8a69-bba3158bb4aa',4,'answered','8C');
INSERT INTO "freeze_value" VALUES('18f94504-c747-465e-8a69-bba3158bb4aa',5,'not_answered','');
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
INSERT INTO "meta" VALUES('version','2');
INSERT INTO "meta" VALUES('oldest_program','0.6.0');
INSERT INTO "meta" VALUES('last_saved','2027-01-04T17:30:00+00:00');
CREATE TABLE own_description (
            id TEXT PRIMARY KEY,
            car_id TEXT NOT NULL REFERENCES car (id),
            code TEXT NOT NULL,
            text TEXT NOT NULL,
            changed_utc TEXT NOT NULL,
            utc_offset INTEGER NOT NULL,
            UNIQUE (car_id, code)
        );
INSERT INTO "own_description" VALUES('1f2f937d-cf7c-4a3c-904b-306c5bbc557c','9a8d5153-5997-4a16-b316-0b93dd257e64','P1351','Glow plug relay','2027-01-04T17:30:00+00:00',60);
CREATE TABLE raw_answer (
            session_id TEXT NOT NULL REFERENCES session (id),
            request TEXT NOT NULL,
            raw TEXT NOT NULL,
            PRIMARY KEY (session_id, request)
        );
INSERT INTO "raw_answer" VALUES('3405245e-adab-43d7-9885-a32c14bc0bdd','0101','7E8 made up');
CREATE TABLE reply (
            session_id TEXT NOT NULL REFERENCES session (id),
            kind TEXT NOT NULL,
            outcome TEXT NOT NULL,
            raw TEXT NOT NULL,
            PRIMARY KEY (session_id, kind)
        );
INSERT INTO "reply" VALUES('3405245e-adab-43d7-9885-a32c14bc0bdd','stored','answered','7E8064302');
INSERT INTO "reply" VALUES('3405245e-adab-43d7-9885-a32c14bc0bdd','pending','answered','7E8024700');
INSERT INTO "reply" VALUES('3405245e-adab-43d7-9885-a32c14bc0bdd','permanent','not_answered','NO DATA');
CREATE TABLE session (
            number INTEGER PRIMARY KEY,
            id TEXT NOT NULL UNIQUE,
            car_id TEXT NOT NULL REFERENCES car (id),
            time_utc TEXT NOT NULL,
            utc_offset INTEGER NOT NULL,
            clock_wrong INTEGER NOT NULL,
            program TEXT NOT NULL,
            adapter TEXT NOT NULL,
            protocol TEXT NOT NULL,
            log_file TEXT NOT NULL,
            car_confirmed INTEGER NOT NULL,
            complete INTEGER NOT NULL,
            mileage INTEGER
        );
INSERT INTO "session" VALUES(1,'3405245e-adab-43d7-9885-a32c14bc0bdd','9a8d5153-5997-4a16-b316-0b93dd257e64','2027-01-04T17:30:00+00:00',60,0,'0.7.0','Fake','6','2027/x.jsonl',1,0,123456);
CREATE TABLE unit_reply (
            session_id TEXT NOT NULL,
            kind TEXT NOT NULL,
            unit TEXT NOT NULL,
            outcome TEXT NOT NULL,
            PRIMARY KEY (session_id, kind, unit),
            FOREIGN KEY (session_id, kind) REFERENCES reply (session_id, kind)
        );
INSERT INTO "unit_reply" VALUES('3405245e-adab-43d7-9885-a32c14bc0bdd','stored','7E8','answered');
INSERT INTO "unit_reply" VALUES('3405245e-adab-43d7-9885-a32c14bc0bdd','pending','7E8','answered');
CREATE TABLE unit_status (
            session_id TEXT NOT NULL REFERENCES session (id),
            unit TEXT NOT NULL,
            outcome TEXT NOT NULL,
            data TEXT NOT NULL,
            PRIMARY KEY (session_id, unit)
        );
INSERT INTO "unit_status" VALUES('3405245e-adab-43d7-9885-a32c14bc0bdd','7E8','answered','820FEB42');
INSERT INTO "unit_status" VALUES('3405245e-adab-43d7-9885-a32c14bc0bdd','7E9','not_supported','');
CREATE INDEX session_car ON session (car_id, number);
COMMIT;
