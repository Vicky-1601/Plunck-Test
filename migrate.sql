-- Run once on your TiDB database. Old results are kept.
USE plankdb;
ALTER TABLE results ADD COLUMN IF NOT EXISTS ended_reason VARCHAR(20) NOT NULL DEFAULT 'manual';
