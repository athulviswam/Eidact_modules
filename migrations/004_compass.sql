-- Compass: assortment and shelf space. The build works out range plans in the
-- client's analytics database; what people decide about them lives here.

CREATE TABLE compass_plan (
  tenant_id      BIGINT NOT NULL REFERENCES tenant(id),
  plan_id        TEXT NOT NULL,
  plan_key       TEXT NOT NULL,
  as_of          DATE NOT NULL,             -- the last week of sales the plan was worked out from
  category       TEXT NOT NULL,
  group_id       TEXT NOT NULL,             -- the store group: stores whose shoppers buy alike
  group_name     TEXT NOT NULL,
  title          TEXT NOT NULL,
  why            TEXT,
  gain_year      DOUBLE PRECISION NOT NULL DEFAULT 0,   -- margin a year, rupees, if every line is approved
  sales_year     DOUBLE PRECISION NOT NULL DEFAULT 0,
  sales_at_stake DOUBLE PRECISION NOT NULL DEFAULT 0,   -- a year's sales of the lines it drops, before any switch
  stores         JSONB NOT NULL DEFAULT '[]',
  lines          JSONB NOT NULL DEFAULT '[]',           -- one change at one store each: a swap, a drop, an add, facings
  approved_lines JSONB NOT NULL DEFAULT '[]',           -- the line ids approved, when only part of the plan is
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
  PRIMARY KEY (tenant_id, plan_id),
  UNIQUE (tenant_id, plan_key)
);
CREATE INDEX compass_plan_as_of ON compass_plan (tenant_id, as_of);

-- what a store manager has done about an approved change: taken off the shelf, put on it
CREATE TABLE compass_done (
  tenant_id  BIGINT NOT NULL REFERENCES tenant(id),
  plan_id    TEXT NOT NULL,
  line_id    TEXT NOT NULL,
  done_by    BIGINT REFERENCES app_user(id),
  done_name  TEXT,
  done_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
  PRIMARY KEY (tenant_id, plan_id, line_id)
);
