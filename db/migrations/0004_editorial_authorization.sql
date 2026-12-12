CREATE TABLE editorial_roles (
    actor_key TEXT NOT NULL CHECK (actor_key <> ''),
    role TEXT NOT NULL CHECK (role IN ('reviewer', 'publisher')),
    PRIMARY KEY (actor_key, role)
) STRICT;

CREATE TABLE editorial_releases (
    publication_key TEXT PRIMARY KEY REFERENCES search_versions (publication_key),
    review_id INTEGER NOT NULL UNIQUE REFERENCES reviews (id),
    publisher_key TEXT NOT NULL CHECK (publisher_key <> ''),
    published_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
) STRICT;
