-- Crew: store staffing. The build drafts next week's roster in the client's
-- analytics database; the decisions people make about it live here.

CREATE TABLE crew_decision (
  tenant_id      BIGINT NOT NULL REFERENCES tenant(id),
  decision_id    TEXT NOT NULL,
  decision_key   TEXT NOT NULL,
  week_start     DATE NOT NULL,
  kind           TEXT NOT NULL,            -- cover (no pharmacist), shift, lend, overtime, agency, trim, leave, question
  title          TEXT NOT NULL,
  why            TEXT,
  store_code     TEXT,
  store_name     TEXT,
  region         TEXT,
  days           TEXT,                     -- e.g. "Sat 19, Sun 20"
  hours          DOUBLE PRECISION NOT NULL DEFAULT 0,   -- person-hours of gap it closes (negative: hours it trims)
  gap_hours      DOUBLE PRECISION NOT NULL DEFAULT 0,   -- person-hours short before it
  cost           DOUBLE PRECISION NOT NULL DEFAULT 0,   -- extra pay, rupees (negative: a saving)
  options        JSONB NOT NULL DEFAULT '[]',           -- ways to do it, each with the shift changes
  chosen         INT NOT NULL DEFAULT 0,
  rx             BOOLEAN NOT NULL DEFAULT FALSE,        -- about a pharmacist gap
  status         TEXT NOT NULL DEFAULT 'proposed',
  rank           INT,
  created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
  decided_by     BIGINT REFERENCES app_user(id),
  decided_name   TEXT,
  decided_at     TIMESTAMPTZ,
  escalated_by   BIGINT REFERENCES app_user(id),
  escalated_name TEXT,
  note           TEXT,
  answer         TEXT,
  PRIMARY KEY (tenant_id, decision_id),
  UNIQUE (tenant_id, decision_key)
);
CREATE INDEX crew_decision_week ON crew_decision (tenant_id, week_start);
