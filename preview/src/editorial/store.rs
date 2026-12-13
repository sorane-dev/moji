use moji_clusters::{Edge, Separation};
use serde::Deserialize;
use worker::{D1Database, D1PreparedStatement, Error, Result};

use super::Actor;
use crate::rows;

const PROPOSAL: &str = "
    SELECT revision.id AS revision_id, revision.proposal_id, proposal.proposer_id, revision.revision, revision.claim_id,
           revision.reason, context.publication_key AS base, context.evidence_record_id,
           review.verdict, review.reason AS review_reason, review.assessment,
           review.reviewer_id AS assessor_id, datetime(review.reviewed_at, '+9 hours') AS assessed_at_jst,
           CASE WHEN active.publication_key = context.publication_key THEN 1 ELSE 0 END AS current,
           published.publication_key AS release, editorial_releases.publisher_id
    FROM editorial_context AS context
    JOIN proposal_revisions AS revision ON revision.id = context.revision_id
    JOIN proposals AS proposal ON proposal.id = revision.proposal_id
    LEFT JOIN reviews AS review ON review.revision_id = revision.id
    JOIN search_active_version AS active ON active.slot = 1
    LEFT JOIN search_versions AS published
        ON published.publication_key = 'editorial-' || revision.id
    LEFT JOIN editorial_releases ON editorial_releases.publication_key = published.publication_key
        AND editorial_releases.review_id = review.id
    WHERE NOT EXISTS (
        SELECT 1 FROM proposal_revisions AS newer
        WHERE newer.proposal_id = revision.proposal_id AND newer.revision > revision.revision
    )";

#[derive(Deserialize)]
pub(super) struct Claim {
    pub(super) subject_namespace: String,
    pub(super) subject_value: String,
    pub(super) object_namespace: String,
    pub(super) object_value: String,
    pub(super) kind: String,
    pub(super) source_key: String,
    pub(super) source_version: String,
    pub(super) locator: String,
    pub(super) raw_text: String,
    pub(super) uri: Option<String>,
}

#[derive(Deserialize)]
pub(super) struct Evidence {
    pub(super) id: u32,
    pub(super) source_key: String,
    pub(super) version: String,
    pub(super) locator: String,
    pub(super) raw_text: String,
    pub(super) uri: Option<String>,
}

#[derive(Deserialize)]
pub(super) struct Draft {
    pub(super) revision_id: u32,
    pub(super) proposal_id: u32,
    pub(super) proposer_id: u32,
    pub(super) revision: u32,
    pub(super) claim_id: u32,
    pub(super) reason: String,
    pub(super) base: String,
    pub(super) evidence_record_id: u32,
    pub(super) verdict: Option<String>,
    pub(super) review_reason: Option<String>,
    assessment: Option<String>,
    pub(super) assessor_id: Option<u32>,
    pub(super) assessed_at_jst: Option<String>,
    pub(super) current: u8,
    pub(super) release: Option<String>,
    pub(super) publisher_id: Option<u32>,
}

impl Draft {
    pub(super) fn solo_confirmed(&self) -> bool {
        self.assessment.as_deref() == Some("solo_confirmation")
    }

    pub(super) fn status(&self) -> &str {
        if self.release.is_some() {
            return if self.solo_confirmed() {
                "公開済み（第三者未審査）"
            } else {
                "公開済み"
            };
        }
        match self.verdict.as_deref() {
            Some("approved") => "承認済み",
            Some("returned") => "差し戻し",
            Some("rejected") => "却下",
            _ => "審査待ち",
        }
    }
}

pub(super) fn statement(db: &D1Database, sql: &str, args: &[&str]) -> Result<D1PreparedStatement> {
    let args = args.iter().map(|value| (*value).into()).collect::<Vec<_>>();
    db.prepare(sql).bind(&args)
}

pub(super) async fn claim(db: &D1Database, base: &str, id: &str) -> Result<Option<Claim>> {
    Ok(rows(db, "
        SELECT subject_namespace, subject_value, object_namespace, object_value,
               relation.kind, relation.source_key, source_version, relation.locator, record.raw_text, uri
        FROM published_relations AS relation
        JOIN source_claims AS source ON source.id = relation.claim_id
        JOIN source_records AS record ON record.id = source.record_id
        WHERE publication_key = ?1 AND claim_id = ?2 AND object_namespace IS NOT NULL
        ", &[base, id]).await?.pop())
}

pub(super) async fn evidence(db: &D1Database, base: &str, id: &str) -> Result<Vec<Evidence>> {
    rows(db, "
        SELECT DISTINCT record.id, snapshot.source_key, snapshot.version, record.locator, record.raw_text, snapshot.uri
        FROM source_claims AS target
        JOIN source_claims AS source ON source.subject_id IN (target.subject_id, target.object_id)
                                    OR source.object_id IN (target.subject_id, target.object_id)
        JOIN source_records AS record ON record.id = source.record_id
        JOIN source_snapshots AS snapshot ON snapshot.id = record.snapshot_id
        JOIN published_relations AS relation ON relation.claim_id = source.id
        WHERE target.id = ?2 AND relation.publication_key = ?1 AND record.id <> target.record_id
        ORDER BY snapshot.source_key, record.locator, record.id
        ", &[base, id]).await
}

pub(super) async fn draft(db: &D1Database, id: &str) -> Result<Option<Draft>> {
    Ok(rows(
        db,
        &format!("{PROPOSAL} AND revision.proposal_id = ?1"),
        &[id],
    )
    .await?
    .pop())
}

#[derive(Deserialize)]
pub(super) struct EarlierRevision {
    pub(super) revision: u32,
    pub(super) reason: String,
    pub(super) review_reason: String,
}

pub(super) async fn earlier_revisions(
    db: &D1Database,
    draft: &Draft,
) -> Result<Vec<EarlierRevision>> {
    rows(
        db,
        "SELECT previous.revision, previous.reason, review.reason AS review_reason
        FROM proposal_revisions AS previous
        JOIN reviews AS review ON review.revision_id = previous.id AND review.verdict = 'returned'
        WHERE previous.proposal_id = ?1 AND previous.revision < ?2
        ORDER BY previous.revision DESC",
        &[&draft.proposal_id.to_string(), &draft.revision.to_string()],
    )
    .await
}

pub(super) async fn is_active(db: &D1Database, version: &str) -> Result<bool> {
    Ok(db
        .prepare("SELECT publication_key FROM search_active_version WHERE slot = 1 AND publication_key = ?1")
        .bind(&[version.into()])?
        .first::<String>(Some("publication_key"))
        .await?
        .is_some())
}

#[derive(Deserialize)]
struct EdgeRow {
    first_value: String,
    second_value: String,
    claim_id: i64,
}

#[derive(Deserialize)]
struct SeparationRow {
    first_value: String,
    second_value: String,
    review_id: i64,
}

pub(super) fn scalar(value: &str) -> Result<char> {
    value
        .strip_prefix("U+")
        .and_then(|hex| u32::from_str_radix(hex, 16).ok())
        .and_then(char::from_u32)
        .filter(|ch| value == unicode(*ch))
        .ok_or_else(|| Error::RustError(format!("Invalid cluster member {value}")))
}

pub(super) fn unicode(value: char) -> String {
    format!("U+{:04X}", u32::from(value))
}

pub(super) async fn clusters(db: &D1Database, base: &str, excluded: u32) -> Result<Vec<Vec<char>>> {
    let edges = rows::<EdgeRow>(
        db,
        "SELECT first_value, second_value, claim_id
        FROM variant_cluster_edges WHERE publication_key = ?1 AND claim_id <> ?2",
        &[base, &excluded.to_string()],
    )
    .await?
    .into_iter()
    .map(|row| {
        Ok(Edge {
            first: scalar(&row.first_value)?,
            second: scalar(&row.second_value)?,
            claim_id: row.claim_id,
        })
    })
    .collect::<Result<Vec<_>>>()?;
    let separations = rows::<SeparationRow>(
        db,
        "SELECT first_value, second_value, review_id
        FROM variant_cluster_separations WHERE publication_key = ?1",
        &[base],
    )
    .await?
    .into_iter()
    .map(|row| {
        Ok(Separation {
            first: scalar(&row.first_value)?,
            second: scalar(&row.second_value)?,
            review_id: row.review_id,
        })
    })
    .collect::<Result<Vec<_>>>()?;
    moji_clusters::build(&edges, &separations).map_err(|conflicts| {
        Error::RustError(format!("Conflicting cluster relationships: {conflicts:?}"))
    })
}

pub(super) async fn submit(
    db: &D1Database,
    actor: &Actor,
    base: &str,
    claim: &str,
    proof: u32,
    reason: &str,
) -> Result<Option<u32>> {
    const EXISTING: &str = "SELECT revision.proposal_id FROM editorial_context AS context
        JOIN proposal_revisions AS revision ON revision.id = context.revision_id
        JOIN proposals AS proposal ON proposal.id = revision.proposal_id
        WHERE context.publication_key = ?1 AND revision.claim_id = ?2
          AND context.evidence_record_id = ?3 AND revision.reason = ?4 AND revision.revision = 1
          AND proposal.proposer_id = ?5";
    let proof = proof.to_string();
    let args = [base, claim, &proof, reason, &actor.id.to_string()];
    let outcome = db.batch(vec![
        statement(db, &format!("INSERT INTO proposals (proposer_id)
            SELECT ?5 FROM search_active_version WHERE slot = 1 AND publication_key = ?1
            AND NOT EXISTS ({EXISTING})"), &args)?,
        statement(db, "INSERT INTO proposal_revisions (proposal_id, revision, claim_id, action, reason)
            SELECT last_insert_rowid(), 1, ?1, 'exclude', ?2 WHERE changes() = 1 RETURNING proposal_id", &[claim, reason])?,
        statement(db, "INSERT INTO editorial_context
            SELECT last_insert_rowid(), ?1, ?2 WHERE changes() = 1", &[base, &proof])?,
    ]).await?;
    #[derive(Deserialize)]
    struct Submitted {
        proposal_id: u32,
    }
    if let Some(row) = outcome[1].results::<Submitted>()?.pop() {
        return Ok(Some(row.proposal_id));
    }
    Ok(rows::<Submitted>(
        db,
        &format!("{EXISTING} ORDER BY revision.proposal_id LIMIT 1"),
        &args,
    )
    .await?
    .pop()
    .map(|row| row.proposal_id))
}

pub(super) async fn revise(
    db: &D1Database,
    actor: &Actor,
    draft: &Draft,
    proof: u32,
    reason: &str,
) -> Result<bool> {
    let rev = draft.revision_id.to_string();
    let outcome = db.batch(vec![
        statement(db, "INSERT INTO proposal_revisions (proposal_id, revision, claim_id, action, reason)
            SELECT current.proposal_id, current.revision + 1, current.claim_id, 'exclude', ?2
            FROM proposal_revisions AS current
            JOIN proposals AS proposal ON proposal.id = current.proposal_id AND proposal.proposer_id = ?3
            JOIN reviews ON reviews.revision_id = current.id AND reviews.verdict = 'returned'
            JOIN editorial_context ON editorial_context.revision_id = current.id
            JOIN search_active_version AS active ON active.slot = 1 AND active.publication_key = editorial_context.publication_key
            WHERE current.id = ?1 AND NOT EXISTS (
                SELECT 1 FROM proposal_revisions AS newer
                WHERE newer.proposal_id = current.proposal_id AND newer.revision > current.revision
            )", &[&rev, reason, &actor.id.to_string()])?,
        statement(db, "INSERT INTO editorial_context
            SELECT last_insert_rowid(), ?1, ?2 WHERE changes() = 1", &[&draft.base, &proof.to_string()])?,
    ]).await?;
    Ok(outcome[0].meta()?.and_then(|meta| meta.changes) == Some(1))
}

pub(super) async fn review(
    db: &D1Database,
    actor: &Actor,
    draft: &Draft,
    verdict: &str,
    reason: &str,
) -> Result<bool> {
    let rev = draft.revision_id.to_string();
    let outcome = db.batch(vec![
        statement(db, "INSERT INTO reviews (revision_id, reviewer_id, verdict, reason)
            SELECT context.revision_id, ?4, ?2, ?3
            FROM editorial_context AS context
            JOIN proposal_revisions AS revision ON revision.id = context.revision_id
            JOIN proposals AS proposal ON proposal.id = revision.proposal_id AND proposal.proposer_id <> ?4
            JOIN editorial_roles AS permission ON permission.user_id = ?4 AND permission.role = 'reviewer'
            JOIN search_active_version AS active ON active.slot = 1 AND active.publication_key = context.publication_key
            WHERE context.revision_id = ?1 AND NOT EXISTS (
                SELECT 1 FROM reviews WHERE revision_id = ?1
            )", &[&rev, verdict, reason, &actor.id.to_string()])?,
        statement(db, "INSERT INTO review_evidence
            SELECT last_insert_rowid(), evidence_record_id FROM editorial_context
            WHERE revision_id = ?1 AND changes() = 1", &[&rev])?,
    ]).await?;
    Ok(outcome[0].meta()?.and_then(|meta| meta.changes) == Some(1))
}

pub(super) async fn publish(
    db: &D1Database,
    actor: &Actor,
    draft: &Draft,
    solo_reason: Option<&str>,
) -> Result<bool> {
    let revision = draft.revision_id.to_string();
    let candidate = format!("editorial-{revision}");
    let mut label = format!("訂正提案 {} の反映", draft.proposal_id);
    let actor_id = actor.id.to_string();
    let mut writes = Vec::new();
    let assessment = if let Some(reason) = solo_reason {
        label.push_str("（第三者未審査）");
        writes.push(statement(db, "INSERT INTO reviews (revision_id, reviewer_id, verdict, reason, assessment)
            SELECT context.revision_id, ?2, 'approved', ?3, 'solo_confirmation'
            FROM editorial_context AS context
            JOIN proposal_revisions AS revision ON revision.id = context.revision_id
            JOIN proposals AS proposal ON proposal.id = revision.proposal_id AND proposal.proposer_id = ?2
            JOIN editorial_roles AS permission ON permission.user_id = ?2 AND permission.role = 'publisher'
            JOIN search_active_version AS active ON active.slot = 1 AND active.publication_key = context.publication_key
            WHERE context.revision_id = ?1
              AND NOT EXISTS (SELECT 1 FROM reviews WHERE revision_id = ?1)
              AND NOT EXISTS (
                SELECT 1 FROM proposal_revisions AS newer
                WHERE newer.proposal_id = revision.proposal_id AND newer.revision > revision.revision
              )", &[&revision, &actor_id, reason])?);
        writes.push(statement(
            db,
            "INSERT INTO review_evidence (review_id, record_id)
            SELECT last_insert_rowid(), evidence_record_id FROM editorial_context
            WHERE revision_id = ?1 AND changes() = 1",
            &[&revision],
        )?);
        "solo_confirmation"
    } else {
        "independent_review"
    };
    let groups = clusters(db, &draft.base, draft.claim_id).await?;
    let membership = groups
        .iter()
        .flat_map(|group| {
            let representative = unicode(group[0]);
            group
                .iter()
                .map(move |&member| (unicode(member), representative.clone()))
        })
        .collect::<Vec<_>>();
    let membership =
        serde_json::to_string(&membership).map_err(|error| Error::RustError(error.to_string()))?;
    writes.extend([
        // A solo publication also requires the confirmation and evidence written
        // by this batch. An independent review can be published separately.
        statement(db, "INSERT INTO publications (key, policy_version)
            VALUES (?1, (
                SELECT base.policy_version FROM publications AS base
                JOIN search_active_version AS active ON active.slot = 1 AND active.publication_key = base.key
                JOIN editorial_context AS context ON context.publication_key = base.key
                JOIN reviews ON reviews.revision_id = context.revision_id AND reviews.verdict = 'approved'
                JOIN editorial_roles AS permission ON permission.user_id = ?4 AND permission.role = 'publisher'
                WHERE base.key = ?2 AND context.revision_id = ?3 AND base.policy_version = 'variants-1'
                  AND reviews.assessment = ?5
                  AND (?5 = 'independent_review' OR (reviews.reviewer_id = ?4 AND changes() = 1))
            ))", &[&candidate, &draft.base, &revision, &actor_id, assessment])?,
        statement(db, "INSERT INTO publication_inputs
            SELECT ?1, snapshot_id, parser_version FROM publication_inputs WHERE publication_key = ?2",
            &[&candidate, &draft.base])?,
        statement(db, "INSERT INTO publication_claims
            SELECT ?1, claim_id,
                CASE WHEN claim_id = ?3 THEN 'excluded' ELSE status END,
                CASE WHEN claim_id = ?3 THEN (SELECT id FROM reviews WHERE revision_id = ?4) ELSE review_id END
            FROM publication_claims WHERE publication_key = ?2",
            &[&candidate, &draft.base, &draft.claim_id.to_string(), &revision])?,
        statement(db, "INSERT INTO publication_pair_reviews
            SELECT ?1, first_id, second_id, purpose, review_id FROM publication_pair_reviews WHERE publication_key = ?2",
            &[&candidate, &draft.base])?,
        statement(db, "INSERT INTO search_cluster_members
            SELECT ?1, json_extract(value, '$[0]'), json_extract(value, '$[1]') FROM json_each(?2)",
            &[&candidate, &membership])?,
        statement(db, "INSERT INTO search_versions VALUES (?1, ?2)", &[&candidate, &label])?,
        statement(db, "INSERT INTO editorial_releases (publication_key, review_id, publisher_id)
            SELECT ?1, id, ?3 FROM reviews WHERE revision_id = ?2 AND verdict = 'approved'",
            &[&candidate, &revision, &actor_id])?,
        statement(db, "UPDATE search_active_version SET publication_key = ?1 WHERE slot = 1", &[&candidate])?,
    ]);
    match db.batch(writes).await {
        Ok(_) => Ok(true),
        Err(_) if !is_active(db, &draft.base).await? => Ok(false),
        Err(_)
            if solo_reason.is_some()
                && self::draft(db, &draft.proposal_id.to_string())
                    .await?
                    .is_some_and(|current| {
                        current.verdict.is_some() || current.revision_id != draft.revision_id
                    }) =>
        {
            Ok(false)
        }
        Err(_)
            if !db
                .prepare(
                    "SELECT role FROM editorial_roles WHERE user_id = ?1 AND role = 'publisher'",
                )
                .bind(&[actor.id.into()])?
                .first::<String>(Some("role"))
                .await?
                .is_some() =>
        {
            Ok(false)
        }
        Err(error) => Err(error),
    }
}

pub(super) async fn proposals(db: &D1Database, actor: &Actor) -> Result<Vec<Draft>> {
    rows(
        db,
        &format!(
            "{PROPOSAL} AND (proposal.proposer_id = ?1 OR EXISTS (
            SELECT 1 FROM editorial_roles WHERE user_id = ?1
        )) ORDER BY revision.proposal_id DESC LIMIT 50"
        ),
        &[&actor.id.to_string()],
    )
    .await
}
