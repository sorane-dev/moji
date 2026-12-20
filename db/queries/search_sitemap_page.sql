WITH relations AS MATERIALIZED (
    SELECT subject_namespace, subject_value, object_namespace, object_value
    FROM published_relations
    WHERE publication_key = ?1
)
SELECT namespace, value FROM (
    SELECT subject_namespace AS namespace, subject_value AS value FROM relations
    UNION
    SELECT object_namespace, object_value FROM relations
)
WHERE namespace IN ('unicode', 'mj', 'gj') AND value IS NOT NULL
ORDER BY namespace, value
LIMIT CAST(?2 AS INTEGER) OFFSET CAST(?3 AS INTEGER);
