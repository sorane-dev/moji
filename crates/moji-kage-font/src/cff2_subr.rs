use std::collections::HashMap;

use crate::cff::push_t2_int;
use crate::cff2::{BlendedVal, Cff2DrawOp, blended_val_est_bytes, encode_cff2_draw_ops};
use crate::cff_subr::{
    FD_GLOBAL, MAX_CALL_DEPTH, MAX_SUBR_LEN, MAX_SUBRS_PER_INDEX, SubrResult, bias_sorted_slots,
    build_sa_lcp, cff_subr_bias, t2_int_len,
};

const MAX_PASSES: usize = 4;
const PRUNE_ROUNDS: usize = 6;
const CALL_SUBR_OP: u8 = 10;
const CALL_GSUBR_OP: u8 = 29;
const VSINDEX_OP: u8 = 15;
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
    vsindex: u8,
    body: Vec<Cff2CsAtom>,
    pruned: bool,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum RunHost {
    Glyph(usize),
    Subr(usize),
}

struct RunSpan {
    host: RunHost,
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
fn blend_overhead(vals: &[BlendedVal]) -> usize {
    if vals.iter().any(BlendedVal::has_deltas) {
        2
    } else {
        0
    }
}

#[inline]
fn cff2_draw_op_est_bytes(op: &Cff2DrawOp) -> u16 {
    let bytes = match *op {
        Cff2DrawOp::MoveTo(dx, dy) => {
            if dx.is_all_zero() && !dy.is_all_zero() {
                1 + blended_val_est_bytes(dy) + blend_overhead(&[dy])
            } else if dy.is_all_zero() && !dx.is_all_zero() {
                1 + blended_val_est_bytes(dx) + blend_overhead(&[dx])
            } else {
                1 + blended_val_est_bytes(dx)
                    + blended_val_est_bytes(dy)
                    + blend_overhead(&[dx, dy])
            }
        }
        Cff2DrawOp::Line(dx, dy) => {
            if dx.is_all_zero() && !dy.is_all_zero() {
                1 + blended_val_est_bytes(dy) + blend_overhead(&[dy])
            } else if dy.is_all_zero() && !dx.is_all_zero() {
                1 + blended_val_est_bytes(dx) + blend_overhead(&[dx])
            } else {
                1 + blended_val_est_bytes(dx)
                    + blended_val_est_bytes(dy)
                    + blend_overhead(&[dx, dy])
            }
        }
        Cff2DrawOp::Curve(args) => {
            1 + args.into_iter().map(blended_val_est_bytes).sum::<usize>() + blend_overhead(&args)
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

fn compute_cff2_subr_depths(glyphs: &[Vec<Cff2CsAtom>], subrs: &[SubrDef]) -> (Vec<u8>, Vec<u8>) {
    let m = subrs.len();
    let mut down = vec![0u8; m];
    for (sid, s) in subrs.iter().enumerate() {
        if !s.pruned {
            down[sid] = 1;
        }
    }
    for _ in 0..m {
        let mut changed = false;
        for (sid, s) in subrs.iter().enumerate() {
            if s.pruned {
                continue;
            }
            let mut d = 1u8;
            for atom in &s.body {
                if let Cff2CsAtom::Subr(child) = *atom
                    && !subrs[child].pruned
                {
                    d = d.max(down[child].saturating_add(1));
                }
            }
            if d != down[sid] {
                down[sid] = d;
                changed = true;
            }
        }
        if !changed {
            break;
        }
    }

    let mut active = vec![false; m];
    for run in glyphs {
        for atom in run {
            if let Cff2CsAtom::Subr(sid) = *atom
                && !subrs[sid].pruned
            {
                active[sid] = true;
            }
        }
    }
    let mut up = vec![0u8; m];
    for _ in 0..m {
        let mut changed = false;
        for (parent, s) in subrs.iter().enumerate() {
            if s.pruned || !active[parent] {
                continue;
            }
            let next_up = up[parent].saturating_add(1);
            for atom in &s.body {
                if let Cff2CsAtom::Subr(child) = *atom
                    && !subrs[child].pruned
                    && (!active[child] || next_up > up[child])
                {
                    active[child] = true;
                    up[child] = next_up;
                    changed = true;
                }
            }
        }
        if !changed {
            break;
        }
    }
    (down, up)
}

fn inline_pruned_subrs(glyphs: &mut [Vec<Cff2CsAtom>], subrs: &mut [SubrDef]) {
    let snapshot = subrs.to_vec();
    for subr in subrs.iter_mut() {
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
    for run in glyphs.iter_mut() {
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

fn enforce_cff2_max_call_depth(
    glyphs: &mut [Vec<Cff2CsAtom>],
    subrs: &mut [SubrDef],
    old_subr_count: usize,
    max_depth: u8,
) {
    for _ in 0..4 {
        let (down, up) = compute_cff2_subr_depths(glyphs, subrs);
        let mut any_pruned = false;
        for (sid, subr) in subrs.iter_mut().enumerate().skip(old_subr_count) {
            if !subr.pruned && up[sid].saturating_add(down[sid]) > max_depth {
                subr.pruned = true;
                any_pruned = true;
            }
        }
        if !any_pruned {
            for (sid, subr) in subrs.iter_mut().enumerate() {
                if !subr.pruned && up[sid].saturating_add(down[sid]) > max_depth {
                    subr.pruned = true;
                    any_pruned = true;
                }
            }
        }
        if !any_pruned {
            break;
        }
        inline_pruned_subrs(glyphs, subrs);
    }
}

fn recount_scopes(subrs: &[SubrDef], local_counts: &mut [usize]) -> usize {
    let mut global_count = 0usize;
    local_counts.fill(0);
    for s in subrs {
        if s.pruned {
            continue;
        }
        match s.scope {
            SubrScope::Global => global_count += 1,
            SubrScope::Local(fd) => local_counts[usize::from(fd)] += 1,
        }
    }
    global_count
}

/// Subroutinize CFF2 drawing operations into nested `vsindex`-scoped GlobalSubrs + per-FD
/// LocalSubrs using 4-pass suffix-array + LCP discovery and 6-round fixed-point bias-aware pruning.
///
/// CFF2 subroutines return implicitly at the end of their byte slice (no `return`, `endchar`, or
/// `vsindex` opcodes may be emitted inside subrs), and each Subrs INDEX is kept
/// `<= MAX_SUBRS_PER_INDEX` (33,899) for OTS safety.
pub(crate) fn subroutinize_cff2_charstrings(
    glyph_ops: &[Vec<Cff2DrawOp>],
    glyph_fds: &[u8],
    glyph_vsindex: &[u8],
    vs_num_regions: &[usize],
    num_fds: usize,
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
    let subr_call_est: u16 = if is_large { 3 } else { 2 };

    let mut sym_map: HashMap<Cff2VocabSym, u32> = HashMap::new();
    let mut sym_vocab: Vec<Cff2VocabSym> = Vec::new();
    let mut sym_bytes: Vec<u16> = Vec::new();
    let mut sym_freq: Vec<u32> = Vec::new();
    let mut raw_run_ids: Vec<u32> = Vec::new();
    let mut raw_runs: Vec<(RunHost, usize, usize, u8, u8, u8, u8)> = Vec::new();
    let mut tokens: Vec<u32> = Vec::new();
    let mut tok_fd: Vec<u8> = Vec::new();
    let mut tok_vs: Vec<u8> = Vec::new();
    let mut tok_host_up: Vec<u8> = Vec::new();
    let mut tok_max_len: Vec<u8> = Vec::new();
    let mut byte_prefix: Vec<u32> = Vec::new();
    let mut run_spans: Vec<RunSpan> = Vec::new();

    let mut tmp_ops: Vec<Cff2DrawOp> = Vec::new();
    let mut tmp_bytes: Vec<u8> = Vec::new();
    let mut poses: Vec<usize> = Vec::new();
    let mut matched: Vec<usize> = Vec::new();

    for _pass in 0..MAX_PASSES {
        let (down_depth, up_depth) = compute_cff2_subr_depths(&glyphs, &subrs);
        let old_subr_count = subrs.len();

        sym_map.clear();
        sym_vocab.clear();
        sym_bytes.clear();
        sym_freq.clear();
        raw_run_ids.clear();
        raw_runs.clear();
        tokens.clear();
        tok_fd.clear();
        tok_vs.clear();
        tok_host_up.clear();
        tok_max_len.clear();
        byte_prefix.clear();
        byte_prefix.push(0);
        run_spans.clear();

        // Scan 1: assign symbol IDs and frequencies across glyph runs AND surviving subrs.
        for (g_idx, run) in glyphs.iter().enumerate() {
            if run.len() < 2 {
                continue;
            }
            let fd = glyph_fds.get(g_idx).copied().unwrap_or(0);
            let vs = glyph_vsindex.get(g_idx).copied().unwrap_or(0);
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
                        Cff2VocabSym::Subr(_) => subr_call_est,
                    };
                    sym_bytes.push(b);
                    sym_freq.push(0);
                    next_id
                });
                sym_freq[id as usize] += 1;
                raw_run_ids.push(id);
            }
            raw_runs.push((
                RunHost::Glyph(g_idx),
                id_start,
                run.len(),
                fd,
                vs,
                0,
                MAX_SUBR_LEN as u8,
            ));
        }

        for (sid, subr) in subrs.iter().enumerate() {
            if subr.pruned || subr.body.len() < 2 {
                continue;
            }
            let host_up = 1u8.saturating_add(up_depth[sid]);
            if host_up >= MAX_CALL_DEPTH {
                continue;
            }
            let fd = match subr.scope {
                SubrScope::Local(f) => f,
                SubrScope::Global => FD_GLOBAL,
            };
            let max_match_len = (subr.body.len() - 1).min(MAX_SUBR_LEN) as u8;
            let id_start = raw_run_ids.len();
            for atom in &subr.body {
                let sym = match *atom {
                    Cff2CsAtom::Draw(op) => Cff2VocabSym::Draw(op),
                    Cff2CsAtom::Subr(cid) => Cff2VocabSym::Subr(cid),
                };
                let id = *sym_map.entry(sym).or_insert_with(|| {
                    let next_id = sym_vocab.len() as u32;
                    sym_vocab.push(sym);
                    let b = match sym {
                        Cff2VocabSym::Draw(op) => cff2_draw_op_est_bytes(&op),
                        Cff2VocabSym::Subr(_) => subr_call_est,
                    };
                    sym_bytes.push(b);
                    sym_freq.push(0);
                    next_id
                });
                sym_freq[id as usize] += 1;
                raw_run_ids.push(id);
            }
            raw_runs.push((
                RunHost::Subr(sid),
                id_start,
                subr.body.len(),
                fd,
                subr.vsindex,
                host_up,
                max_match_len,
            ));
        }

        // Scan 2: singleton splitting across maximal contiguous sub-spans of freq >= 2 tokens.
        for &(host, id_start, r_len, fd, vs, host_up, max_match_len) in &raw_runs {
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
                    tok_vs.push(vs);
                    tok_host_up.push(host_up);
                    tok_max_len.push(max_match_len);
                    let prev = *byte_prefix.last().unwrap_or(&0);
                    byte_prefix.push(prev + u32::from(sym_bytes[id as usize]));
                }
                run_spans.push(RunSpan {
                    host,
                    run_offset: sub_start,
                    start,
                    len: sub_len,
                });
                tokens.push(u32::MAX);
                tok_fd.push(u8::MAX);
                tok_vs.push(u8::MAX);
                tok_host_up.push(u8::MAX);
                tok_max_len.push(0);
                let prev = *byte_prefix.last().unwrap_or(&0);
                byte_prefix.push(prev);
            }
        }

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
        let pass_call_bytes = vec![usize::from(subr_call_est); subrs.len()];

        for cand in &candidates {
            if covered[cand.first_pos] || covered[cand.first_pos + cand.len - 1] {
                continue;
            }
            let cand_vs = tok_vs[cand.first_pos];
            if cand_vs == u8::MAX {
                continue;
            }
            let slice = &tokens[cand.first_pos..cand.first_pos + cand.len];
            let mut cand_down = 1u8;
            for &tid in slice {
                if let Cff2VocabSym::Subr(cid) = sym_vocab[tid as usize] {
                    cand_down = cand_down.max(down_depth[cid].saturating_add(1));
                }
            }
            if cand_down > MAX_CALL_DEPTH {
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
                if tok_vs[p] != cand_vs
                    || cand.len > usize::from(tok_max_len[p])
                    || tok_host_up[p].saturating_add(cand_down) > MAX_CALL_DEPTH
                {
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
                && first_fd != FD_GLOBAL
                && usize::from(first_fd) < fd_count
                && local_counts[usize::from(first_fd)] < MAX_SUBRS_PER_INDEX
            {
                SubrScope::Local(first_fd)
            } else if !has_local_call && global_count < MAX_SUBRS_PER_INDEX {
                SubrScope::Global
            } else {
                continue;
            };

            let cand_regions = vs_num_regions.get(usize::from(cand_vs)).copied().unwrap_or(0);
            let inner_bytes = encode_cff2_atoms_with_cost(
                &body_atoms,
                &pass_call_bytes,
                cand_regions,
                &mut tmp_ops,
                &mut tmp_bytes,
            );
            let est_call = if is_large || subrs.len() >= 200 {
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
                Some(Cff2CsAtom::Draw(Cff2DrawOp::MoveTo(..)) | Cff2CsAtom::Subr(_))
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
                vsindex: cand_vs,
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
            let host = run_spans[rs_idx].host;
            let group_start = rs_idx;
            while rs_idx < run_spans.len() && run_spans[rs_idx].host == host {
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

            let old_run: &[Cff2CsAtom] = match host {
                RunHost::Glyph(g_idx) => glyphs[g_idx].as_slice(),
                RunHost::Subr(sid) => subrs[sid].body.as_slice(),
            };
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
            match host {
                RunHost::Glyph(g_idx) => glyphs[g_idx] = new_run,
                RunHost::Subr(sid) => subrs[sid].body = new_run,
            }
        }

        enforce_cff2_max_call_depth(&mut glyphs, &mut subrs, old_subr_count, MAX_CALL_DEPTH);
        global_count = recount_scopes(&subrs, &mut local_counts);
    }

    // Fixed-point bias-aware pruning: inline any subroutine whose realized byte savings <= 0.
    for _prune_round in 0..PRUNE_ROUNDS {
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
            let nr = vs_num_regions
                .get(usize::from(subr.vsindex))
                .copied()
                .unwrap_or(0);
            let inner_bytes = encode_cff2_atoms_with_cost(
                &subr.body,
                &call_bytes,
                nr,
                &mut tmp_ops,
                &mut tmp_bytes,
            );
            let split_pen = if is_large
                && !matches!(
                    subr.body.first(),
                    Some(Cff2CsAtom::Draw(Cff2DrawOp::MoveTo(..)) | Cff2CsAtom::Subr(_))
                )
            {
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

        inline_pruned_subrs(&mut glyphs, &mut subrs);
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

    #[cfg(debug_assertions)]
    {
        let (final_down, final_up) = compute_cff2_subr_depths(&glyphs, &subrs);
        debug_assert!(global_ids.len() <= MAX_SUBRS_PER_INDEX);
        for fd_list in &local_ids {
            debug_assert!(fd_list.len() <= MAX_SUBRS_PER_INDEX);
        }
        for (g_idx, run) in glyphs.iter().enumerate() {
            let g_vs = glyph_vsindex.get(g_idx).copied().unwrap_or(0);
            for atom in run {
                if let Cff2CsAtom::Subr(sid) = *atom {
                    debug_assert!(!subrs[sid].pruned);
                    debug_assert_eq!(
                        subrs[sid].vsindex, g_vs,
                        "glyph {g_idx} (vs={g_vs}) called subr {sid} (vs={})",
                        subrs[sid].vsindex
                    );
                }
            }
        }
        for (sid, s) in subrs.iter().enumerate() {
            if s.pruned {
                continue;
            }
            debug_assert!(
                final_up[sid].saturating_add(final_down[sid]) <= MAX_CALL_DEPTH,
                "CFF2 subr {sid} exceeded MAX_CALL_DEPTH: up={} down={}",
                final_up[sid],
                final_down[sid]
            );
            for atom in &s.body {
                if let Cff2CsAtom::Subr(child) = *atom {
                    debug_assert!(!subrs[child].pruned);
                    debug_assert_eq!(
                        subrs[child].vsindex, s.vsindex,
                        "CFF2 subr {sid} (vs={}) called subr {child} (vs={})",
                        s.vsindex, subrs[child].vsindex
                    );
                    match (s.scope, subrs[child].scope) {
                        (SubrScope::Global, SubrScope::Local(_)) => {
                            panic!("CFF2 Global subr {sid} cannot call Local subr {child}");
                        }
                        (SubrScope::Local(fd1), SubrScope::Local(fd2)) => {
                            debug_assert_eq!(fd1, fd2);
                        }
                        _ => {}
                    }
                }
            }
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
        let nr = vs_num_regions
            .get(usize::from(subrs[sid].vsindex))
            .copied()
            .unwrap_or(0);
        let mut buf = Vec::with_capacity(64);
        encode_cff2_atoms_final(
            &subrs[sid].body,
            &slot_map,
            global_bias,
            &local_biases,
            nr,
            &mut tmp_ops,
            &mut buf,
        );
        // CFF2 subroutines return implicitly at slice end (NEVER emit `return` or `vsindex`).
        global_subrs[slot] = buf;
    }

    let mut local_subrs = vec![Vec::new(); fd_count];
    for (fd, fd_list) in local_ids.iter().enumerate() {
        local_subrs[fd].resize_with(fd_list.len(), Vec::new);
        for &sid in fd_list {
            let (_, slot) = slot_map[sid].unwrap();
            let nr = vs_num_regions
                .get(usize::from(subrs[sid].vsindex))
                .copied()
                .unwrap_or(0);
            let mut buf = Vec::with_capacity(64);
            encode_cff2_atoms_final(
                &subrs[sid].body,
                &slot_map,
                global_bias,
                &local_biases,
                nr,
                &mut tmp_ops,
                &mut buf,
            );
            // CFF2 subroutines return implicitly at slice end (NEVER emit `return` or `vsindex`).
            local_subrs[fd][slot] = buf;
        }
    }

    let mut charstrings = Vec::with_capacity(glyphs.len());
    for (g_idx, run) in glyphs.iter().enumerate() {
        let vs = glyph_vsindex.get(g_idx).copied().unwrap_or(0);
        let nr = vs_num_regions.get(usize::from(vs)).copied().unwrap_or(0);
        let mut cs = Vec::with_capacity(96);
        if vs != 0 && !run.is_empty() {
            push_t2_int(&mut cs, i32::from(vs));
            cs.push(VSINDEX_OP);
        }
        encode_cff2_atoms_final(
            run,
            &slot_map,
            global_bias,
            &local_biases,
            nr,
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

    fn bval2(base: i16, d0: i16, d1: i16) -> BlendedVal {
        BlendedVal {
            base,
            deltas: [d0, d1, 0, 0],
            num_regions: 2,
        }
    }

    fn assert_no_ops(label: &str, bytes: &[u8], forbidden: &[u8]) {
        let mut i = 0usize;
        while i < bytes.len() {
            let b = bytes[i];
            match b {
                32..=246 => i += 1,
                247..=254 => i += 2,
                28 => i += 3,
                255 => i += 5,
                12 => i += 2,
                op if forbidden.contains(&op) => {
                    panic!("forbidden CFF2 opcode {op} in {label} at {i}")
                }
                _ => i += 1,
            }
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

        let vs = vec![0u8; glyphs.len()];
        let unsubr_bytes: usize = glyphs
            .iter()
            .map(|ops| {
                let mut out = Vec::new();
                encode_cff2_draw_ops(ops, 3, &mut out);
                out.len()
            })
            .sum();

        let res = subroutinize_cff2_charstrings(&glyphs, &fds, &vs, &[3], 2);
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

    #[test]
    fn cff2_subroutinizer_scopes_mixed_vsindex_and_forbids_subr_vsindex() {
        let stroke_vs0 = [
            Cff2DrawOp::Line(bval2(120, -10, 20), bval2(0, 0, 0)),
            Cff2DrawOp::Line(bval2(0, 0, 0), bval2(320, -18, 36)),
            Cff2DrawOp::Line(bval2(-120, 10, -20), bval2(0, 0, 0)),
        ];
        let stroke_vs1 = [
            Cff2DrawOp::Line(bval(120, -10, 20, 3), bval(0, 0, 0, 0)),
            Cff2DrawOp::Line(bval(0, 0, 0, 0), bval(320, -18, 36, -2)),
            Cff2DrawOp::Line(bval(-120, 10, -20, -3), bval(0, 0, 0, 0)),
        ];
        let mut glyphs = Vec::new();
        let mut fds = Vec::new();
        let mut vs = Vec::new();
        for k in 0..4i16 {
            let mut ops = vec![Cff2DrawOp::MoveTo(bval2(20 + k * 7, 0, 0), bval2(10, 0, 0))];
            ops.extend_from_slice(&stroke_vs0);
            glyphs.push(ops);
            fds.push(0);
            vs.push(0);
        }
        for k in 0..4i16 {
            let mut ops = vec![Cff2DrawOp::MoveTo(bval(20 + k * 7, 0, 0, 0), bval(10, 0, 0, 0))];
            ops.extend_from_slice(&stroke_vs1);
            glyphs.push(ops);
            fds.push(0);
            vs.push(1);
        }

        let res = subroutinize_cff2_charstrings(&glyphs, &fds, &vs, &[2, 3], 1);
        assert!(
            !res.local_subrs[0].is_empty() || !res.global_subrs.is_empty(),
            "expected shared strokes to subroutinize"
        );
        // vsindex == 1 glyphs must start with `1 vsindex` (140, 15).
        for (i, cs) in res.charstrings.iter().enumerate() {
            assert_no_ops(&format!("cs[{i}]"), cs, &[11, 14]);
            if vs[i] == 1 {
                assert_eq!(&cs[..2], &[140, VSINDEX_OP], "glyph {i} missing leading `1 vsindex`");
            } else {
                assert_no_ops(&format!("cs[{i}]"), cs, &[VSINDEX_OP]);
            }
        }
        for (i, s) in res.global_subrs.iter().enumerate() {
            assert_no_ops(&format!("gsubr[{i}]"), s, &[11, 14, VSINDEX_OP]);
        }
        for (fd, list) in res.local_subrs.iter().enumerate() {
            for (i, s) in list.iter().enumerate() {
                assert_no_ops(&format!("lsubr[{fd}][{i}]"), s, &[11, 14, VSINDEX_OP]);
            }
        }
    }
}
