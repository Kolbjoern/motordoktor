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
INSERT INTO "car" VALUES('41a737f5-9760-4348-9ec8-a6f7eb0e7860','2027-01-04T17:30:00+00:00',60,'Test','JTMZZZ00' || 'X00000111','Toyota','RAV4',2014,'','','Made up','6');
CREATE TABLE code (
            session_id TEXT NOT NULL,
            kind TEXT NOT NULL,
            unit TEXT NOT NULL,
            position INTEGER NOT NULL,
            code TEXT NOT NULL,
            PRIMARY KEY (session_id, kind, unit, position),
            FOREIGN KEY (session_id, kind, unit) REFERENCES unit_reply (session_id, kind, unit)
        );
INSERT INTO "code" VALUES('fed5535c-8762-4054-964c-331a8f05b7a8','stored','7E8',0,'P0401');
INSERT INTO "code" VALUES('fed5535c-8762-4054-964c-331a8f05b7a8','stored','7E8',1,'P2463');
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
INSERT INTO "meta" VALUES('version','1');
INSERT INTO "meta" VALUES('oldest_program','0.6.0');
INSERT INTO "meta" VALUES('last_saved','2027-01-04T17:30:00+00:00');
CREATE TABLE reply (
            session_id TEXT NOT NULL REFERENCES session (id),
            kind TEXT NOT NULL,
            outcome TEXT NOT NULL,
            raw TEXT NOT NULL,
            PRIMARY KEY (session_id, kind)
        );
INSERT INTO "reply" VALUES('fed5535c-8762-4054-964c-331a8f05b7a8','stored','answered','7E8064302' || '04012463');
INSERT INTO "reply" VALUES('fed5535c-8762-4054-964c-331a8f05b7a8','pending','answered','7E8024700');
INSERT INTO "reply" VALUES('fed5535c-8762-4054-964c-331a8f05b7a8','permanent','not_answered','NO DATA');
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
INSERT INTO "session" VALUES(1,'fed5535c-8762-4054-964c-331a8f05b7a8','41a737f5-9760-4348-9ec8-a6f7eb0e7860','2027-01-04T17:30:00+00:00',60,0,'0.6.0','Fake','6','2027/x.jsonl',1,1,123456);
CREATE TABLE unit_reply (
            session_id TEXT NOT NULL,
            kind TEXT NOT NULL,
            unit TEXT NOT NULL,
            outcome TEXT NOT NULL,
            PRIMARY KEY (session_id, kind, unit),
            FOREIGN KEY (session_id, kind) REFERENCES reply (session_id, kind)
        );
INSERT INTO "unit_reply" VALUES('fed5535c-8762-4054-964c-331a8f05b7a8','stored','7E8','answered');
INSERT INTO "unit_reply" VALUES('fed5535c-8762-4054-964c-331a8f05b7a8','pending','7E8','answered');
CREATE INDEX session_car ON session (car_id, number);
COMMIT;
