use crate::types::{EndpointCode, Point2, Stroke, TransformKind};

fn parse_i32(s: &str) -> Option<i32> {
    s.trim().parse::<i32>().ok()
}

fn parse_f64(s: &str) -> Option<f64> {
    let v = s.trim().parse::<f64>().ok()?;
    v.is_finite().then_some(v)
}

/// Parse a KAGE glyph definition string (`$`-delimited stroke lines, `:`-delimited fields).
///
/// Empty segments, no-op control lines (`0:-1:-1:...`, `0:0:...`), and malformed entries
/// are skipped gracefully without panicking.
pub fn parse_kage(input: &str) -> Vec<Stroke> {
    let mut strokes = Vec::new();
    for raw_seg in input.split('$') {
        let seg = raw_seg.trim();
        if seg.is_empty() {
            continue;
        }
        let cols: Vec<&str> = seg.split(':').collect();
        let Some(raw_type) = parse_i32(cols[0]) else {
            continue;
        };

        if raw_type == 99 {
            if cols.len() < 8 {
                continue;
            }
            let (Some(sx), Some(sy), Some(x1), Some(y1), Some(x2), Some(y2)) = (
                parse_f64(cols[1]),
                parse_f64(cols[2]),
                parse_f64(cols[3]),
                parse_f64(cols[4]),
                parse_f64(cols[5]),
                parse_f64(cols[6]),
            ) else {
                continue;
            };
            let name = cols[7].trim().to_string();
            if name.is_empty() {
                continue;
            }
            let opt = cols.get(8).and_then(|s| parse_f64(s)).unwrap_or(0.0);
            let sx2 = cols.get(9).and_then(|s| parse_f64(s)).unwrap_or(0.0);
            let sy2 = cols.get(10).and_then(|s| parse_f64(s)).unwrap_or(0.0);
            strokes.push(Stroke::ComponentRef {
                sx,
                sy,
                x1,
                y1,
                x2,
                y2,
                name,
                sx2,
                sy2,
                opt,
            });
            continue;
        }

        if raw_type == 0 {
            if cols.len() < 7 {
                continue;
            }
            let (Some(op), Some(arg)) = (parse_i32(cols[1]), parse_i32(cols[2])) else {
                continue;
            };
            if op == 96 || op == 94 {
                let cutout = op == 94;
                let (Some(x1), Some(y1), Some(x2), Some(y2)) = (
                    parse_f64(cols[3]),
                    parse_f64(cols[4]),
                    parse_f64(cols[5]),
                    parse_f64(cols[6]),
                ) else {
                    continue;
                };
                match arg {
                    0 => strokes.push(Stroke::FillShape {
                        kind: crate::types::FillShapeKind::Rect,
                        points: vec![Point2::new(x1, y1), Point2::new(x2, y2)],
                        cutout,
                    }),
                    1 => strokes.push(Stroke::FillShape {
                        kind: crate::types::FillShapeKind::Ellipse,
                        points: vec![Point2::new(x1, y1), Point2::new(x2, y2)],
                        cutout,
                    }),
                    2 => {
                        if cols.len() < 9 {
                            continue;
                        }
                        let mut points = vec![Point2::new(x1, y1), Point2::new(x2, y2)];
                        let mut valid = true;
                        for pair in cols[7..].as_chunks::<2>().0 {
                            if let (Some(px), Some(py)) = (parse_f64(pair[0]), parse_f64(pair[1])) {
                                points.push(Point2::new(px, py));
                            } else {
                                valid = false;
                                break;
                            }
                        }
                        if valid && points.len() >= 3 {
                            strokes.push(Stroke::FillShape {
                                kind: crate::types::FillShapeKind::Polygon,
                                points,
                                cutout,
                            });
                        }
                    }
                    _ => {}
                }
                continue;
            }
            let (Some(x1), Some(y1), Some(x2), Some(y2)) = (
                parse_f64(cols[3]),
                parse_f64(cols[4]),
                parse_f64(cols[5]),
                parse_f64(cols[6]),
            ) else {
                continue;
            };
            let kind = match (op, arg) {
                (99, 1) => Some(TransformKind::Rotate90),
                (99, 2) => Some(TransformKind::Rotate180),
                (99, 3) => Some(TransformKind::Rotate270),
                (98, _) => Some(TransformKind::FlipHorizontal),
                (97, _) => Some(TransformKind::FlipVertical),
                _ => None,
            };
            if let Some(kind) = kind {
                strokes.push(Stroke::Transform {
                    kind,
                    x1,
                    y1,
                    x2,
                    y2,
                });
            }
            continue;
        }

        if raw_type < 0 {
            continue;
        }

        let base_type = raw_type % 100;
        let modifier = raw_type / 100;

        match base_type {
            1 => {
                if cols.len() < 7 {
                    continue;
                }
                let (Some(a2), Some(a3), Some(x1), Some(y1), Some(x2), Some(y2)) = (
                    parse_i32(cols[1]),
                    parse_i32(cols[2]),
                    parse_f64(cols[3]),
                    parse_f64(cols[4]),
                    parse_f64(cols[5]),
                    parse_f64(cols[6]),
                ) else {
                    continue;
                };
                strokes.push(Stroke::Straight {
                    modifier,
                    head: EndpointCode::from_raw(a2),
                    tail: EndpointCode::from_raw(a3),
                    p1: Point2::new(x1, y1),
                    p2: Point2::new(x2, y2),
                });
            }
            2..=4 => {
                if cols.len() < 9 {
                    continue;
                }
                let (
                    Some(a2),
                    Some(a3),
                    Some(x1),
                    Some(y1),
                    Some(x2),
                    Some(y2),
                    Some(x3),
                    Some(y3),
                ) = (
                    parse_i32(cols[1]),
                    parse_i32(cols[2]),
                    parse_f64(cols[3]),
                    parse_f64(cols[4]),
                    parse_f64(cols[5]),
                    parse_f64(cols[6]),
                    parse_f64(cols[7]),
                    parse_f64(cols[8]),
                )
                else {
                    continue;
                };
                let head = EndpointCode::from_raw(a2);
                let tail = EndpointCode::from_raw(a3);
                let p1 = Point2::new(x1, y1);
                let p2 = Point2::new(x2, y2);
                let p3 = Point2::new(x3, y3);
                match base_type {
                    2 => strokes.push(Stroke::QuadCurve {
                        modifier,
                        head,
                        tail,
                        p1,
                        p2,
                        p3,
                    }),
                    3 => strokes.push(Stroke::Bend {
                        modifier,
                        head,
                        tail,
                        p1,
                        p2,
                        p3,
                    }),
                    4 => strokes.push(Stroke::OtsuCurve {
                        modifier,
                        head,
                        tail,
                        p1,
                        p2,
                        p3,
                    }),
                    _ => unreachable!(),
                }
            }
            6 | 7 => {
                if cols.len() < 11 {
                    continue;
                }
                let (
                    Some(a2),
                    Some(a3),
                    Some(x1),
                    Some(y1),
                    Some(x2),
                    Some(y2),
                    Some(x3),
                    Some(y3),
                    Some(x4),
                    Some(y4),
                ) = (
                    parse_i32(cols[1]),
                    parse_i32(cols[2]),
                    parse_f64(cols[3]),
                    parse_f64(cols[4]),
                    parse_f64(cols[5]),
                    parse_f64(cols[6]),
                    parse_f64(cols[7]),
                    parse_f64(cols[8]),
                    parse_f64(cols[9]),
                    parse_f64(cols[10]),
                )
                else {
                    continue;
                };
                let head = EndpointCode::from_raw(a2);
                let tail = EndpointCode::from_raw(a3);
                let p1 = Point2::new(x1, y1);
                let p2 = Point2::new(x2, y2);
                let p3 = Point2::new(x3, y3);
                let p4 = Point2::new(x4, y4);
                match base_type {
                    6 => strokes.push(Stroke::CubicCurve {
                        modifier,
                        head,
                        tail,
                        p1,
                        p2,
                        p3,
                        p4,
                    }),
                    7 => strokes.push(Stroke::VertSweep {
                        modifier,
                        head,
                        tail,
                        p1,
                        p2,
                        p3,
                        p4,
                    }),
                    _ => unreachable!(),
                }
            }
            _ => {}
        }
    }
    strokes
}
