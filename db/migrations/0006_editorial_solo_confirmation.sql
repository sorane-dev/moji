ALTER TABLE reviews ADD COLUMN assessment TEXT NOT NULL DEFAULT 'independent_review'
    CHECK (assessment = 'independent_review'
        OR (assessment = 'solo_confirmation' AND verdict = 'approved'
            AND length(trim(reason)) BETWEEN 1 AND 500));

CREATE TRIGGER reviews_solo_confirmation_owner BEFORE INSERT ON reviews
WHEN NEW.assessment = 'solo_confirmation' AND NOT EXISTS (
    SELECT 1
    FROM proposal_revisions AS revision
    JOIN proposals AS proposal ON proposal.id = revision.proposal_id
    WHERE revision.id = NEW.revision_id AND proposal.proposer_id = NEW.reviewer_id
)
BEGIN
    SELECT RAISE(ABORT, 'only the proposer can confirm a solo publication');
END;
