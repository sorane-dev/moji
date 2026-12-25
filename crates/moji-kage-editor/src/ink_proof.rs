//! Read-only proof. Never replace the stored KAGE text, quality score,
//! review queue or normal SVG/TTF exports with a trial rendering.
use crate::{ai_panel::trigger_file_download, state::EditorState};
use leptos::prelude::*;
use moji_kage_engine::{
    FontStyle, MinchoParams,
    finish::{self, Decision, Mode},
    optical::{self, Pressure, Treatment},
    to_svg_document, to_svg_path,
};
use moji_kage_format::{GlyphStore, ProfiledGlyphStore, doc::parse_kage_doc, expand_kage};

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
enum Trial {
    Light,
    Regular,
    Medium,
    Wide,
}
impl Trial {
    fn label(self) -> &'static str {
        match self {
            Self::Light => "細字",
            Self::Regular | Self::Wide => "標準",
            Self::Medium => "太字",
        }
    }
    fn pen(self) -> &'static str {
        if self == Self::Wide { "Wide" } else { "Book" }
    }
    fn file(self) -> &'static str {
        match self {
            Self::Light => "proof-book-light.svg",
            Self::Regular => "proof-book-regular.svg",
            Self::Medium => "proof-book-medium.svg",
            Self::Wide => "proof-wide-regular.svg",
        }
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
enum Scope {
    Terminals,
    Feet,
    Both,
}
impl Scope {
    fn label(self) -> &'static str {
        match self {
            Self::Terminals => "鱗・払い・はね",
            Self::Feet => "囲みの縦画",
            Self::Both => "両方",
        }
    }
    fn file(self, trial: Trial) -> String {
        let suffix = match self {
            Self::Terminals => return trial.file().into(),
            Self::Feet => "-frame.svg",
            Self::Both => "-combined.svg",
        };
        trial.file().replace(".svg", suffix)
    }
}

struct Spot {
    label: String,
    crop: String,
    changed: bool,
}
struct Proof {
    original: String,
    trial: String,
    document: String,
    marks: Vec<Spot>,
    substitutions: usize,
}

fn proof(text: &str, store: &dyn GlyphStore, trial: Trial, scope: Scope) -> Result<Proof, String> {
    let doc = parse_kage_doc(text).map_err(|e| format!("原稿を確認してください。{e}"))?;
    let plain = text.replace('\n', "$");
    let source = moji_kage_format::parse_kage(&plain);
    if source.len() != doc.entries.len() {
        return Err("展開できない行があります。原稿を確認してください。".into());
    }
    let expanded = expand_kage(store, &plain, 12);
    if !expanded.missing_refs.is_empty()
        || !expanded.cycle_refs.is_empty()
        || expanded.truncated_depth
    {
        return Err(
            "未解決の部品または循環参照があります。依存する原稿を確認してください。".into(),
        );
    }
    if expanded.strokes.is_empty()
        || expanded.strokes.iter().any(|s| {
            s.all_points()
                .iter()
                .any(|p| !p.x.is_finite() || !p.y.is_finite())
        })
    {
        return Err("描画できる画と座標を確認してください。".into());
    }
    let params = MinchoParams::default();
    let analysis = optical::analyze(&expanded.strokes, &params);
    let weights;
    let pressure = match trial {
        Trial::Light | Trial::Medium => {
            weights = optical::Pen::parse(optical::WEIGHTS)?;
            if trial == Trial::Light {
                Pressure::Light(&weights)
            } else {
                Pressure::Medium(&weights)
            }
        }
        _ => Pressure::Regular,
    };
    let pen = if trial == Trial::Wide {
        finish::Pen::bundled_wide()
    } else {
        finish::Pen::bundled_book()
    };
    let mut layers = pressure.layers(&analysis, &params, Treatment::Balanced);
    let original = to_svg_path(&optical::assembled(&layers));
    let marks = match scope {
        Scope::Terminals => {
            pen.apply_for_print(&analysis, &mut layers, pressure.coordinate(), Mode::Context)?
        }
        Scope::Both => {
            pen.apply_with_feet(&analysis, &mut layers, pressure.coordinate(), Mode::Context)?
        }
        Scope::Feet => {
            use finish::feet::{Feet, Hand};
            let hand = if trial == Trial::Wide {
                Hand::Wide
            } else {
                Hand::Book
            };
            Feet::bundled().apply(
                &analysis,
                &mut layers,
                hand,
                pressure.coordinate(),
                Mode::Context,
            )?
        }
    }
    .into_iter()
    .map(|m| {
        let end = expanded.strokes[m.index].end_point();
        let role = ["鱗", "左払い", "右払い", "はね", "囲みの左下", "囲みの右下"]
            .get(m.kind)
            .copied()
            .unwrap_or("筆端");
        let reason = match m.decision {
            Decision::Changed => "変更",
            Decision::Paper => "内白",
            Decision::Gap => "間隔",
            Decision::Contact => "接触",
            Decision::Fold => "折り返し",
            Decision::Bounds => "字面",
            Decision::NoCut => "継ぎ目",
            Decision::Unsupported => "対象外",
        };
        let changed = m.decision == Decision::Changed;
        let label = format!(
            "{}画目の{role}・{reason}{}",
            m.index + 1,
            if changed { "" } else { "で保留" }
        );
        Spot {
            label,
            changed,
            crop: format!("{} {} 60 60", end.x - 30., end.y - 30.),
        }
    })
    .collect();
    let final_path = optical::assembled(&layers);
    Ok(Proof {
        original,
        marks,
        substitutions: expanded.substitutions.len(),
        trial: to_svg_path(&final_path),
        document: to_svg_document(&final_path, 800.),
    })
}

#[component]
pub fn InkProof(state: EditorState) -> impl IntoView {
    let modal = NodeRef::<leptos::html::Dialog>::new();
    let open = RwSignal::new(false);
    let selection = RwSignal::new(Trial::Regular);
    let scope = RwSignal::new(Scope::Terminals);
    let show = move |_| {
        if let Some(el) = modal.get_untracked()
            && el.show_modal().is_ok()
        {
            selection.set(Trial::Regular);
            scope.set(Scope::Terminals);
            open.set(true);
        }
    };
    view! {
        <button class="ink-trigger" aria-haspopup="dialog"
            disabled=move || state.font_style.get() != FontStyle::Mincho
            title="文選KAGE明朝の原稿で、学習した筆端を比較"
            on:click=show>"筆端の試し刷り"</button>
        <dialog class="ink-proof" aria-labelledby="ink-title"
            node_ref=modal on:close=move |_| open.set(false)>
            <header>
                <h2 id="ink-title">"筆端の試し刷り"</h2>
                <button autofocus on:click=move |_| if let Some(el) = modal.get_untracked() {el.close();}>"閉じる"</button>
            </header>
            <p>"編集中の原稿を同じ太さで描き比べます。原稿・評価・通常の出力は変わりません。"</p>
            <div class="ink-tabs" role="group" aria-label="筆端と太さ">
                {[Trial::Light, Trial::Regular, Trial::Medium, Trial::Wide].into_iter().map(|t| view! {
                    <button class:active=move || t == selection.get()
                        aria-pressed=move || (t == selection.get()).to_string()
                        on:click=move |_| selection.set(t)>{format!("{}　{}", t.pen(), t.label())}</button>
                }).collect_view()}
            </div>
            <div class="ink-tabs" role="group" aria-label="比べる箇所">
                {[Scope::Terminals,Scope::Feet,Scope::Both].into_iter().map(|s|view!{
                    <button class:active=move || s==scope.get()
                        aria-pressed=move || (s==scope.get()).to_string()
                        on:click=move |_|scope.set(s)>{s.label()}</button>
                }).collect_view()}
            </div>
            <Show when=move || open.get()>
                {move || {
                    let trial = selection.get();
                    let store = state.component_store.get();
                    let profile = state.resolved_parts_profile();
                    let profiled = ProfiledGlyphStore::new(&store, profile.as_ref());
                    let region=scope.get();
                    match proof(&state.kage_text.get(), &profiled, trial,region) {
                        Err(e) => view! {<p role="alert">{e}</p>}.into_any(),
                        Ok(result) => comparison(result, trial,region).into_any(),
                    }
                }}
            </Show>
        </dialog>
    }
}

fn comparison(proof: Proof, trial: Trial, scope: Scope) -> impl IntoView {
    let focus = RwSignal::new(None::<usize>);
    let crops = StoredValue::new(
        proof
            .marks
            .iter()
            .map(|s| s.crop.clone())
            .collect::<Vec<_>>(),
    );
    let view_box = move || {
        focus
            .get()
            .and_then(|i| crops.with_value(|boxes| boxes.get(i).cloned()))
            .unwrap_or_else(|| "0 0 200 200".into())
    };
    let changed = proof.marks.iter().filter(|m| m.changed).count();
    let status = format!(
        "変更 {}か所　保留 {}か所　部品置換 {}件",
        changed,
        proof.marks.len() - changed,
        proof.substitutions
    );
    let save = move |_| {
        trigger_file_download(
            &scope.file(trial),
            "image/svg+xml;charset=utf-8",
            &proof.document,
        )
    };
    view! {
        <div class="ink-sheet">
            {[(format!("{}　従来の筆端", trial.label()), proof.original),
            (format!("{}　{} の筆端", trial.label(), trial.pen()), proof.trial)].into_iter().map(|(label, path)| view!{
                <figure>
                    <figcaption>{label.clone()}</figcaption>
                    <svg role="img" aria-label=label viewBox=view_box>
                        <path d=path fill="#161d26" fill-rule="nonzero" />
                    </svg>
                </figure>
            }).collect_view()}
        </div>
        <div class="ink-caption">
            <span aria-live="polite">{status}</span>
            <button on:click=save>"試作 SVG を保存"</button>
        </div>
        <p>{if proof.marks.is_empty() {"この原稿に対象の筆端はありません。"} else {"展開後の画を選ぶと、同じ位置を拡大できます。保留した画は従来のままです。"}}</p>
        <div class="ink-tabs" role="group" aria-label="拡大位置">
            <button class:active=move || focus.get().is_none()
                aria-pressed=move || focus.get().is_none().to_string()
                on:click=move |_| focus.set(None)>"全体"</button>
            {proof.marks.into_iter().enumerate().map(|(i, mark)| view! {
                <button class:ink-held=!mark.changed class:active=move || focus.get()==Some(i)
                    aria-pressed=move || (focus.get()==Some(i)).to_string()
                    on:click=move |_| focus.set(Some(i))>{mark.label}</button>
            }).collect_view()}
        </div>
        <p class="ink-note">{if scope==Scope::Terminals{"画どうしの接触や内白を検査しています。"}else{"囲みの下の画との間隔を検査します。縦画を短くすると、囲みの外の白が開くことがあります。"}} "原資料や出力フォントとの照合、異体字の検査は未実施です。"</p>
    }
}
