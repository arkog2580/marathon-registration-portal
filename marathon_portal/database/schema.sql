-- database/schema.sql
-- ====================
-- Marathon Registration Portal – PostgreSQL Schema
-- Run: psql -U <user> -d marathon_db -f database/schema.sql

-- ────────────────────────────────────────────────────────────
-- 0. Setup
-- ────────────────────────────────────────────────────────────
CREATE SCHEMA IF NOT EXISTS marathon;
SET search_path TO marathon;

-- ────────────────────────────────────────────────────────────
-- 1. OLTP Tables (normalised)
-- ────────────────────────────────────────────────────────────

-- 1a. Events
CREATE TABLE IF NOT EXISTS events (
    event_id        VARCHAR(20)    PRIMARY KEY,
    name            VARCHAR(200)   NOT NULL,
    city            VARCHAR(100)   NOT NULL,
    date            DATE           NOT NULL,
    distance_km     NUMERIC(6,2)   NOT NULL CHECK (distance_km > 0),
    created_at      TIMESTAMPTZ    DEFAULT NOW(),
    updated_at      TIMESTAMPTZ    DEFAULT NOW()
);

COMMENT ON TABLE events IS 'Marathon events catalog';

-- 1b. Participants
CREATE TABLE IF NOT EXISTS participants (
    participant_id      VARCHAR(20)   PRIMARY KEY,
    first_name          VARCHAR(100)  NOT NULL,
    last_name           VARCHAR(100),
    email               VARCHAR(255)  UNIQUE,
    phone               VARCHAR(30),
    dob                 DATE,
    age                 SMALLINT      CHECK (age BETWEEN 10 AND 100),
    gender              VARCHAR(20),
    city                VARCHAR(100),
    blood_group         VARCHAR(5),
    t_shirt_size        VARCHAR(5),
    emergency_contact   VARCHAR(150),
    emergency_phone     VARCHAR(30),
    registered_at       TIMESTAMPTZ,
    dq_flag             VARCHAR(10)   DEFAULT 'OK',
    created_at          TIMESTAMPTZ   DEFAULT NOW(),
    updated_at          TIMESTAMPTZ   DEFAULT NOW()
);

COMMENT ON TABLE participants IS 'Individual runner profiles';
CREATE INDEX IF NOT EXISTS idx_participants_city  ON participants(city);
CREATE INDEX IF NOT EXISTS idx_participants_email ON participants(email);
CREATE INDEX IF NOT EXISTS idx_participants_gender ON participants(gender);

-- 1c. Registrations
CREATE TABLE IF NOT EXISTS registrations (
    registration_id   VARCHAR(25)   PRIMARY KEY,
    participant_id    VARCHAR(20)   NOT NULL REFERENCES participants(participant_id) ON DELETE CASCADE,
    event_id          VARCHAR(20)   NOT NULL REFERENCES events(event_id)            ON DELETE CASCADE,
    category          VARCHAR(50),
    bib_number        INTEGER,
    payment_status    VARCHAR(20)   NOT NULL DEFAULT 'Pending'
                        CHECK (payment_status IN ('Paid','Pending','Refunded','Unknown')),
    amount_paid       NUMERIC(10,2) DEFAULT 0.00,
    registration_date TIMESTAMPTZ,
    kit_collected     VARCHAR(5)    DEFAULT 'No',
    created_at        TIMESTAMPTZ   DEFAULT NOW(),
    updated_at        TIMESTAMPTZ   DEFAULT NOW(),
    UNIQUE (participant_id, event_id)            -- one registration per event
);

COMMENT ON TABLE registrations IS 'Links participants to marathon events';
CREATE INDEX IF NOT EXISTS idx_reg_participant  ON registrations(participant_id);
CREATE INDEX IF NOT EXISTS idx_reg_event        ON registrations(event_id);
CREATE INDEX IF NOT EXISTS idx_reg_payment      ON registrations(payment_status);
CREATE INDEX IF NOT EXISTS idx_reg_date         ON registrations(registration_date);

-- 1d. Results
CREATE TABLE IF NOT EXISTS results (
    result_id           VARCHAR(25)   PRIMARY KEY,
    registration_id     VARCHAR(25)   NOT NULL REFERENCES registrations(registration_id) ON DELETE CASCADE,
    finish_time         VARCHAR(10),           -- HH:MM:SS
    finish_time_secs    INTEGER       CHECK (finish_time_secs > 0),
    position_overall    INTEGER,
    position_category   INTEGER,
    pace_per_km         NUMERIC(5,2),
    status              VARCHAR(20)   NOT NULL DEFAULT 'Finished'
                          CHECK (status IN ('Finished','DNF','DNS','Unknown')),
    remarks             TEXT,
    created_at          TIMESTAMPTZ   DEFAULT NOW(),
    updated_at          TIMESTAMPTZ   DEFAULT NOW()
);

COMMENT ON TABLE results IS 'Race finish times and positions';
CREATE INDEX IF NOT EXISTS idx_results_reg_id  ON results(registration_id);
CREATE INDEX IF NOT EXISTS idx_results_status  ON results(status);
CREATE INDEX IF NOT EXISTS idx_results_time    ON results(finish_time_secs);


-- ────────────────────────────────────────────────────────────
-- 2. Automatic updated_at trigger
-- ────────────────────────────────────────────────────────────
CREATE OR REPLACE FUNCTION marathon.set_updated_at()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$;

DO $$
DECLARE
    t TEXT;
BEGIN
    FOREACH t IN ARRAY ARRAY['events','participants','registrations','results']
    LOOP
        EXECUTE format('
            CREATE TRIGGER trg_%s_updated_at
            BEFORE UPDATE ON marathon.%s
            FOR EACH ROW EXECUTE FUNCTION marathon.set_updated_at();
        ', t, t);
    END LOOP;
END;
$$;


-- ────────────────────────────────────────────────────────────
-- 3. DATA WAREHOUSE – Star Schema
-- ────────────────────────────────────────────────────────────

-- Dimension: Date
CREATE TABLE IF NOT EXISTS dim_date (
    date_key        INTEGER       PRIMARY KEY,   -- YYYYMMDD
    full_date       DATE          NOT NULL,
    day             SMALLINT,
    month           SMALLINT,
    month_name      VARCHAR(15),
    quarter         SMALLINT,
    year            SMALLINT,
    day_of_week     SMALLINT,
    day_name        VARCHAR(15),
    is_weekend      BOOLEAN
);

-- Dimension: Participants (denormalised snapshot)
CREATE TABLE IF NOT EXISTS dim_participants (
    participant_key  SERIAL        PRIMARY KEY,
    participant_id   VARCHAR(20)   NOT NULL UNIQUE,
    full_name        VARCHAR(200),
    email            VARCHAR(255),
    gender           VARCHAR(20),
    age              SMALLINT,
    city             VARCHAR(100),
    t_shirt_size     VARCHAR(5),
    effective_from   DATE          DEFAULT CURRENT_DATE,
    effective_to     DATE          DEFAULT '9999-12-31'
);

-- Dimension: Events
CREATE TABLE IF NOT EXISTS dim_events (
    event_key        SERIAL        PRIMARY KEY,
    event_id         VARCHAR(20)   NOT NULL UNIQUE,
    event_name       VARCHAR(200),
    city             VARCHAR(100),
    distance_km      NUMERIC(6,2),
    event_date       DATE
);

-- Fact: Registrations
CREATE TABLE IF NOT EXISTS fact_registrations (
    fact_id              SERIAL        PRIMARY KEY,
    registration_id      VARCHAR(25)   NOT NULL,
    participant_key      INTEGER       REFERENCES dim_participants(participant_key),
    event_key            INTEGER       REFERENCES dim_events(event_key),
    date_key             INTEGER       REFERENCES dim_date(date_key),
    category             VARCHAR(50),
    payment_status       VARCHAR(20),
    amount_paid          NUMERIC(10,2),
    kit_collected        VARCHAR(5),
    finish_time_secs     INTEGER,
    pace_per_km          NUMERIC(5,2),
    position_overall     INTEGER,
    race_status          VARCHAR(20)
);

COMMENT ON TABLE fact_registrations IS 'Central fact table for the registration star schema';
CREATE INDEX IF NOT EXISTS idx_fact_participant ON fact_registrations(participant_key);
CREATE INDEX IF NOT EXISTS idx_fact_event       ON fact_registrations(event_key);
CREATE INDEX IF NOT EXISTS idx_fact_date        ON fact_registrations(date_key);
