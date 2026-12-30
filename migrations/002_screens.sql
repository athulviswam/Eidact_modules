-- For the finalized screens: approving part of a play, offers, and what
-- store managers report from the floor.

ALTER TABLE play_line ADD COLUMN excluded BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE play ADD COLUMN approved_value DOUBLE PRECISION;

CREATE TABLE promotion (
  id            BIGSERIAL PRIMARY KEY,
  tenant_id     BIGINT NOT NULL REFERENCES tenant(id),
  name          TEXT NOT NULL,
  sku_code      TEXT NOT NULL,
  region        TEXT,                       -- NULL means every region
  starts_on     DATE NOT NULL,
  ends_on       DATE NOT NULL,
  offer         TEXT,                       -- "2+1", "15% off"
  expected_lift DOUBLE PRECISION NOT NULL,  -- sales during the offer, as a multiple of normal
  real_lift     DOUBLE PRECISION,           -- filled in after the offer
  status        TEXT NOT NULL DEFAULT 'planned',
  created_by    BIGINT REFERENCES app_user(id),
  created_name  TEXT,
  created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
  CHECK (ends_on >= starts_on),
  CHECK (expected_lift > 0 AND expected_lift <= 10)
);
CREATE INDEX promotion_tenant ON promotion (tenant_id, starts_on);
