use crate::model::{
    ComponentRef, KageEntry, KageError, KageGlyph, KageStroke, Point, StrokeKind,
    TransformDirective,
};

pub fn parse_kage(input: &str) -> Result<KageGlyph, KageError> {
    let normalized = input.trim();
    if normalized.is_empty() {
        return Ok(KageGlyph::default());
    }
    let mut entries = Vec::new();
    for (idx, raw_line) in normalized.split(['$', '\n']).enumerate() {
        let line = raw_line.trim();
        if line.is_empty() {
            continue;
        }
        entries.push(parse_line(idx, line)?);
    }
    Ok(KageGlyph { entries })
}

pub fn parse_kage_lossy(input: &str) -> (KageGlyph, Vec<String>) {
    let mut entries = Vec::new();
    let mut diagnostics = Vec::new();
    for (idx, raw_line) in input.trim().split(['$', '\n']).enumerate() {
        let line = raw_line.trim();
        if line.is_empty() {
            continue;
        }
        match parse_line(idx, line) {
            Ok(entry) => entries.push(entry),
            Err(err) => diagnostics.push(err.to_string()),
        }
    }
    (KageGlyph { entries }, diagnostics)
}

fn parse_u32(idx: usize, field: &str) -> Result<u32, KageError> {
    if let Ok(v) = field.trim().parse::<u32>() {
        return Ok(v);
    }
    field
        .trim()
        .parse::<f32>()
        .ok()
        .filter(|v| v.is_finite() && *v >= 0.0)
        .map(|v| v.round() as u32)
        .ok_or_else(|| KageError::InvalidNumber {
            index: idx,
            value: field.to_string(),
        })
}

fn parse_i32(idx: usize, field: &str) -> Result<i32, KageError> {
    if let Ok(v) = field.trim().parse::<i32>() {
        return Ok(v);
    }
    field
        .trim()
        .parse::<f32>()
        .ok()
        .filter(|v| v.is_finite())
        .map(|v| v.round() as i32)
        .ok_or_else(|| KageError::InvalidNumber {
            index: idx,
            value: field.to_string(),
        })
}

fn parse_f32(idx: usize, field: &str) -> Result<f32, KageError> {
    field
        .trim()
        .parse::<f32>()
        .ok()
        .filter(|v| v.is_finite())
        .ok_or_else(|| KageError::InvalidNumber {
            index: idx,
            value: field.to_string(),
        })
}

fn parse_line(idx: usize, line: &str) -> Result<KageEntry, KageError> {
    let cols: Vec<&str> = line.split(':').collect();
    if cols.is_empty() {
        return Err(KageError::TooFewFields {
            index: idx,
            expected: 4,
            found: 0,
        });
    }

    let raw_type = cols[0].trim();
    let kind_code = parse_u32(idx, raw_type).map_err(|_| KageError::InvalidStrokeType {
        index: idx,
        raw: raw_type.to_string(),
    })?;

    if kind_code == 0 {
        if cols.len() == 4 {
            let a1_i = parse_i32(idx, cols[1]).unwrap_or(-1);
            let a2 = parse_i32(idx, cols[2]).unwrap_or(-1);
            let x1 = parse_f32(idx, cols[3]).unwrap_or(-1.0);
            return Ok(KageEntry::Transform(TransformDirective {
                a1: a1_i.max(0) as u32,
                a2,
                x1,
                y1: 0.0,
                x2: 200.0,
                y2: 200.0,
                is_marker_only: true,
            }));
        }
        if cols.len() < 7 {
            return Err(KageError::TooFewFields {
                index: idx,
                expected: 7,
                found: cols.len(),
            });
        }
        return Ok(KageEntry::Transform(TransformDirective {
            a1: parse_u32(idx, cols[1])?,
            a2: parse_i32(idx, cols[2])?,
            x1: parse_f32(idx, cols[3])?,
            y1: parse_f32(idx, cols[4])?,
            x2: parse_f32(idx, cols[5])?,
            y2: parse_f32(idx, cols[6])?,
            is_marker_only: false,
        }));
    }

    if kind_code == 99 {
        if cols.len() < 8 {
            return Err(KageError::TooFewFields {
                index: idx,
                expected: 8,
                found: cols.len(),
            });
        }
        let stretch = if cols.len() >= 11 {
            Some([
                parse_f32(idx, cols[8])?,
                parse_f32(idx, cols[9])?,
                parse_f32(idx, cols[10])?,
            ])
        } else {
            None
        };
        return Ok(KageEntry::Component(ComponentRef {
            a1: parse_u32(idx, cols[1])?,
            a2: parse_u32(idx, cols[2])?,
            x1: parse_f32(idx, cols[3])?,
            y1: parse_f32(idx, cols[4])?,
            x2: parse_f32(idx, cols[5])?,
            y2: parse_f32(idx, cols[6])?,
            name: cols[7].trim().to_string(),
            stretch,
        }));
    }

    let Some((kind, narrow)) = StrokeKind::from_raw(kind_code) else {
        return Err(KageError::InvalidStrokeType {
            index: idx,
            raw: raw_type.to_string(),
        });
    };

    let n_pts = kind.point_count();
    let expected = 3 + n_pts * 2;
    if cols.len() < expected {
        return Err(KageError::TooFewFields {
            index: idx,
            expected,
            found: cols.len(),
        });
    }

    let head = parse_u32(idx, cols[1])?;
    let tail = parse_u32(idx, cols[2])?;
    let mut points = Vec::with_capacity(n_pts);
    for p in 0..n_pts {
        let x = parse_f32(idx, cols[3 + p * 2])?;
        let y = parse_f32(idx, cols[4 + p * 2])?;
        points.push(Point::new(x, y));
    }

    Ok(KageEntry::Stroke(KageStroke {
        kind,
        head,
        tail,
        points,
        narrow,
    }))
}
