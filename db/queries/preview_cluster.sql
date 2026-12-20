SELECT member_value FROM search_cluster_members
WHERE publication_key = ?1 AND ?2 IN ('unicode', 'gj') AND representative_value = (
    SELECT representative_value FROM search_cluster_members WHERE publication_key = ?1 AND member_value = ?3
)
ORDER BY member_value;
