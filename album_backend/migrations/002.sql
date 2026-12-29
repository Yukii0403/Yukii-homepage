-- Keep the original calendar day for posts with no clock time, even across time zones.
ALTER TABLE posts ADD COLUMN display_day VARCHAR(10);
CREATE INDEX posts_wall ON posts(hidden, display_at DESC, created_at DESC, id DESC);
CREATE INDEX posts_wall_role ON posts(hidden, role, display_at DESC, created_at DESC, id DESC);
