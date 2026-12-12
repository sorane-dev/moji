use std::{
    env,
    error::Error,
    io::{self, Write},
    process::ExitCode,
};

use moji_clusters::{self as clusters, Edge, Separation};
use rusqlite::{Connection, OpenFlags, OptionalExtension, Row, types::Type};

fn scalar(row: &Row<'_>, index: usize) -> rusqlite::Result<char> {
    let value: String = row.get(index)?;
    value
        .strip_prefix("U+")
        .and_then(|hex| u32::from_str_radix(hex, 16).ok())
        .and_then(char::from_u32)
        .filter(|&character| value == format!("U+{:04X}", u32::from(character)))
        .ok_or_else(|| {
            rusqlite::Error::FromSqlConversionFailure(
                index,
                Type::Text,
                format!("invalid Unicode scalar identifier {value:?}").into(),
            )
        })
}

fn run() -> Result<ExitCode, Box<dyn Error>> {
    let arguments: Vec<_> = env::args_os().skip(1).collect();
    let [path, publication] = arguments.as_slice() else {
        return Err("usage: cluster-preview DATABASE PUBLICATION".into());
    };
    let publication = publication
        .to_str()
        .ok_or("publication key must be UTF-8")?;
    let mut database = Connection::open_with_flags(path, OpenFlags::SQLITE_OPEN_READ_ONLY)?;
    let snapshot = database.transaction()?;
    let policy: Option<String> = snapshot
        .query_row(
            "SELECT policy_version FROM publications WHERE key = ?1",
            [publication],
            |row| row.get(0),
        )
        .optional()?;
    match policy.as_deref() {
        Some("variants-1") => (),
        Some(other) => return Err(format!("unsupported cluster policy {other:?}").into()),
        None => return Err(format!("unknown publication {publication:?}").into()),
    }

    let edges = snapshot.prepare(
        "SELECT first_value, second_value, claim_id FROM variant_cluster_edges WHERE publication_key = ?1",
    )?.query_map([publication], |row| Ok(Edge {
        first: scalar(row, 0)?, second: scalar(row, 1)?, claim_id: row.get(2)?,
    }))?.collect::<rusqlite::Result<Vec<_>>>()?;
    let separations = snapshot.prepare(
        "SELECT first_value, second_value, review_id FROM variant_cluster_separations WHERE publication_key = ?1",
    )?.query_map([publication], |row| Ok(Separation {
        first: scalar(row, 0)?, second: scalar(row, 1)?, review_id: row.get(2)?,
    }))?.collect::<rusqlite::Result<Vec<_>>>()?;
    snapshot.commit()?;

    match clusters::build(&edges, &separations) {
        Ok(clusters) => {
            let mut output = io::BufWriter::new(io::stdout().lock());
            writeln!(
                output,
                "member_codepoint,cluster_id,representative_codepoint"
            )?;
            for members in clusters {
                let representative = u32::from(members[0]);
                for member in members {
                    writeln!(
                        output,
                        "0x{:04X},c-{representative:04X},0x{representative:04X}",
                        u32::from(member)
                    )?;
                }
            }
            output.flush()?;
            Ok(ExitCode::SUCCESS)
        }
        Err(conflicts) => {
            for conflict in conflicts {
                eprintln!(
                    "{}: pair review {} conflicts with an indirect connection:",
                    publication, conflict.review_id
                );
                for step in conflict.path {
                    eprintln!(
                        "  U+{:04X} -> U+{:04X} via claims {:?}",
                        u32::from(step.from),
                        u32::from(step.to),
                        step.claim_ids
                    );
                }
            }
            Ok(ExitCode::from(2))
        }
    }
}

fn main() -> ExitCode {
    match run() {
        Ok(status) => status,
        Err(error) => {
            eprintln!("cluster-preview: {error}");
            ExitCode::FAILURE
        }
    }
}
