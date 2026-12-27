-- Optional hard guarantee on PostgreSQL (run once after tables exist):
CREATE EXTENSION IF NOT EXISTS btree_gist;
ALTER TABLE booking_reservation ADD CONSTRAINT no_active_overlap
  EXCLUDE USING gist (equipment_id WITH =, tstzrange(start,"end") WITH &&)
  WHERE (status IN ('pending','approved'));
