use std::collections::{BTreeMap, BTreeSet, VecDeque, btree_map::Entry};

#[derive(Clone, Copy)]
pub struct Edge {
    pub first: char,
    pub second: char,
    pub claim_id: i64,
}

#[derive(Clone, Copy)]
pub struct Separation {
    pub first: char,
    pub second: char,
    pub review_id: i64,
}

#[derive(Debug, Eq, PartialEq)]
pub struct Step {
    pub from: char,
    pub to: char,
    pub claim_ids: Vec<i64>,
}

#[derive(Debug, Eq, PartialEq)]
pub struct Conflict {
    pub review_id: i64,
    pub path: Vec<Step>,
}

type Graph = BTreeMap<char, BTreeMap<char, BTreeSet<i64>>>;

fn ordered_pair(first: char, second: char) -> (char, char) {
    (first.min(second), first.max(second))
}

/// Removes direct edges ruled out by pair judgments and checks the remaining connectivity.
/// A contradiction prevents generating any clusters for this version.
pub fn build(edges: &[Edge], separations: &[Separation]) -> Result<Vec<Vec<char>>, Vec<Conflict>> {
    let blocked: BTreeSet<_> = separations
        .iter()
        .map(|rule| ordered_pair(rule.first, rule.second))
        .collect();
    let mut graph = Graph::new();
    for &Edge {
        first,
        second,
        claim_id,
    } in edges
    {
        graph.entry(first).or_default();
        graph.entry(second).or_default();
        if first != second && !blocked.contains(&ordered_pair(first, second)) {
            graph
                .entry(first)
                .or_default()
                .entry(second)
                .or_default()
                .insert(claim_id);
            graph
                .entry(second)
                .or_default()
                .entry(first)
                .or_default()
                .insert(claim_id);
        }
    }

    let mut representatives = BTreeMap::new();
    let mut clusters = Vec::new();
    for &start in graph.keys() {
        if let Entry::Vacant(entry) = representatives.entry(start) {
            entry.insert(start);
        } else {
            continue;
        }
        let mut members = Vec::new();
        let mut queue = VecDeque::from([start]);
        while let Some(current) = queue.pop_front() {
            members.push(current);
            for &next in graph[&current].keys() {
                if let Entry::Vacant(entry) = representatives.entry(next) {
                    entry.insert(start);
                    queue.push_back(next);
                }
            }
        }
        members.sort_unstable();
        clusters.push(members);
    }

    let mut conflicts = Vec::new();
    for rule in separations {
        if let Some(first) = representatives.get(&rule.first)
            && representatives.get(&rule.second) == Some(first)
        {
            conflicts.push(Conflict {
                review_id: rule.review_id,
                path: shortest_path(&graph, rule.first, rule.second),
            });
        }
    }
    conflicts.sort_unstable_by_key(|conflict| conflict.review_id);
    if conflicts.is_empty() {
        Ok(clusters)
    } else {
        Err(conflicts)
    }
}

fn shortest_path(graph: &Graph, start: char, target: char) -> Vec<Step> {
    let mut queue = VecDeque::from([start]);
    let mut parents = BTreeMap::from([(start, start)]);
    while let Some(current) = queue.pop_front() {
        if current == target {
            break;
        }
        for &next in graph[&current].keys() {
            if let Entry::Vacant(entry) = parents.entry(next) {
                entry.insert(current);
                queue.push_back(next);
            }
        }
    }

    let mut path = Vec::new();
    let mut to = target;
    while to != start {
        let from = parents[&to];
        path.push(Step {
            from,
            to,
            claim_ids: graph[&from][&to].iter().copied().collect(),
        });
        to = from;
    }
    path.reverse();
    path
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn conflict_path_retains_all_supporting_claims_in_stable_order() {
        let mut edges = [
            Edge {
                first: '甲',
                second: '乙',
                claim_id: 9,
            },
            Edge {
                first: '乙',
                second: '甲',
                claim_id: 2,
            },
            Edge {
                first: '乙',
                second: '丙',
                claim_id: 5,
            },
            Edge {
                first: '丙',
                second: '甲',
                claim_id: 7,
            },
        ];
        let separations = [Separation {
            first: '甲',
            second: '丙',
            review_id: 15,
        }];
        let reported = build(&edges, &separations).unwrap_err();
        assert_eq!(reported[0].path[0].claim_ids, vec![2, 9]);
        assert_eq!(reported[0].path[1].claim_ids, vec![5]);
        edges.reverse();
        assert_eq!(reported, build(&edges, &separations).unwrap_err());
    }
}
