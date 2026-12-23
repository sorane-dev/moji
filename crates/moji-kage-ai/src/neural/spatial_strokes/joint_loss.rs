//! Relative-position supervision for joints already present in teacher KAGE.
use super::{ANCHORS, SpatialToken};
use burn::prelude::*;
use moji_kage_format::doc::Point;

#[derive(Clone, Copy)]
pub(super) struct Joint {
    endpoint: usize,
    endpoint_point: usize,
    neighbor: usize,
    along: f32,
    delta: [f32; 2],
}

pub(super) fn teacher_joints(strokes: &[SpatialToken]) -> Vec<Joint> {
    let mut joints = Vec::new();
    for (i, stroke) in strokes.iter().enumerate() {
        for index in [0, stroke.points.len() - 1] {
            let p = stroke.points[index];
            let nearest = strokes
                .iter()
                .enumerate()
                .filter(|(j, target)| *j != i && target.kind == 0)
                .filter_map(|(j, target)| {
                    let [a, b] = target.points.as_slice() else {
                        return None;
                    };
                    let direction = (b.x - a.x, b.y - a.y);
                    let length = direction.0 * direction.0 + direction.1 * direction.1;
                    if length <= 1. {
                        return None;
                    }
                    let along = (((p.x - a.x) * direction.0 + (p.y - a.y) * direction.1) / length)
                        .clamp(0., 1.);
                    let q = a.lerp(*b, along);
                    Some((p.dist(q), j, along, q))
                })
                .min_by(|a, b| a.0.total_cmp(&b.0));
            if let Some((distance, j, along, Point { x, y })) = nearest
                && distance <= 3.
            {
                joints.push(Joint {
                    endpoint: i,
                    endpoint_point: index,
                    neighbor: j,
                    along,
                    delta: [(p.x - x) / 200., (p.y - y) / 200.],
                });
            }
        }
    }
    joints
}

pub(super) fn loss(
    coordinates: Tensor<3>,
    relations: &[&[Joint]],
    slots: &[Vec<Option<usize>>],
    device: &Device,
) -> Option<Tensor<1>> {
    let mut endpoint = Vec::new();
    let mut start = Vec::new();
    let mut end = Vec::new();
    let mut along = Vec::new();
    let mut delta = Vec::new();
    for (relations, slots) in relations.iter().zip(slots) {
        for joint in *relations {
            let (Some(a), Some(b)) = (slots[joint.endpoint], slots[joint.neighbor]) else {
                continue;
            };
            endpoint.push((a * 4 + joint.endpoint_point) as i64);
            start.push((b * 4) as i64);
            end.push((b * 4 + 1) as i64);
            along.push(joint.along);
            delta.extend_from_slice(&joint.delta);
        }
    }
    if endpoint.is_empty() {
        return None;
    }
    let flat = coordinates.reshape([slots.len() * ANCHORS * 4, 2]);
    let select = |indices: &[i64]| {
        flat.clone()
            .select(0, Tensor::<1, Int>::from_ints(indices, device))
    };
    let endpoint = select(&endpoint);
    let start = select(&start);
    let end = select(&end);
    let n = along.len();
    let along = Tensor::<1>::from_floats(along.as_slice(), device).reshape([n, 1]);
    let delta = Tensor::<1>::from_floats(delta.as_slice(), device).reshape([n, 2]);
    let neighbor = start.clone() + (end - start) * along;
    Some((endpoint - neighbor - delta).abs().mean())
}
