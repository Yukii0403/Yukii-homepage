-- UTC timestamps are fixed-width ISO 8601 (microseconds + Z) in both engines.
CREATE TABLE posts (
    id VARCHAR(32) PRIMARY KEY,
    author VARCHAR(20) NOT NULL,
    body VARCHAR(320) NOT NULL,
    role VARCHAR(5) NOT NULL CHECK (role IN ('guest','owner')),
    created_at VARCHAR(27) NOT NULL,
    display_at VARCHAR(27) NOT NULL,
    cover_index INTEGER CHECK (cover_index BETWEEN 0 AND 5),
    hidden INTEGER NOT NULL DEFAULT 0 CHECK (hidden IN (0,1)),
    request_key VARCHAR(128) UNIQUE,
    fingerprint VARCHAR(64) NOT NULL
);
CREATE INDEX posts_public ON posts(hidden, created_at DESC, id DESC);
CREATE INDEX posts_role ON posts(hidden, role, created_at DESC, id DESC);
CREATE TABLE photos (
    id VARCHAR(32) PRIMARY KEY,
    post_id VARCHAR(32) NOT NULL REFERENCES posts(id) ON DELETE CASCADE,
    position INTEGER NOT NULL CHECK (position BETWEEN 0 AND 5),
    width INTEGER NOT NULL,
    height INTEGER NOT NULL,
    thumb_width INTEGER NOT NULL,
    thumb_height INTEGER NOT NULL,
    bytes INTEGER NOT NULL,
    UNIQUE (post_id, position)
);
-- A single lock row serializes quota checks, request keys and admin writes.
CREATE TABLE album_lock (id INTEGER PRIMARY KEY);
INSERT INTO album_lock VALUES (1);
