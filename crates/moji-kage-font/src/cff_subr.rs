use std::collections::HashMap;

use crate::cff::{CsItem, DrawOp, encode_draw_ops, push_t2_int};

const MAX_SUBR_LEN: usize = 32;
const MAX_PASSES: usize = 2;
/// Keep each Subrs INDEX `<= 33_899` so `cff_subr_bias(count) <= 1131` and every biased operand
/// `slot - bias` stays in `-1131..=32_767`. Chromium's OTS mis-decodes negative 3-byte Type 2
/// integers (`0x1c` with MSB = 1) in `callsubr`/`callgsubr` arguments; single-FD candidates
/// without local calls automatically spill into `GlobalSubrs` (up to 67,798 total subrs).
pub(crate) const MAX_SUBRS_PER_INDEX: usize = 33_899;
const CALL_SUBR_OP: u8 = 10;
const CALL_GSUBR_OP: u8 = 29;
const RETURN_OP: u8 = 11;

pub(crate) struct SubrResult {
    pub(crate) charstrings: Vec<Vec<u8>>,
    pub(crate) global_subrs: Vec<Vec<u8>>,
    pub(crate) local_subrs: Vec<Vec<Vec<u8>>>,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash)]
enum SubrScope {
    Global,
    Local(u8),
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash)]
enum VocabSym {
    Draw(DrawOp),
    Subr(usize),
}

#[derive(Clone, Copy, Debug)]
enum CsAtom {
    Draw(DrawOp),
    Subr(usize),
}

#[derive(Clone, Debug)]
enum GlyphSeg {
    Barrier(usize),
    TokenRun(Vec<CsAtom>),
}

#[derive(Clone, Debug)]
struct SubrDef {
    scope: SubrScope,
    body: Vec<CsAtom>,
    pruned: bool,
}

struct RunSpan {
    glyph_idx: usize,
    seg_idx: usize,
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
pub(crate) fn cff_subr_bias(count: usize) -> i32 {
    if count < 1240 {
        107
    } else if count < 33_900 {
        1131
    } else {
        32_768
    }
}

#[inline]
pub(crate) fn t2_int_len(v: i32) -> usize {
    if (-107..=107).contains(&v) {
        1
    } else if (-1131..=-108).contains(&v) || (108..=1131).contains(&v) {
        2
    } else if (-32768..=32767).contains(&v) {
        3
    } else {
        5
    }
}

#[inline]
fn draw_op_est_bytes(op: &DrawOp) -> u16 {
    let bytes = match *op {
        DrawOp::MoveTo(dx, dy) => {
            if dx == 0 && dy != 0 {
                1 + t2_int_len(i32::from(dy))
            } else if dy == 0 && dx != 0 {
                1 + t2_int_len(i32::from(dx))
            } else {
                1 + t2_int_len(i32::from(dx)) + t2_int_len(i32::from(dy))
            }
        }
        DrawOp::Line(dx, dy) => {
            if dx == 0 && dy != 0 {
                1 + t2_int_len(i32::from(dy))
            } else if dy == 0 && dx != 0 {
                1 + t2_int_len(i32::from(dx))
            } else {
                1 + t2_int_len(i32::from(dx)) + t2_int_len(i32::from(dy))
            }
        }
        DrawOp::Curve(dx1, dy1, dx2, dy2, dx3, dy3) => {
            1 + [dx1, dy1, dx2, dy2, dx3, dy3]
                .into_iter()
                .map(|c| t2_int_len(i32::from(c)))
                .sum::<usize>()
        }
    };
    bytes as u16
}

#[inline]
pub(crate) fn bias_sorted_slots(count: usize) -> Vec<usize> {
    if count == 0 {
        return Vec::new();
    }
    let bias = cff_subr_bias(count);
    let mut slots: Vec<usize> = (0..count).collect();
    slots.sort_unstable_by_key(|&slot| {
        let delta = slot as i32 - bias;
        (t2_int_len(delta), delta.abs(), slot)
    });
    slots
}

fn encode_atoms_with_cost(
    atoms: &[CsAtom],
    call_bytes: &[usize],
    out_ops: &mut Vec<DrawOp>,
    out_bytes: &mut Vec<u8>,
) -> usize {
    out_bytes.clear();
    out_ops.clear();
    let mut extra_call_bytes = 0usize;
    for atom in atoms {
        match *atom {
            CsAtom::Draw(op) => out_ops.push(op),
            CsAtom::Subr(sid) => {
                if !out_ops.is_empty() {
                    encode_draw_ops(out_ops, out_bytes);
                    out_ops.clear();
                }
                extra_call_bytes += call_bytes[sid];
            }
        }
    }
    if !out_ops.is_empty() {
        encode_draw_ops(out_ops, out_bytes);
        out_ops.clear();
    }
    out_bytes.len() + extra_call_bytes
}

fn encode_atoms_final(
    atoms: &[CsAtom],
    slot_map: &[Option<(SubrScope, usize)>],
    global_bias: i32,
    local_biases: &[i32],
    out_ops: &mut Vec<DrawOp>,
    out: &mut Vec<u8>,
) {
    out_ops.clear();
    for atom in atoms {
        match *atom {
            CsAtom::Draw(op) => out_ops.push(op),
            CsAtom::Subr(sid) => {
                if !out_ops.is_empty() {
                    encode_draw_ops(out_ops, out);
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
        encode_draw_ops(out_ops, out);
        out_ops.clear();
    }
}

pub(crate) fn build_sa_lcp(tokens: &[u32], initial_max_rank: usize) -> (Vec<u32>, Vec<u16>) {
    let n = tokens.len();
    if n == 0 {
        return (Vec::new(), Vec::new());
    }
    if n == 1 {
        return (vec![0], vec![0]);
    }

    let mut rank: Vec<u32> = tokens.iter().map(|&t| t + 1).collect();
    let mut sa = vec![0u32; n];
    let mut tmp = vec![0u32; n];
    let mut new_rank = vec![0u32; n];
    let mut cnt = vec![0u32; n.max(initial_max_rank) + 2];

    // Initial counting sort by 1-token rank (ranks live in 1..=initial_max_rank)
    cnt[..=initial_max_rank + 1].fill(0);
    for &r in &rank {
        cnt[r as usize] += 1;
    }
    for i in 1..=initial_max_rank {
        cnt[i] += cnt[i - 1];
    }
    for i in (0..n).rev() {
        let r = rank[i] as usize;
        cnt[r] -= 1;
        sa[cnt[r] as usize] = i as u32;
    }

    // Canonicalize initial ranks so step = 1 starts clean
    new_rank[sa[0] as usize] = 1;
    let mut cur_max_rank = 1usize;
    for i in 1..n {
        let prev = sa[i - 1] as usize;
        let cur = sa[i] as usize;
        if rank[prev] != rank[cur] {
            cur_max_rank += 1;
        }
        new_rank[cur] = cur_max_rank as u32;
    }
    std::mem::swap(&mut rank, &mut new_rank);

    // 5 doubling rounds (step = 1..=16) sort all suffixes up to MAX_SUBR_LEN (= 32) tokens.
    let mut step = 1usize;
    while step < MAX_SUBR_LEN && cur_max_rank < n {
        let mut ptr = 0usize;
        for i in n.saturating_sub(step)..n {
            tmp[ptr] = i as u32;
            ptr += 1;
        }
        for &p in &sa {
            let pu = p as usize;
            if pu >= step {
                tmp[ptr] = (pu - step) as u32;
                ptr += 1;
            }
        }
        debug_assert_eq!(ptr, n);

        cnt[..=cur_max_rank + 1].fill(0);
        for &p in &tmp {
            cnt[rank[p as usize] as usize] += 1;
        }
        for i in 1..=cur_max_rank {
            cnt[i] += cnt[i - 1];
        }
        for &p in tmp.iter().rev() {
            let r = rank[p as usize] as usize;
            cnt[r] -= 1;
            sa[cnt[r] as usize] = p;
        }

        new_rank[sa[0] as usize] = 1;
        let mut classes = 1usize;
        for i in 1..n {
            let a = sa[i - 1] as usize;
            let b = sa[i] as usize;
            let k2_a = if a + step < n { rank[a + step] } else { 0 };
            let k2_b = if b + step < n { rank[b + step] } else { 0 };
            if rank[a] != rank[b] || k2_a != k2_b {
                classes += 1;
            }
            new_rank[b] = classes as u32;
        }
        std::mem::swap(&mut rank, &mut new_rank);
        cur_max_rank = classes;
        step <<= 1;
    }

    // Kasai LCP capped at MAX_SUBR_LEN.
    // Because `sa` is sorted by `[0..MAX_SUBR_LEN)`, if `h == MAX_SUBR_LEN` then `B` and `A`
    // tied on their first 32 tokens, so `B+1` is not guaranteed to stay before `A+1` at offset 31.
    // Resetting `h = 0` after capped hits preserves Kasai's exact correctness.
    let mut inv = vec![0u32; n];
    for (idx, &p) in sa.iter().enumerate() {
        inv[p as usize] = idx as u32;
    }
    let mut lcp = vec![0u16; n];
    let mut h = 0usize;
    for i in 0..n {
        let r = inv[i] as usize;
        if r == 0 {
            h = 0;
            continue;
        }
        let j = sa[r - 1] as usize;
        while i + h < n
            && j + h < n
            && h < MAX_SUBR_LEN
            && tokens[i + h] == tokens[j + h]
        {
            h += 1;
        }
        lcp[r] = h as u16;
        if h >= MAX_SUBR_LEN {
            h = 0;
        } else {
            h = h.saturating_sub(1);
        }
    }

    (sa, lcp)
}

fn expand_pruned_atoms(
    atoms: &[CsAtom],
    subrs: &[SubrDef],
    out: &mut Vec<CsAtom>,
) {
    for atom in atoms {
        match *atom {
            CsAtom::Draw(op) => out.push(CsAtom::Draw(op)),
            CsAtom::Subr(sid) => {
                if subrs[sid].pruned {
                    expand_pruned_atoms(&subrs[sid].body, subrs, out);
                } else {
                    out.push(CsAtom::Subr(sid));
                }
            }
        }
    }
}

pub(crate) fn subroutinize_charstrings(
    glyph_items: &[Vec<CsItem>],
    glyph_fds: &[u8],
    num_fds: usize,
) -> SubrResult {
    let fd_count = num_fds.max(1);
    if glyph_items.is_empty() {
        return SubrResult {
            charstrings: Vec::new(),
            global_subrs: Vec::new(),
            local_subrs: vec![Vec::new(); fd_count],
        };
    }

    let mut barrier_blobs: Vec<Vec<u8>> = Vec::new();
    let mut glyphs: Vec<Vec<GlyphSeg>> = Vec::with_capacity(glyph_items.len());
    for items in glyph_items {
        let mut segs = Vec::new();
        let mut cur_run: Vec<CsAtom> = Vec::new();
        for item in items {
            match item {
                CsItem::Draw(op) => cur_run.push(CsAtom::Draw(*op)),
                CsItem::RawBarrier(blob) => {
                    if !cur_run.is_empty() {
                        segs.push(GlyphSeg::TokenRun(std::mem::take(&mut cur_run)));
                    }
                    let blob_id = barrier_blobs.len();
                    barrier_blobs.push(blob.clone());
                    segs.push(GlyphSeg::Barrier(blob_id));
                }
            }
        }
        if !cur_run.is_empty() {
            segs.push(GlyphSeg::TokenRun(cur_run));
        }
        glyphs.push(segs);
    }

    let mut subrs: Vec<SubrDef> = Vec::new();
    let mut global_count = 0usize;
    let mut local_counts = vec![0usize; fd_count];

    let is_large = glyph_items.len() >= 1000;
    let min_rough_gain: i64 = if is_large { 12 } else { 1 };
    let min_net_gain: usize = if is_large { 8 } else { 0 };

    let mut sym_map: HashMap<VocabSym, u32> = HashMap::new();
    let mut sym_vocab: Vec<VocabSym> = Vec::new();
    let mut sym_bytes: Vec<u16> = Vec::new();
    let mut sym_freq: Vec<u32> = Vec::new();
    let mut raw_run_ids: Vec<u32> = Vec::new();
    let mut raw_runs: Vec<(usize, usize, usize, usize, u8)> = Vec::new();
    let mut tokens: Vec<u32> = Vec::new();
    let mut tok_fd: Vec<u8> = Vec::new();
    let mut byte_prefix: Vec<u32> = Vec::new();
    let mut run_spans: Vec<RunSpan> = Vec::new();

    let mut tmp_ops: Vec<DrawOp> = Vec::new();
    let mut tmp_bytes: Vec<u8> = Vec::new();
    let mut poses: Vec<usize> = Vec::new();
    let mut matched: Vec<usize> = Vec::new();

    for _pass in 0..MAX_PASSES {
        sym_map.clear();
        sym_vocab.clear();
        sym_bytes.clear();
        sym_freq.clear();
        raw_run_ids.clear();
        raw_runs.clear();
        tokens.clear();
        tok_fd.clear();
        byte_prefix.clear();
        byte_prefix.push(0);
        run_spans.clear();

        // Scan 1: assign symbol IDs and exact occurrence frequencies across all runs of len >= 2.
        for (g_idx, segs) in glyphs.iter().enumerate() {
            let fd = glyph_fds.get(g_idx).copied().unwrap_or(0);
            for (s_idx, seg) in segs.iter().enumerate() {
                let GlyphSeg::TokenRun(run) = seg else {
                    continue;
                };
                if run.len() < 2 {
                    continue;
                }
                let id_start = raw_run_ids.len();
                for atom in run {
                    let sym = match *atom {
                        CsAtom::Draw(op) => VocabSym::Draw(op),
                        CsAtom::Subr(sid) => VocabSym::Subr(sid),
                    };
                    let id = *sym_map.entry(sym).or_insert_with(|| {
                        let next_id = sym_vocab.len() as u32;
                        sym_vocab.push(sym);
                        let b = match sym {
                            VocabSym::Draw(op) => draw_op_est_bytes(&op),
                            VocabSym::Subr(_) => 3,
                        };
                        sym_bytes.push(b);
                        sym_freq.push(0);
                        next_id
                    });
                    sym_freq[id as usize] += 1;
                    raw_run_ids.push(id);
                }
                raw_runs.push((g_idx, s_idx, id_start, run.len(), fd));
            }
        }

        // Scan 2 (singleton splitting): keep only maximal contiguous sub-spans of length >= 2
        // where every token has frequency >= 2, cutting Suffix Array volume drastically without loss.
        for &(g_idx, s_idx, id_start, r_len, fd) in &raw_runs {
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
                    seg_idx: s_idx,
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
                        let rough_gain =
                            (occ as i64 - 1) * est_bytes - (occ as i64) * rough_call - 5;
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
        let pass_call_bytes = vec![3usize; subrs.len()];

        for cand in &candidates {
            if covered[cand.first_pos] || covered[cand.first_pos + cand.len - 1] {
                continue;
            }
            poses.clear();
            poses.extend(
                sa[cand.start_sa..cand.end_sa]
                    .iter()
                    .map(|&p| p as usize),
            );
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
                    VocabSym::Draw(op) => body_atoms.push(CsAtom::Draw(op)),
                    VocabSym::Subr(sid) => {
                        if subrs[sid].scope != SubrScope::Global {
                            has_local_call = true;
                        }
                        body_atoms.push(CsAtom::Subr(sid));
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

            let inner_bytes =
                encode_atoms_with_cost(&body_atoms, &pass_call_bytes, &mut tmp_ops, &mut tmp_bytes);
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
            let split_margin = if matches!(body_atoms.first(), Some(CsAtom::Draw(DrawOp::MoveTo(..))))
            {
                0usize
            } else {
                occ
            };
            if occ * inner_bytes <= inner_bytes + 5 + occ * est_call + split_margin + min_net_gain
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
            let s_idx = run_spans[rs_idx].seg_idx;
            let group_start = rs_idx;
            while rs_idx < run_spans.len()
                && run_spans[rs_idx].glyph_idx == g_idx
                && run_spans[rs_idx].seg_idx == s_idx
            {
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

            let GlyphSeg::TokenRun(old_run) = &glyphs[g_idx][s_idx] else {
                continue;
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
                        new_run.push(CsAtom::Subr(rep.subr_id));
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
            glyphs[g_idx][s_idx] = GlyphSeg::TokenRun(new_run);
        }
    }

    // Fixed-point bias-aware pruning: inline any subroutine whose realized byte savings <= 0.
    for _prune_round in 0..4 {
        if subrs.iter().all(|s| s.pruned) {
            break;
        }
        let mut refs = vec![0usize; subrs.len()];
        for segs in &glyphs {
            for seg in segs {
                if let GlyphSeg::TokenRun(run) = seg {
                    for atom in run {
                        if let CsAtom::Subr(sid) = *atom {
                            refs[sid] += 1;
                        }
                    }
                }
            }
        }
        for subr in &subrs {
            if subr.pruned {
                continue;
            }
            for atom in &subr.body {
                if let CsAtom::Subr(sid) = *atom {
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
            let inner_bytes =
                encode_atoms_with_cost(&subr.body, &call_bytes, &mut tmp_ops, &mut tmp_bytes);
            let split_pen = if is_large
                && !matches!(subr.body.first(), Some(CsAtom::Draw(DrawOp::MoveTo(..))))
            {
                r
            } else {
                0
            };
            if r * inner_bytes <= inner_bytes + 5 + r * call_bytes[sid] + split_pen {
                subr.pruned = true;
                any_pruned = true;
            }
        }

        if !any_pruned {
            break;
        }

        // Inline pruned subrs into glyphs and surviving subr definitions.
        let snapshot = subrs.clone();
        for subr in &mut subrs {
            if subr.pruned || !subr.body.iter().any(|a| matches!(a, CsAtom::Subr(id) if snapshot[*id].pruned)) {
                continue;
            }
            let mut expanded = Vec::with_capacity(subr.body.len());
            expand_pruned_atoms(&subr.body, &snapshot, &mut expanded);
            subr.body = expanded;
        }
        for segs in &mut glyphs {
            for seg in segs {
                if let GlyphSeg::TokenRun(run) = seg
                    && run.iter().any(|a| matches!(a, CsAtom::Subr(id) if snapshot[*id].pruned))
                {
                    let mut expanded = Vec::with_capacity(run.len());
                    expand_pruned_atoms(run, &snapshot, &mut expanded);
                    *run = expanded;
                }
            }
        }
    }

    // Final slot assignment sorted descending by final reference count centered around CFF bias.
    let mut final_refs = vec![0usize; subrs.len()];
    for segs in &glyphs {
        for seg in segs {
            if let GlyphSeg::TokenRun(run) = seg {
                for atom in run {
                    if let CsAtom::Subr(sid) = *atom {
                        final_refs[sid] += 1;
                    }
                }
            }
        }
    }
    for subr in &subrs {
        if subr.pruned {
            continue;
        }
        for atom in &subr.body {
            if let CsAtom::Subr(sid) = *atom {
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
        encode_atoms_final(
            &subrs[sid].body,
            &slot_map,
            global_bias,
            &local_biases,
            &mut tmp_ops,
            &mut buf,
        );
        buf.push(RETURN_OP);
        global_subrs[slot] = buf;
    }

    let mut local_subrs = vec![Vec::new(); fd_count];
    for (fd, fd_list) in local_ids.iter().enumerate() {
        local_subrs[fd].resize_with(fd_list.len(), Vec::new);
        for &sid in fd_list {
            let (_, slot) = slot_map[sid].unwrap();
            let mut buf = Vec::with_capacity(64);
            encode_atoms_final(
                &subrs[sid].body,
                &slot_map,
                global_bias,
                &local_biases,
                &mut tmp_ops,
                &mut buf,
            );
            buf.push(RETURN_OP);
            local_subrs[fd][slot] = buf;
        }
    }

    let mut charstrings = Vec::with_capacity(glyphs.len());
    for segs in &glyphs {
        let mut cs = Vec::with_capacity(96);
        for seg in segs {
            match seg {
                GlyphSeg::Barrier(blob_id) => cs.extend_from_slice(&barrier_blobs[*blob_id]),
                GlyphSeg::TokenRun(run) => encode_atoms_final(
                    run,
                    &slot_map,
                    global_bias,
                    &local_biases,
                    &mut tmp_ops,
                    &mut cs,
                ),
            }
        }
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
    use crate::cff::{DrawOp, encode_items_to_charstring};

    #[test]
    fn suffix_array_matches_naive_on_repeated_runs() {
        // 3 runs separated by unique sentinels (4, 5, 6)
        let tokens = vec![0, 1, 2, 0, 1, 4, 0, 1, 2, 5, 1, 2, 0, 1, 6];
        let (sa, lcp) = build_sa_lcp(&tokens, 7);
        let n = tokens.len();

        let mut expected_sa: Vec<usize> = (0..n).collect();
        expected_sa.sort_by_key(|&i| &tokens[i..i + (n - i).min(MAX_SUBR_LEN)]);
        let sa_usize: Vec<usize> = sa.iter().map(|&x| x as usize).collect();
        assert_eq!(sa_usize, expected_sa);

        for i in 1..n {
            let a = &tokens[sa_usize[i - 1]..];
            let b = &tokens[sa_usize[i]..];
            let expected_lcp = a
                .iter()
                .zip(b.iter())
                .take(MAX_SUBR_LEN)
                .take_while(|(x, y)| x == y)
                .count();
            assert_eq!(usize::from(lcp[i]), expected_lcp, "mismatch at sa index {i}");
        }
    }

    #[test]
    fn bias_slot_ordering_puts_hottest_entries_within_one_byte_range() {
        for count in [10usize, 500, 1240, 5000, 33900] {
            let bias = cff_subr_bias(count);
            let slots = bias_sorted_slots(count);
            assert_eq!(slots.len(), count);
            let mut seen = vec![false; count];
            for &s in &slots {
                assert!(!seen[s]);
                seen[s] = true;
            }
            // Earliest slots must always achieve 1-byte argument cost around bias
            assert_eq!(t2_int_len(slots[0] as i32 - bias), 1);
            // Monotone non-decreasing argument byte cost
            for w in slots.windows(2) {
                assert!(
                    t2_int_len(w[0] as i32 - bias) <= t2_int_len(w[1] as i32 - bias)
                );
            }
        }
    }

    #[test]
    fn subroutinizer_routes_single_fd_to_local_and_cross_fd_to_global() {
        let common_stroke = [
            DrawOp::Line(120, 0),
            DrawOp::Curve(30, 15, 20, 40, -10, 60),
            DrawOp::Line(0, 420),
            DrawOp::Line(-140, 0),
            DrawOp::Line(0, -495),
        ];
        let ideograph_only = [
            DrawOp::Line(400, 0),
            DrawOp::Line(0, 85),
            DrawOp::Line(-400, 0),
            DrawOp::Line(0, -85),
        ];

        let mut glyphs = Vec::new();
        let mut fds = Vec::new();

        // 4 distinct glyphs in FD 0 sharing `common_stroke` (with FD 1) and `ideograph_only` (within FD 0)
        for k in 0..4i16 {
            let mut items = vec![CsItem::RawBarrier(vec![50 + k as u8, 10, 21])]; // x y rmoveto
            if k % 2 == 0 {
                items.extend(common_stroke.iter().copied().map(CsItem::Draw));
                items.push(CsItem::Draw(DrawOp::MoveTo(150 + k * 11, 120)));
                items.extend(ideograph_only.iter().copied().map(CsItem::Draw));
            } else {
                items.extend(ideograph_only.iter().copied().map(CsItem::Draw));
                items.push(CsItem::Draw(DrawOp::MoveTo(90 + k * 13, 80)));
                items.extend(common_stroke.iter().copied().map(CsItem::Draw));
            }
            items.push(CsItem::RawBarrier(vec![14])); // endchar
            glyphs.push(items);
            fds.push(0u8);
        }

        // 2 distinct glyphs in FD 1 sharing `common_stroke` across FDs
        for k in 0..2i16 {
            let mut items = vec![CsItem::RawBarrier(vec![40 + k as u8, 20, 21])];
            items.push(CsItem::Draw(DrawOp::Line(15 + k * 9, 5)));
            items.extend(common_stroke.iter().copied().map(CsItem::Draw));
            items.push(CsItem::RawBarrier(vec![14]));
            glyphs.push(items);
            fds.push(1u8);
        }

        let unsubr_bytes: usize = glyphs
            .iter()
            .map(|g| encode_items_to_charstring(g).len())
            .sum();

        let res = subroutinize_charstrings(&glyphs, &fds, 2);
        assert_eq!(res.charstrings.len(), 6);
        assert!(!res.global_subrs.is_empty(), "cross-FD pattern must use GlobalSubrs");
        assert!(!res.local_subrs[0].is_empty(), "FD-0-only pattern must use LocalSubrs[0]");
        assert!(res.local_subrs[1].is_empty());

        let total_subr_bytes: usize = res
            .charstrings
            .iter()
            .map(Vec::len)
            .chain(res.global_subrs.iter().map(Vec::len))
            .chain(res.local_subrs.iter().flatten().map(Vec::len))
            .sum();
        assert!(
            total_subr_bytes < unsubr_bytes,
            "expected subroutinization ({total_subr_bytes} B) < unsubroutinized ({unsubr_bytes} B)"
        );
    }

    #[test]
    fn max_subrs_per_index_avoids_negative_three_byte_t2_subr_calls() {
        assert_eq!(MAX_SUBRS_PER_INDEX, 33_899);
        let bias = cff_subr_bias(MAX_SUBRS_PER_INDEX);
        assert_eq!(bias, 1131);

        let mut buf = Vec::with_capacity(4);
        for slot in 0..MAX_SUBRS_PER_INDEX {
            let delta = slot as i32 - bias;
            assert!(
                (-1131..=32_767).contains(&delta),
                "slot {slot} with bias {bias} produced delta {delta} outside OTS-safe bounds"
            );
            buf.clear();
            push_t2_int(&mut buf, delta);
            if buf.len() == 3 && buf[0] == 28 {
                assert_eq!(
                    buf[1] & 0x80,
                    0,
                    "slot {slot} produced negative 0x1c operand bytes {:02x?}",
                    buf
                );
            }
        }
    }
}
