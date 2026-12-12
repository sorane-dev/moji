SELECT relation.claim_id, relation.kind, relation.subject_namespace, relation.subject_value,
       relation.object_namespace, relation.object_value, relation.source_key, relation.source_version,
       relation.artifact, relation.uri, relation.sha256, relation.locator,
       snapshot.terms
FROM published_relations AS relation
JOIN source_claims AS claim ON claim.id = relation.claim_id
JOIN source_records AS record ON record.id = claim.record_id
JOIN source_snapshots AS snapshot ON snapshot.id = record.snapshot_id
WHERE relation.publication_key = ?1 AND relation.claim_id IN (
    SELECT id FROM source_claims WHERE subject_id = (SELECT id FROM identifiers WHERE namespace_key = ?2 AND value = ?3)
    UNION
    SELECT id FROM source_claims WHERE object_id = (SELECT id FROM identifiers WHERE namespace_key = ?2 AND value = ?3)
)
ORDER BY relation.kind, relation.subject_value, relation.object_value, relation.source_key, relation.locator;
