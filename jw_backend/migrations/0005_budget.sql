-- Shared by the new backend's runners. Reservations are charged even on lost ACK.
CREATE TABLE IF NOT EXISTS jw_budget (
  token TEXT PRIMARY KEY NOT NULL,
  started INTEGER NOT NULL,
  expires INTEGER NOT NULL,
  units TEXT NOT NULL CHECK(json_valid(units)),
  caps TEXT NOT NULL CHECK(json_valid(caps)),
  blocked INTEGER NOT NULL DEFAULT 0 CHECK(blocked IN (0,1))
);
-- statement-breakpoint
CREATE INDEX IF NOT EXISTS jw_budget_start ON jw_budget(started);
