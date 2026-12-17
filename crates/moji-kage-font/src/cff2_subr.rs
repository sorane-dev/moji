use std::collections::HashMap;

use crate::cff::push_t2_int;
use crate::cff2::{Cff2DrawOp, blended_val_est_bytes, encode_cff2_draw_ops};
use crate::cff_subr::{
    MAX_SUBRS_PER_INDEX, SubrResult, bias_sorted_slots, build_sa_lcp, cff_subr_bias, t2_int_len,
};

const MAX_PASSES: usize = 2;
const CALL_SUBR_OP: u8 = 10;
const CALL_GSUBR_OP: u8 = 29;
/// Per CFF2 INDEX overhead per entry (typical 3–4 byte offset; CFF2 subrs have NO `return` op).
const SUBR_ENTRY_OVERHEAD: usize = 4;

#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash)]
enum SubrScope {
    Global,
    Local(u8),
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash)]
enum Cff2VocabSym {
    Draw(Cff2DrawOp),
    Subr(usize),
}

#[derive(Clone, Copy, Debug)]
enum Cff2CsAtom {
    Draw(Cff2DrawOp),
    Subr(usize),
}

#[derive(Clone, Debug)]
struct SubrDef {
    scope: SubrScope,
    body: Vec<Cff2CsAtom>,
    pruned: bool,
}

struct RunSpan {
    glyph_idx: usize,
    run_offset: usize,
    start: usize,
    len: usize,
}

struct Candidate {
    start_sa: usize,
    end_sa: usize,
    len: usize,
    first_pos: usize,
    rough_gain: i64,
}

#[derive(Clone, Copy)]
struct Replacement {
    pos: usize,
    len: usize,
    subr_id: usize,
}

#[inline]
fn cff2_draw_op_est_bytes(op: &Cff2DrawOp) -> u16 {
    let bytes = match *op {
        Cff2DrawOp::MoveTo(dx, dy) => {
            if dx.is_all_zero() && !dy.is_all_zero() {
                1 + blended_val_est_bytes(dy)
            } else if dy.is_all_zero() && !dx.is_all_zero() {
                1 + blended_val_est_bytes(dx)
            } else {
                1 + blended_val_est_bytes(dx) + blended_val_est_bytes(dy)
            }
        }
        Cff2DrawOp::Line(dx, dy) => {
            if dx.is_all_zero() && !dy.is_all_zero() {
                1 + blended_val_est_bytes(dy)
            } else if dy.is_all_zero() && !dx.is_all_zero() {
                1 + blended_val_est_bytes(dx)
            } else {
                1 + blended_val_est_bytes(dx) + blended_val_est_bytes(dy)
            }
        }
        Cff2DrawOp::Curve(args) => {
            1 + args.into_iter().map(blended_val_est_bytes).sum::<usize>()
        }
    };
    bytes.min(usize::from(u16::MAX)) as u16
}

fn encode_cff2_atoms_with_cost(
    atoms: &[Cff2CsAtom],
    call_bytes: &[usize],
    num_regions: usize,
    out_ops: &mut Vec<Cff2DrawOp>,
    out_bytes: &mut Vec<u8>,
) -> usize {
    out_bytes.clear();
    out_ops.clear();
    let mut extra_call_bytes = 0usize;
    for atom in atoms {
        match *atom {
            Cff2CsAtom::Draw(op) => out_ops.push(op),
            Cff2CsAtom::Subr(sid) => {
                if !out_ops.is_empty() {
                    encode_cff2_draw_ops(out_ops, num_regions, out_bytes);
                    out_ops.clear();
                }
                extra_call_bytes += call_bytes[sid];
            }
        }
    }
    if !out_ops.is_empty() {
        encode_cff2_draw_ops(out_ops, num_regions, out_bytes);
        out_ops.clear();
    }
    out_bytes.len() + extra_call_bytes
}

fn encode_cff2_atoms_final(
    atoms: &[Cff2CsAtom],
    slot_map: &[Option<(SubrScope, usize)>],
    global_bias: i32,
    local_biases: &[i32],
    num_regions: usize,
    out_ops: &mut Vec<Cff2DrawOp>,
    out: &mut Vec<u8>,
) {
    out_ops.clear();
    for atom in atoms {
        match *atom {
            Cff2CsAtom::Draw(op) => out_ops.push(op),
            Cff2CsAtom::Subr(sid) => {
                if !out_ops.is_empty() {
                    encode_cff2_draw_ops(out_ops, num_regions, out);
                    out_ops.clear();
                }
                let (scope, slot) = slot_map[sid].expect("surviving subr must have assigned slot");
                match scope {
                    SubrScope::Global => {
                        push_t2_int(out, slot as i32 - global_bias);
                        out.push(CALL_GSUBR_OP);
                    }
                    SubrScope::Local(fd) => {
                        push_t2_int(out, slot as i32 - local_biases[usize::from(fd)]);
                        out.push(CALL_SUBR_OP);
                    }
                }
            }
        }
    }
    if !out_ops.is_empty() {
        encode_cff2_draw_ops(out_ops, num_regions, out);
        out_ops.clear();
    }
}

fn expand_pruned_atoms(
    atoms: &[Cff2CsAtom],
    subrs: &[SubrDef],
    out: &mut Vec<Cff2CsAtom>,
) {
    for atom in atoms {
        match *atom {
            Cff2CsAtom::Draw(op) => out.push(Cff2CsAtom::Draw(op)),
            Cff2CsAtom::Subr(sid) => {
                if subrs[sid].pruned {
                    expand_pruned_atoms(&subrs[sid].body, subrs, out);
                } else {
                    out.push(Cff2CsAtom::Subr(sid));
                }
            }
        }
    }
}

/// Subroutinize CFF2 drawing operations into GlobalSubrs + per-FD LocalSubrs using suffix-array
/// + LCP discovery with fixed-point bias-aware pruning.
///
/// CFF2 subroutines return implicitly at the end of their byte slice (no `return` or `endchar`
/// opcodes may be emitted), and each Subrs INDEX is kept `<= MAX_SUBRS_PER_INDEX` (33,899) for OTS
/// safety.
pub(crate) fn subroutinize_cff2_charstrings(
    glyph_ops: &[Vec<Cff2DrawOp>],
    glyph_fds: &[u8],
    num_fds: usize,
    num_regions: usize,
) -> SubrResult {
    let fd_count = num_fds.max(1);
    if glyph_ops.is_empty() {
        return SubrResult {
            charstrings: Vec::new(),
            global_subrs: Vec::new(),
            local_subrs: vec![Vec::new(); fd_count],
        };
    }

    let mut glyphs: Vec<Vec<Cff2CsAtom>> = glyph_ops
        .iter()
        .map(|ops| ops.iter().copied().map(Cff2CsAtom::Draw).collect())
        .collect();

    let mut subrs: Vec<SubrDef> = Vec::new();
    let mut global_count = 0usize;
    let mut local_counts = vec![0usize; fd_count];

    let is_large = glyph_ops.len() >= 1000;
    let min_rough_gain: i64 = if is_large { 12 } else { 1 };
    let min_net_gain: usize = if is_large { 8 } else { 0 };

    let mut tmp_ops: Vec<Cff2DrawOp> = Vec::new();
    let mut tmp_bytes: Vec<u8> = Vec::new();
    let mut poses: Vec<usize> = Vec::new();
    let mut matched: Vec<usize> = Vec::new();

    for _pass in 0..MAX_PASSES {
        let mut sym_map: HashMap<Cff2VocabSym, u32> = HashMap::new();
        let mut sym_vocab: Vec<Cff2VocabSym> = Vec::new();
        let mut sym_bytes: Vec<u16> = Vec::new();
        let mut sym_freq: Vec<u32> = Vec::new();
        let mut raw_run_ids: Vec<u32> = Vec::new();
        let mut raw_runs: Vec<(usize, usize, usize, u8)> = Vec::new();

        for (g_idx, run) in glyphs.iter().enumerate() {
            if run.len() < 2 {
                continue;
            }
            let fd = glyph_fds.get(g_idx).copied().unwrap_or(0);
            let id_start = raw_run_ids.len();
            for atom in run {
                let sym = match *atom {
                    Cff2CsAtom::Draw(op) => Cff2VocabSym::Draw(op),
                    Cff2CsAtom::Subr(sid) => Cff2VocabSym::Subr(sid),
                };
                let id = *sym_map.entry(sym).or_insert_with(|| {
                    let next_id = sym_vocab.len() as u32;
                    sym_vocab.push(sym);
                    let b = match sym {
                        Cff2VocabSym::Draw(op) => cff2_draw_op_est_bytes(&op),
                        Cff2VocabSym::Subr(_) => 3,
                    };
                    sym_bytes.push(b);
                    sym_freq.push(0);
                    next_id
                });
                sym_freq[id as usize] += 1;
                raw_run_ids.push(id);
            }
            raw_runs.push((g_idx, id_start, run.len(), fd));
        }
        drop(sym_map);

        // Scan 2: singleton splitting across maximal contiguous sub-spans of freq >= 2 tokens.
        let mut tokens: Vec<u32> = Vec::new();
        let mut tok_fd: Vec<u8> = Vec::new();
        let mut byte_prefix: Vec<u32> = vec![0];
        let mut run_spans: Vec<RunSpan> = Vec::new();

        for &(g_idx, id_start, r_len, fd) in &raw_runs {
            let ids = &raw_run_ids[id_start..id_start + r_len];
            let mut cur = 0usize;
            while cur < r_len {
                if sym_freq[ids[cur] as usize] < 2 {
                    cur += 1;
                    continue;
                }
                let sub_start = cur;
                cur += 1;
                while cur < r_len && sym_freq[ids[cur] as usize] >= 2 {
                    cur += 1;
                }
                let sub_len = cur - sub_start;
                if sub_len < 2 {
                    continue;
                }
                let start = tokens.len();
                for &id in &ids[sub_start..cur] {
                    tokens.push(id);
                    tok_fd.push(fd);
                    let prev = *byte_prefix.last().unwrap_or(&0);
                    byte_prefix.push(prev + u32::from(sym_bytes[id as usize]));
                }
                run_spans.push(RunSpan {
                    glyph_idx: g_idx,
                    run_offset: sub_start,
                    start,
                    len: sub_len,
                });
                tokens.push(u32::MAX);
                tok_fd.push(u8::MAX);
                let prev = *byte_prefix.last().unwrap_or(&0);
                byte_prefix.push(prev);
            }
        }
        drop(raw_run_ids);
        drop(raw_runs);
        drop(sym_bytes);
        drop(sym_freq);

        if run_spans.is_empty() || tokens.len() < 4 {
            break;
        }

        let num_sym = sym_vocab.len() as u32;
        let mut sentinel_id = num_sym;
        for span in &run_spans {
            tokens[span.start + span.len] = sentinel_id;
            sentinel_id += 1;
        }
        let max_initial_rank = sentinel_id as usize;
        let n = tokens.len();
        let (sa, lcp) = build_sa_lcp(&tokens, max_initial_rank);

        let mut candidates: Vec<Candidate> = Vec::new();
        let mut stack: Vec<(usize, usize)> = Vec::new();
        for (i, cur_h) in (1..=n).zip(
            lcp.iter()
                .skip(1)
                .copied()
                .map(usize::from)
                .chain(std::iter::once(0)),
        ) {
            let mut left = i - 1;
            while let Some(&(top_left, top_h)) = stack.last() {
                if top_h > cur_h {
                    stack.pop();
                    let occ = i - top_left;
                    let first_pos = sa[top_left] as usize;
                    if occ >= 2 && top_h >= 2 {
                        let est_bytes =
                            i64::from(byte_prefix[first_pos + top_h] - byte_prefix[first_pos]);
                        let rough_call = if is_large {
                            if occ >= 120 {
                                2
                            } else if occ >= 12 {
                                3
                            } else {
                                4
                            }
                        } else {
                            2
                        };
                        let rough_gain = (occ as i64 - 1) * est_bytes
                            - (occ as i64) * rough_call
                            - SUBR_ENTRY_OVERHEAD as i64;
                        if rough_gain >= min_rough_gain {
                            candidates.push(Candidate {
                                start_sa: top_left,
                                end_sa: i,
                                len: top_h,
                                first_pos,
                                rough_gain,
                            });
                        }
                    }
                    left = top_left;
                } else {
                    break;
                }
            }
            if cur_h > 0 && stack.last().is_none_or(|&(_, h)| h < cur_h) {
                stack.push((left, cur_h));
            }
        }
        drop(lcp);

        if candidates.is_empty() {
            break;
        }

        candidates.sort_unstable_by(|a, b| {
            b.rough_gain
                .cmp(&a.rough_gain)
                .then_with(|| b.len.cmp(&a.len))
                .then_with(|| a.first_pos.cmp(&b.first_pos))
        });

        let mut covered = vec![false; n];
        let mut replacements: Vec<Replacement> = Vec::new();
        let pass_call_bytes = vec![3usize; subrs.len()];

        for cand in &candidates {
            if covered[cand.first_pos] || covered[cand.first_pos + cand.len - 1] {
                continue;
            }
            poses.clear();
            poses.extend(sa[cand.start_sa..cand.end_sa].iter().map(|&p| p as usize));
            poses.sort_unstable();

            matched.clear();
            let mut next_free = 0usize;
            for &p in &poses {
                if p < next_free {
                    continue;
                }
                if covered[p]
                    || covered[p + cand.len - 1]
                    || covered[p..p + cand.len].iter().any(|&c| c)
                {
                    continue;
                }
                matched.push(p);
                next_free = p + cand.len;
            }

            let occ = matched.len();
            if occ < 2 {
                continue;
            }

            let slice = &tokens[cand.first_pos..cand.first_pos + cand.len];
            let mut has_local_call = false;
            let mut body_atoms = Vec::with_capacity(slice.len());
            for &tid in slice {
                match sym_vocab[tid as usize] {
                    Cff2VocabSym::Draw(op) => body_atoms.push(Cff2CsAtom::Draw(op)),
                    Cff2VocabSym::Subr(sid) => {
                        if subrs[sid].scope != SubrScope::Global {
                            has_local_call = true;
                        }
                        body_atoms.push(Cff2CsAtom::Subr(sid));
                    }
                }
            }

            let first_fd = tok_fd[matched[0]];
            let same_fd = matched.iter().all(|&p| tok_fd[p] == first_fd);
            let scope = if same_fd
                && usize::from(first_fd) < fd_count
                && local_counts[usize::from(first_fd)] < MAX_SUBRS_PER_INDEX
            {
                SubrScope::Local(first_fd)
            } else if !has_local_call && global_count < MAX_SUBRS_PER_INDEX {
                SubrScope::Global
            } else {
                continue;
            };

            let inner_bytes = encode_cff2_atoms_with_cost(
                &body_atoms,
                &pass_call_bytes,
                num_regions,
                &mut tmp_ops,
                &mut tmp_bytes,
            );
            let est_call = if is_large {
                if occ >= 120 {
                    2usize
                } else if occ >= 12 {
                    3usize
                } else {
                    4usize
                }
            } else {
                2usize
            };
            let split_margin = if matches!(
                body_atoms.first(),
                Some(Cff2CsAtom::Draw(Cff2DrawOp::MoveTo(..)))
            ) {
                0usize
            } else {
                occ
            };
            if occ * inner_bytes
                <= inner_bytes + SUBR_ENTRY_OVERHEAD + occ * est_call + split_margin + min_net_gain
            {
                continue;
            }

            let subr_id = subrs.len();
            subrs.push(SubrDef {
                scope,
                body: body_atoms,
                pruned: false,
            });
            match scope {
                SubrScope::Global => global_count += 1,
                SubrScope::Local(fd) => local_counts[usize::from(fd)] += 1,
            }

            for &p in &matched {
                covered[p..p + cand.len].fill(true);
                replacements.push(Replacement {
                    pos: p,
                    len: cand.len,
                    subr_id,
                });
            }
        }

        if replacements.is_empty() {
            break;
        }

        replacements.sort_unstable_by_key(|r| r.pos);
        let mut rep_idx = 0usize;
        let mut rs_idx = 0usize;
        while rs_idx < run_spans.len() {
            let g_idx = run_spans[rs_idx].glyph_idx;
            let group_start = rs_idx;
            while rs_idx < run_spans.len() && run_spans[rs_idx].glyph_idx == g_idx {
                rs_idx += 1;
            }
            let group = &run_spans[group_start..rs_idx];
            let group_tok_start = group[0].start;
            let last_span = &group[group.len() - 1];
            let group_tok_end = last_span.start + last_span.len;
            while rep_idx < replacements.len() && replacements[rep_idx].pos < group_tok_start {
                rep_idx += 1;
            }
            if rep_idx >= replacements.len() || replacements[rep_idx].pos >= group_tok_end {
                continue;
            }

            let old_run = &glyphs[g_idx];
            let mut new_run = Vec::with_capacity(old_run.len());
            let mut orig_idx = 0usize;
            for span in group {
                if orig_idx < span.run_offset {
                    new_run.extend_from_slice(&old_run[orig_idx..span.run_offset]);
                }
                let span_end = span.start + span.len;
                let mut p = span.start;
                while p < span_end {
                    if rep_idx < replacements.len() && replacements[rep_idx].pos == p {
                        let rep = replacements[rep_idx];
                        new_run.push(Cff2CsAtom::Subr(rep.subr_id));
                        p += rep.len;
                        rep_idx += 1;
                    } else {
                        new_run.push(old_run[span.run_offset + (p - span.start)]);
                        p += 1;
                    }
                }
                orig_idx = span.run_offset + span.len;
            }
            if orig_idx < old_run.len() {
                new_run.extend_from_slice(&old_run[orig_idx..]);
            }
            glyphs[g_idx] = new_run;
        }
    }

    // Fixed-point bias-aware pruning: inline any subroutine whose realized byte savings <= 0.
    for _prune_round in 0..4 {
        if subrs.iter().all(|s| s.pruned) {
            break;
        }
        let mut refs = vec![0usize; subrs.len()];
        for run in &glyphs {
            for atom in run {
                if let Cff2CsAtom::Subr(sid) = *atom {
                    refs[sid] += 1;
                }
            }
        }
        for subr in &subrs {
            if subr.pruned {
                continue;
            }
            for atom in &subr.body {
                if let Cff2CsAtom::Subr(sid) = *atom {
                    refs[sid] += 1;
                }
            }
        }

        let mut call_bytes = vec![3usize; subrs.len()];
        let mut global_ids: Vec<usize> = Vec::new();
        let mut local_ids: Vec<Vec<usize>> = vec![Vec::new(); fd_count];
        for (sid, subr) in subrs.iter().enumerate() {
            if subr.pruned {
                continue;
            }
            match subr.scope {
                SubrScope::Global => global_ids.push(sid),
                SubrScope::Local(fd) => local_ids[usize::from(fd)].push(sid),
            }
        }

        global_ids.sort_unstable_by(|&a, &b| refs[b].cmp(&refs[a]).then_with(|| a.cmp(&b)));
        let g_bias = cff_subr_bias(global_ids.len());
        let g_slots = bias_sorted_slots(global_ids.len());
        for (&sid, &slot) in global_ids.iter().zip(&g_slots) {
            call_bytes[sid] = 1 + t2_int_len(slot as i32 - g_bias);
        }

        for fd_list in &mut local_ids {
            fd_list.sort_unstable_by(|&a, &b| refs[b].cmp(&refs[a]).then_with(|| a.cmp(&b)));
            let l_bias = cff_subr_bias(fd_list.len());
            let l_slots = bias_sorted_slots(fd_list.len());
            for (&sid, &slot) in fd_list.iter().zip(&l_slots) {
                call_bytes[sid] = 1 + t2_int_len(slot as i32 - l_bias);
            }
        }

        let mut any_pruned = false;
        for (sid, subr) in subrs.iter_mut().enumerate() {
            if subr.pruned {
                continue;
            }
            let r = refs[sid];
            if r <= 1 {
                subr.pruned = true;
                any_pruned = true;
                continue;
            }
            let inner_bytes = encode_cff2_atoms_with_cost(
                &subr.body,
                &call_bytes,
                num_regions,
                &mut tmp_ops,
                &mut tmp_bytes,
            );
            let split_pen = if is_large
                && !matches!(
                    subr.body.first(),
                    Some(Cff2CsAtom::Draw(Cff2DrawOp::MoveTo(..)))
                ) {
                r
            } else {
                0
            };
            if r * inner_bytes
                <= inner_bytes + SUBR_ENTRY_OVERHEAD + r * call_bytes[sid] + split_pen
            {
                subr.pruned = true;
                any_pruned = true;
            }
        }

        if !any_pruned {
            break;
        }

        let snapshot = subrs.clone();
        for subr in &mut subrs {
            if subr.pruned
                || !subr
                    .body
                    .iter()
                    .any(|a| matches!(a, Cff2CsAtom::Subr(id) if snapshot[*id].pruned))
            {
                continue;
            }
            let mut expanded = Vec::with_capacity(subr.body.len());
            expand_pruned_atoms(&subr.body, &snapshot, &mut expanded);
            subr.body = expanded;
        }
        for run in &mut glyphs {
            if run
                .iter()
                .any(|a| matches!(a, Cff2CsAtom::Subr(id) if snapshot[*id].pruned))
            {
                let mut expanded = Vec::with_capacity(run.len());
                expand_pruned_atoms(run, &snapshot, &mut expanded);
                *run = expanded;
            }
        }
    }

    // Final slot assignment centered around CFF bias.
    let mut final_refs = vec![0usize; subrs.len()];
    for run in &glyphs {
        for atom in run {
            if let Cff2CsAtom::Subr(sid) = *atom {
                final_refs[sid] += 1;
            }
        }
    }
    for subr in &subrs {
        if subr.pruned {
            continue;
        }
        for atom in &subr.body {
            if let Cff2CsAtom::Subr(sid) = *atom {
                final_refs[sid] += 1;
            }
        }
    }

    let mut global_ids: Vec<usize> = Vec::new();
    let mut local_ids: Vec<Vec<usize>> = vec![Vec::new(); fd_count];
    for (sid, subr) in subrs.iter().enumerate() {
        if subr.pruned {
            continue;
        }
        match subr.scope {
            SubrScope::Global => global_ids.push(sid),
            SubrScope::Local(fd) => local_ids[usize::from(fd)].push(sid),
        }
    }

    global_ids.sort_unstable_by(|&a, &b| final_refs[b].cmp(&final_refs[a]).then_with(|| a.cmp(&b)));
    let global_bias = cff_subr_bias(global_ids.len());
    let g_slots = bias_sorted_slots(global_ids.len());
    let mut slot_map: Vec<Option<(SubrScope, usize)>> = vec![None; subrs.len()];
    for (&sid, &slot) in global_ids.iter().zip(&g_slots) {
        slot_map[sid] = Some((SubrScope::Global, slot));
    }

    let mut local_biases = vec![107i32; fd_count];
    for (fd, fd_list) in local_ids.iter_mut().enumerate() {
        fd_list.sort_unstable_by(|&a, &b| final_refs[b].cmp(&final_refs[a]).then_with(|| a.cmp(&b)));
        local_biases[fd] = cff_subr_bias(fd_list.len());
        let l_slots = bias_sorted_slots(fd_list.len());
        for (&sid, &slot) in fd_list.iter().zip(&l_slots) {
            slot_map[sid] = Some((SubrScope::Local(fd as u8), slot));
        }
    }

    let mut global_subrs = vec![Vec::new(); global_ids.len()];
    for &sid in &global_ids {
        let (_, slot) = slot_map[sid].unwrap();
        let mut buf = Vec::with_capacity(64);
        encode_cff2_atoms_final(
            &subrs[sid].body,
            &slot_map,
            global_bias,
            &local_biases,
            num_regions,
            &mut tmp_ops,
            &mut buf,
        );
        // CFF2 subroutines return implicitly at slice end (NEVER emit `return` op 11).
        global_subrs[slot] = buf;
    }

    let mut local_subrs = vec![Vec::new(); fd_count];
    for (fd, fd_list) in local_ids.iter().enumerate() {
        local_subrs[fd].resize_with(fd_list.len(), Vec::new);
        for &sid in fd_list {
            let (_, slot) = slot_map[sid].unwrap();
            let mut buf = Vec::with_capacity(64);
            encode_cff2_atoms_final(
                &subrs[sid].body,
                &slot_map,
                global_bias,
                &local_biases,
                num_regions,
                &mut tmp_ops,
                &mut buf,
            );
            // CFF2 subroutines return implicitly at slice end (NEVER emit `return` op 11).
            local_subrs[fd][slot] = buf;
        }
    }

    let mut charstrings = Vec::with_capacity(glyphs.len());
    for run in &glyphs {
        let mut cs = Vec::with_capacity(96);
        encode_cff2_atoms_final(
            run,
            &slot_map,
            global_bias,
            &local_biases,
            num_regions,
            &mut tmp_ops,
            &mut cs,
        );
        charstrings.push(cs);
    }

    SubrResult {
        charstrings,
        global_subrs,
        local_subrs,
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::cff2::BlendedVal;

    fn bval(base: i16, d0: i16, d1: i16, d2: i16) -> BlendedVal {
        BlendedVal {
            base,
            deltas: [d0, d1, d2, 0],
            num_regions: 3,
        }
    }

    #[test]
    fn cff2_subroutinizer_routes_global_and_local_without_return_opcode() {
        let common_stroke = [
            Cff2DrawOp::Line(bval(120, -10, 10, 20), bval(0, 0, 0, 0)),
            Cff2DrawOp::Curve([
                bval(30, -2, 2, 5),
                bval(15, -1, 1, 3),
                bval(20, -1, 1, 4),
                bval(40, -3, 3, 6),
                bval(-10, 1, -1, -2),
                bval(60, -4, 4, 8),
            ]),
            Cff2DrawOp::Line(bval(0, 0, 0, 0), bval(420, 0, 0, 0)),
            Cff2DrawOp::Line(bval(-140, 12, -12, -24), bval(0, 0, 0, 0)),
        ];
        let ideograph_only = [
            Cff2DrawOp::Line(bval(400, 0, 0, 0), bval(0, 0, 0, 0)),
            Cff2DrawOp::Line(bval(0, 0, 0, 0), bval(85, -8, 8, 16)),
            Cff2DrawOp::Line(bval(-400, 0, 0, 0), bval(0, 0, 0, 0)),
            Cff2DrawOp::Line(bval(0, 0, 0, 0), bval(-85, 8, -8, -16)),
        ];

        let mut glyphs = Vec::new();
        let mut fds = Vec::new();

        for k in 0..4i16 {
            let mut ops = vec![Cff2DrawOp::MoveTo(
                bval(50 + k * 7, -1, 1, 2),
                bval(10, 0, 0, 0),
            )];
            if k % 2 == 0 {
                ops.extend_from_slice(&common_stroke);
                ops.push(Cff2DrawOp::MoveTo(bval(150 + k * 11, 0, 0, 0), bval(120, 0, 0, 0)));
                ops.extend_from_slice(&ideograph_only);
            } else {
                ops.extend_from_slice(&ideograph_only);
                ops.push(Cff2DrawOp::MoveTo(bval(90 + k * 13, 0, 0, 0), bval(80, 0, 0, 0)));
                ops.extend_from_slice(&common_stroke);
            }
            glyphs.push(ops);
            fds.push(0u8);
        }

        for k in 0..2i16 {
            let mut ops = vec![
                Cff2DrawOp::MoveTo(bval(40 + k * 5, 0, 0, 0), bval(20, 0, 0, 0)),
                Cff2DrawOp::Line(bval(15 + k * 9, 0, 0, 0), bval(5, 0, 0, 0)),
            ];
            ops.extend_from_slice(&common_stroke);
            glyphs.push(ops);
            fds.push(1u8);
        }

        let unsubr_bytes: usize = glyphs
            .iter()
            .map(|ops| {
                let mut out = Vec::new();
                encode_cff2_draw_ops(ops, 3, &mut out);
                out.len()
            })
            .sum();

        let res = subroutinize_cff2_charstrings(&glyphs, &fds, 2, 3);
        assert_eq!(res.charstrings.len(), 6);
        assert!(
            !res.global_subrs.is_empty(),
            "cross-FD stroke should promote to GlobalSubrs"
        );
        assert!(
            !res.local_subrs[0].is_empty(),
            "FD-0-only pattern should promote to LocalSubrs[0]"
        );

        let subr_bytes: usize = res
            .charstrings
            .iter()
            .map(Vec::len)
            .chain(res.global_subrs.iter().map(Vec::len))
            .chain(res.local_subrs.iter().flatten().map(Vec::len))
            .sum();
        assert!(
            subr_bytes < unsubr_bytes,
            "expected subroutinized CFF2 bytes ({subr_bytes}) < unsubroutinized ({unsubr_bytes})"
        );
    }
}
