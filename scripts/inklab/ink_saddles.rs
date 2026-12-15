//! Zero-dimensional persistence of ink and *also* of the complementary
//! paper. A descending sweep records the extrema and saddle pixels where
//! connected sets are born or coalesce. Paper has a permanent outer seed.
//! No master bitmap or reference shape labels enter these measurements.

const FREE: usize = usize::MAX;
const EPS: f64 = 1e-9;

#[derive(Clone, Copy, Debug)]
pub struct Bar {
    pub top: f64,
    pub bottom: f64,
    pub birth: usize,
    pub merge: usize,
}
impl Bar {
    fn longevity(&self) -> f64 {
        self.top - self.bottom
    }
    pub fn visible(&self, black: bool) -> bool {
        if black {
            self.top >= 0.5 && self.bottom < 0.5
        } else {
            self.top > 0.5 && self.bottom <= 0.5
        }
    }
}

struct Forest {
    parent: Vec<usize>,
    volume: Vec<usize>,
    strength: Vec<f64>,
    bars: Vec<Bar>,
}

impl Forest {
    fn leader(&mut self, mut i: usize) -> usize {
        while self.parent[i] != i {
            self.parent[i] = self.parent[self.parent[i]];
            i = self.parent[i];
        }
        i
    }
    fn insert(&mut self, i: usize, j: usize) {
        if self.parent[j] == FREE {
            return;
        }
        let mut a = self.leader(i);
        let mut b = self.leader(j);
        if a == b {
            return;
        }
        let height = self.strength[i];
        // On a plateau, retain the larger branch. The exterior always
        // survives and is never offered as a removable interior counter.
        if self.strength[a] < self.strength[b]
            || (self.strength[a] == self.strength[b] && self.volume[a] <= self.volume[b])
        {
            std::mem::swap(&mut a, &mut b)
        }
        if self.strength[b] > height + EPS {
            self.bars.push(Bar {
                top: self.strength[b],
                bottom: height,
                birth: b,
                merge: i,
            });
        }
        self.parent[b] = a;
        self.volume[a] += self.volume[b];
    }
}

pub fn frame(alpha: &[f64]) -> usize {
    match alpha.len() {
        16384 => 128,
        36864 => 192,
        _ => panic!("bad image dimensions"),
    }
}

pub fn persistence(alpha: &[f64], black: bool) -> Vec<Bar> {
    let side = frame(alpha);
    let outside = alpha.len();
    let mut t = Forest {
        parent: vec![FREE; outside + 1],
        volume: vec![1; outside + 1],
        strength: Vec::with_capacity(outside + 1),
        bars: vec![],
    };
    let mut core = Vec::with_capacity(outside);
    let mut rim = Vec::with_capacity(1800);
    for (i, &a) in alpha.iter().enumerate() {
        let v = if black { a } else { 1. - a };
        let u = if v > 1. - EPS {
            core.push(i);
            1.
        } else if v > EPS {
            rim.push(i);
            v
        } else {
            0.
        };
        t.strength.push(u);
    }
    t.strength.push(2.);
    if !black {
        t.parent[outside] = outside
    }
    rim.sort_unstable_by(|&a, &b| t.strength[b].total_cmp(&t.strength[a]).then(a.cmp(&b)));
    let inside = core.len();
    core.extend(rim);
    for (j, &i) in core.iter().enumerate() {
        let (x, y) = (i % side, i / side);
        let (l, r, u, d) = (x > 0, x + 1 < side, y > 0, y + 1 < side);
        t.parent[i] = i;
        if !black && !(l && r && u && d) {
            t.insert(i, outside)
        }
        if l {
            t.insert(i, i - 1)
        }
        if u {
            t.insert(i, i - side);
            if black {
                if l {
                    t.insert(i, i - side - 1)
                }
                if r {
                    t.insert(i, i - side + 1)
                }
            }
        }
        if j >= inside {
            if r {
                t.insert(i, i + 1)
            }
            if d {
                t.insert(i, i + side);
                if black {
                    if l {
                        t.insert(i, i + side - 1)
                    }
                    if r {
                        t.insert(i, i + side + 1)
                    }
                }
            }
        }
    }
    for i in core {
        if t.parent[i] == i {
            t.bars.push(Bar {
                top: t.strength[i],
                bottom: 0.,
                birth: i,
                merge: FREE,
            });
        }
    }
    t.bars
        .sort_by(|a, b| b.longevity().total_cmp(&a.longevity()));
    t.bars
}

#[derive(Clone, Copy, Debug)]
pub struct Constraint {
    pub pixel: usize,
    pub change: f64,
    pub black: bool,
    pub wanted: bool,
    pub extremum: bool,
}

#[derive(Debug, Default)]
pub struct Proof {
    pub ink: usize,
    pub counters: usize,
    pub lost: usize,
    pub signals: Vec<Constraint>,
}
impl Proof {
    pub fn residual(&self) -> f64 {
        self.signals
            .iter()
            .map(|t| t.change * t.change)
            .sum::<f64>()
            + self.lost as f64
    }
    pub fn count(&self, b: usize, h: usize) -> usize {
        self.ink.abs_diff(b) + self.counters.abs_diff(h)
    }
    pub fn analyze(alpha: &[f64], b: usize, h: usize, margin: f64) -> Proof {
        let mut out = Proof::default();
        let (low, high) = (0.5 - margin, 0.5 + margin);
        for (black, want) in [(true, b), (false, h)] {
            let sign = if black { 1. } else { -1. };
            let bars = persistence(alpha, black);
            let seen = bars.iter().filter(|v| v.visible(black)).count();
            if black {
                out.ink = seen
            } else {
                out.counters = seen
            }
            out.lost += want.saturating_sub(bars.len());
            for (j, bar) in bars.iter().enumerate() {
                let wanted = j < want;
                let mut add = |extremum: bool, change: f64| {
                    let pixel = if extremum { bar.birth } else { bar.merge };
                    if pixel < alpha.len() && change.abs() > EPS {
                        out.signals.push(Constraint {
                            pixel,
                            change: change * sign,
                            black,
                            wanted,
                            extremum,
                        });
                    }
                };
                if wanted {
                    if bar.top < high {
                        add(true, high - bar.top)
                    }
                    if bar.bottom > low {
                        add(false, low - bar.bottom)
                    }
                } else if bar.top > low && bar.bottom < high {
                    // Suppress a transient region by lowering its peak,
                    // or encourage its merger with the neighboring region.
                    if bar.top - low < high - bar.bottom || bar.merge == FREE {
                        add(true, low - bar.top);
                    } else {
                        add(false, high - bar.bottom);
                    }
                }
            }
        }
        out
    }
}

impl Proof {
    // A grey pixel can form an isolated white speck even if the exact
    // coverage has no local extremum. Require either a definite fill or
    // one definite route to adjacent paper, whichever changes less.
    pub fn vents(&mut self, a: &[f64], slack: f64) {
        if slack == 0. {
            return;
        }
        let n = frame(a);
        let low = 0.5 - slack;
        let high = 0.5 + slack;
        for (i, &v) in a.iter().enumerate() {
            if v < 0.28 || v >= high || i < n || i >= a.len() - n || i % n == 0 || i % n == n - 1 {
                continue;
            }
            let mut j = i - 1;
            for k in [i + 1, i - n, i + n] {
                if a[k] < a[j] {
                    j = k
                }
            }
            if a[j] <= low {
                continue;
            }
            let close = high - v;
            let open = a[j] - low;
            // Avoid painting over an intended small enclosed region.
            if v < 0.5 && a[j] >= 0.5 {
                continue;
            }
            let fill = close < open;
            self.signals.push(Constraint {
                pixel: if fill { i } else { j },
                change: if fill { close } else { -open },
                black: false,
                wanted: false,
                extremum: fill,
            });
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    const SIDE: usize = 128;
    const OUT: usize = SIDE * SIDE;
    fn ring(a: &mut [f64], x: usize, y: usize) {
        for u in x..x + 6 {
            for v in y..y + 6 {
                if u == x || u == x + 5 || v == y || v == y + 5 {
                    a[SIDE * v + u] = 1.
                }
            }
        }
    }
    #[test]
    fn saddle_pixel() {
        let mut a = vec![0.; OUT];
        ring(&mut a, 0, 12);
        let gate = 12 * SIDE + 3;
        a[gate] = 0.48;
        let open = Proof::analyze(&a, 1, 0, 0.13);
        assert_eq!(open.count(1, 0), 0);
        assert_eq!(open.signals.len(), 1);
        assert_eq!(open.signals[0].pixel, gate);
        assert!((open.signals[0].change + 0.11).abs() < 1e-9);
        let close = Proof::analyze(&a, 1, 1, 0.13);
        assert_eq!(close.signals.len(), 1);
        assert!(close.signals[0].change > 0.);
        a[gate] = 0.5;
        assert_eq!(Proof::analyze(&a, 1, 1, 0.01).counters, 1);
    }
    #[test]
    fn diagonal() {
        let mut a = vec![0.; OUT];
        ring(&mut a, 24, 44);
        ring(&mut a, 30, 50);
        let f = Proof::analyze(&a, 1, 2, 0.06);
        assert_eq!((f.ink, f.counters), (1, 2));
        assert_eq!(f.residual(), 0.);
        a[49 * SIDE + 29] = 0.;
        let f = Proof::analyze(&a, 2, 2, 0.06);
        assert_eq!((f.ink, f.counters), (2, 2));
    }
    #[test]
    fn born_or_merged() {
        let mut a = vec![0.; OUT];
        a[0] = 0.57;
        a[1] = 0.3;
        a[2] = 1.;
        let one = Proof::analyze(&a, 1, 0, 0.08);
        assert_eq!(one.ink, 2);
        assert_eq!(one.signals[0].pixel, 0);
        a[0] = 0.8;
        a[1] = 0.47;
        let one = Proof::analyze(&a, 1, 0, 0.08);
        assert_eq!(one.signals[0].pixel, 1);
        assert!(one.signals[0].change > 0.);
    }
}
