CREATE TABLE page_views (
    day VARCHAR(10) NOT NULL,
    page VARCHAR(8) NOT NULL CHECK (page IN ('home','about','blog','album')),
    views BIGINT NOT NULL DEFAULT 0,
    PRIMARY KEY (day, page)
);
