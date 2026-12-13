CREATE TABLE editorial_users (
    id INTEGER PRIMARY KEY
) STRICT;

CREATE TABLE editorial_identities (
    issuer TEXT NOT NULL CHECK (issuer <> ''),
    subject TEXT NOT NULL,
    user_id INTEGER NOT NULL REFERENCES editorial_users (id),
    PRIMARY KEY (issuer, subject)
) STRICT;
CREATE INDEX editorial_identities_by_user ON editorial_identities (user_id);

-- The former Access keys did not record an issuer. Archive them until an
-- operator can verify the ownership of an identity before linking it.
CREATE TABLE editorial_legacy_actors (
    id INTEGER PRIMARY KEY,
    actor_key TEXT NOT NULL UNIQUE
) STRICT;

INSERT INTO editorial_legacy_actors (actor_key)
SELECT proposer_key FROM proposals
UNION SELECT reviewer_key FROM reviews
UNION SELECT actor_key FROM editorial_roles
UNION SELECT publisher_key FROM editorial_releases
ORDER BY 1;

INSERT INTO editorial_users (id) SELECT id FROM editorial_legacy_actors;
INSERT INTO editorial_identities (issuer, subject, user_id)
SELECT 'urn:moji:legacy-actor', actor_key, id FROM editorial_legacy_actors;

-- Existing proposals and reviews have dependent rows. Preserve their IDs and
-- foreign keys in place. SQLite cannot add a populated NOT NULL FK in one step.
ALTER TABLE proposals ADD COLUMN proposer_id INTEGER REFERENCES editorial_users (id);
UPDATE proposals SET proposer_id = (
    SELECT id FROM editorial_legacy_actors WHERE actor_key = proposals.proposer_key
);
ALTER TABLE proposals DROP COLUMN proposer_key;

CREATE TRIGGER proposals_require_proposer BEFORE INSERT ON proposals
WHEN NEW.proposer_id IS NULL
BEGIN
    SELECT RAISE(ABORT, 'proposals require a proposer');
END;

CREATE TRIGGER proposals_require_proposer_on_update BEFORE UPDATE OF proposer_id ON proposals
WHEN NEW.proposer_id IS NULL
BEGIN
    SELECT RAISE(ABORT, 'proposals require a proposer');
END;

ALTER TABLE reviews ADD COLUMN reviewer_id INTEGER REFERENCES editorial_users (id);
UPDATE reviews SET reviewer_id = (
    SELECT id FROM editorial_legacy_actors WHERE actor_key = reviews.reviewer_key
);
ALTER TABLE reviews DROP COLUMN reviewer_key;

CREATE TRIGGER reviews_require_reviewer BEFORE INSERT ON reviews
WHEN NEW.reviewer_id IS NULL
BEGIN
    SELECT RAISE(ABORT, 'reviews require a reviewer');
END;

CREATE TRIGGER reviews_require_reviewer_on_update BEFORE UPDATE OF reviewer_id ON reviews
WHEN NEW.reviewer_id IS NULL
BEGIN
    SELECT RAISE(ABORT, 'reviews require a reviewer');
END;

ALTER TABLE editorial_roles RENAME TO editorial_roles_v4;
CREATE TABLE editorial_roles (
    user_id INTEGER NOT NULL REFERENCES editorial_users (id),
    role TEXT NOT NULL CHECK (role IN ('reviewer', 'publisher')),
    PRIMARY KEY (user_id, role)
) STRICT;
INSERT INTO editorial_roles (user_id, role)
SELECT actor.id, roles.role FROM editorial_roles_v4 AS roles
JOIN editorial_legacy_actors AS actor USING (actor_key);
DROP TABLE editorial_roles_v4;

ALTER TABLE editorial_releases RENAME TO editorial_releases_v4;
CREATE TABLE editorial_releases (
    publication_key TEXT PRIMARY KEY REFERENCES search_versions (publication_key),
    review_id INTEGER NOT NULL UNIQUE REFERENCES reviews (id),
    publisher_id INTEGER NOT NULL REFERENCES editorial_users (id),
    published_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
) STRICT;
INSERT INTO editorial_releases (publication_key, review_id, publisher_id, published_at)
SELECT releases.publication_key, releases.review_id, actor.id, releases.published_at
FROM editorial_releases_v4 AS releases
JOIN editorial_legacy_actors AS actor ON actor.actor_key = releases.publisher_key;
DROP TABLE editorial_releases_v4;

DROP TABLE editorial_legacy_actors;
