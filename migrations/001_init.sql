-- One database for every client. Every row that belongs to a client carries
-- tenant_id, and every query in the app filters on the tenant of the person
-- signed in, which comes from their session, never from the browser.

CREATE TABLE tenant (
  id          BIGSERIAL PRIMARY KEY,
  slug        TEXT UNIQUE NOT NULL CHECK (slug ~ '^[a-z0-9][a-z0-9-]{1,40}$'),
  name        TEXT NOT NULL,
  settings    JSONB NOT NULL,          -- planning, approval limits, roles: per client
  active      BOOLEAN NOT NULL DEFAULT TRUE,
  created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE app_user (
  id             BIGSERIAL PRIMARY KEY,
  tenant_id      BIGINT NOT NULL REFERENCES tenant(id),
  email          TEXT UNIQUE NOT NULL CHECK (email = lower(email)),
  name           TEXT NOT NULL,
  role           TEXT NOT NULL,
  store_code     TEXT,
  password_hash  TEXT NOT NULL,
  must_change_password BOOLEAN NOT NULL DEFAULT FALSE,
  active         BOOLEAN NOT NULL DEFAULT TRUE,
  created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
  last_login_at  TIMESTAMPTZ
);

-- Only a hash of each session token is stored, so a copy of the database
-- does not hand over anyone's live session.
CREATE TABLE session (
  token_hash  TEXT PRIMARY KEY,
  user_id     BIGINT NOT NULL REFERENCES app_user(id) ON DELETE CASCADE,
  created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
  expires_at  TIMESTAMPTZ NOT NULL,
  ip          TEXT
);

CREATE TABLE login_attempt (
  at     TIMESTAMPTZ NOT NULL DEFAULT now(),
  email  TEXT,
  ip     TEXT,
  ok     BOOLEAN NOT NULL
);
CREATE INDEX login_attempt_at ON login_attempt (at);

-- Plays keep a stable key (date + kind + subject), so a rebuild of the same
-- day's data updates open plays and never touches a decided one.
CREATE TABLE play (
  tenant_id      BIGINT NOT NULL REFERENCES tenant(id),
  play_id        TEXT NOT NULL,
  play_key       TEXT NOT NULL,
  as_of          DATE NOT NULL,
  kind           TEXT NOT NULL,
  title          TEXT NOT NULL,
  why            TEXT,
  value          DOUBLE PRECISION NOT NULL DEFAULT 0,
  protects       DOUBLE PRECISION NOT NULL DEFAULT 0,
  protects_label TEXT,
  status         TEXT NOT NULL,
  needs_role     TEXT,
  sku_code       TEXT,
  supplier_code  TEXT,
  region         TEXT,
  stores         INT,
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
  PRIMARY KEY (tenant_id, play_id),
  UNIQUE (tenant_id, play_key)
);
CREATE INDEX play_tenant_asof ON play (tenant_id, as_of);

CREATE TABLE play_line (
  tenant_id    BIGINT NOT NULL,
  play_id      TEXT NOT NULL,
  line_no      INT NOT NULL,
  action       TEXT,
  from_store   TEXT, from_name TEXT, from_region TEXT,
  to_store     TEXT, to_name TEXT, to_region TEXT,
  sku_code     TEXT, product_name TEXT,
  qty          DOUBLE PRECISION,
  value        DOUBLE PRECISION,
  protects     DOUBLE PRECISION,
  days_before  DOUBLE PRECISION,
  days_after   DOUBLE PRECISION,
  arrives      TEXT,
  PRIMARY KEY (tenant_id, play_id, line_no),
  FOREIGN KEY (tenant_id, play_id) REFERENCES play (tenant_id, play_id) ON DELETE CASCADE
);

CREATE TABLE task (
  tenant_id   BIGINT NOT NULL REFERENCES tenant(id),
  task_id     TEXT NOT NULL,
  task_key    TEXT NOT NULL,
  as_of       DATE,
  store_code  TEXT NOT NULL,
  store_name  TEXT,
  kind        TEXT NOT NULL,
  title       TEXT NOT NULL,
  detail      TEXT,
  play_id     TEXT,
  status      TEXT NOT NULL DEFAULT 'open',
  answer      TEXT,
  done_by     BIGINT REFERENCES app_user(id),
  done_name   TEXT,
  done_at     TIMESTAMPTZ,
  created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
  PRIMARY KEY (tenant_id, task_id),
  UNIQUE (tenant_id, task_key)
);

CREATE TABLE audit_log (
  id          BIGSERIAL PRIMARY KEY,
  tenant_id   BIGINT NOT NULL REFERENCES tenant(id),
  logged_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
  user_id     BIGINT REFERENCES app_user(id),
  user_name   TEXT NOT NULL,
  role        TEXT NOT NULL,
  action      TEXT NOT NULL,
  play_id     TEXT,
  play_title  TEXT,
  value       DOUBLE PRECISION,
  detail      TEXT,
  ip          TEXT
);
CREATE INDEX audit_tenant_time ON audit_log (tenant_id, logged_at DESC);

-- Builds run in the worker, never in a web request.
CREATE TABLE job (
  id            BIGSERIAL PRIMARY KEY,
  tenant_id     BIGINT NOT NULL REFERENCES tenant(id),
  kind          TEXT NOT NULL DEFAULT 'build',
  status        TEXT NOT NULL DEFAULT 'queued',   -- queued, running, done, failed
  reason        TEXT,                              -- manual, nightly, first load
  requested_by  BIGINT REFERENCES app_user(id),
  requested_name TEXT,
  created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
  started_at    TIMESTAMPTZ,
  finished_at   TIMESTAMPTZ,
  log           TEXT
);
CREATE INDEX job_queue ON job (status, id);

CREATE TABLE upload (
  id           BIGSERIAL PRIMARY KEY,
  tenant_id    BIGINT NOT NULL REFERENCES tenant(id),
  file         TEXT NOT NULL,
  bytes        BIGINT NOT NULL,
  uploaded_by  BIGINT REFERENCES app_user(id),
  uploaded_name TEXT,
  uploaded_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
