// Optional extension compiled beside the normal importer. Only the local
// worker can invoke this module. An edit record cannot name a module.
use moji_kage_engine::stroke_centerline;

thread_local! {
    static STOCK: RefCell<Vec<ExpandedStroke>> = const{ RefCell::new(Vec::new()) };
}

fn guideline(item: &ExpandedStroke) -> Vec<[f64; 2]> {
    let snap = |v: Point| Point::new((v.x*100.).round()/100., (v.y*100.).round()/100.);
    let mut vec: Vec<Point> = vec![];
    for op in stroke_centerline(item).elements().iter().copied() {
        let start = vec.last().copied().unwrap_or(Point::ORIGIN);
        match op {
            PathEl::LineTo(p) | PathEl::MoveTo(p) => vec.push(snap(p)),
            PathEl::QuadTo(a, b) => {
                let (a, b) = (snap(a),snap(b));
                for j in 1..=24 {
                    let t = j as f64 / 24.;
                    vec.push(start.lerp(a,t).lerp(a.lerp(b,t),t));
                }
            },
            PathEl::CurveTo(a, b, c) => {
                let (a,b,c)=(snap(a),snap(b),snap(c));
                for j in 1..=24 {
                    let t = j as f64 / 24.;
                    let mid = a.lerp(b,t);
                    vec.push(start.lerp(a,t).lerp(mid,t).lerp(mid.lerp(b.lerp(c,t),t),t));
                }
            },
            PathEl::ClosePath => (),
        }
    }
    if vec.is_empty(){return vec![[0.5,0.5];7]}
    let mut lens = vec![0.];
    for z in vec.windows(2){
        lens.push(lens.last().unwrap() + z[0].distance(z[1]));
    }
    (0..7).map(|k|{
        let d = lens.last().unwrap()*k as f64/6.;
        let j = lens.partition_point(|s| *s <= d).saturating_sub(1);
        let p = if j+1 == vec.len() {vec[j]} else {
            vec[j].lerp(vec[j+1],(d-lens[j])/(lens[j+1]-lens[j]).max(1e-10))
        };
        [p.x/200.,p.y/200.]
    }).collect()
}

fn parse_stock(bytes: &[u8]) -> Check<Value> {
    let text=std::str::from_utf8(bytes).map_err(|_| "骨格は UTF-8 で指定してください。")?;
    let (id, store)=bundle(text)?;
    let mut budget = MAX_NODES;
    visit(&store, &id, &mut HashSet::new(), &mut budget)?;
    let glyph=expand_glyph(&store,&id,12);
    if glyph.truncated_depth || !glyph.missing_refs.is_empty() ||
       glyph.strokes.is_empty() || glyph.strokes.len()>MAX_MARKS ||
       glyph.strokes.iter().flat_map(|s|s.all_points()).any(|p|!(p.x.abs()<=430. && p.y.abs()<=430.)){
        return Err("骨格の画数・依存部品・座標を確認してください。".into())
    }
    let lines: Vec<_> = glyph.strokes.iter().map(|s|{
        let kind=match s.kind(){
            StrokeKind::Straight=>0, StrokeKind::QuadCurve=>1, StrokeKind::VertSweep=>2,
            StrokeKind::Bend=>3, StrokeKind::CubicCurve=>4, StrokeKind::OtsuCurve=>5,
        };
        json!([kind,s.head().raw,s.tail().raw,guideline(s),guide(s)])
    }).collect();
    STOCK.with_borrow_mut(|s| *s=glyph.strokes);
    Ok(json!(lines))
}

fn stage_stock(bytes: &[u8], sans: bool, levels: usize) -> Check<Value> {
    let w:Vec<[f64;2]>=serde_json::from_slice(bytes).map_err(|_|"線の太さを読めません。")?;
    if levels==0 || levels>10 || w.iter().flatten().any(|q|!(-1.0..=2.0).contains(q)){
        return Err("線の太さを確認してください。".into())
    }
    let mp:MinchoParams=serde_json::from_str(include_str!("mincho-v6.json")).map_err(|_|"明朝の設定")?;
    let gp:GothicParams=serde_json::from_str(include_str!("gothic-v4.json")).map_err(|_|"ゴシックの設定")?;
    STOCK.with_borrow(|strokes| {
        if w.len()!=strokes.len() || w.is_empty(){return Err("画数が違います。".into())}
        let mut drafts=vec![];
        for j in 0..=levels{
            let t = j as f64 / levels as f64;
            let mut row=vec![];
            for (i,p) in w.iter().enumerate(){
                let dv=t*6.5*p[0];
                let dh=t*4.8*p[1];
                let paths=if sans{
                    let mut params=gp;
                    let v=(1.+dv/params.vert_half_w).max(0.48);
                    params.vert_half_w*=v;
                    params.horiz_half_w*= (1.+dh/params.horiz_half_w).max(0.48);
                    params.curve_half_w*=v;
                    render_gothic_strokes_per_stroke(strokes, &GothicRenderOptions{ params,..Default::default() })
                }else{
                    let mut params=mp;
                    let v=(1.+dv/params.vert_half_w).max(0.48);
                    params.vert_half_w*=v;
                    params.horiz_half_w*=(1.+dh/params.horiz_half_w).max(0.48);
                    params.curve_half_w*=v;
                    params.dot_start_w*=v;
                    params.dot_end_w*=v;
                    params.right_sweep_start_w*=v;
                    params.right_sweep_max_w*=v;
                    render_strokes_per_stroke(strokes, &RenderOptions{params,..Default::default()})
                }.map_err(|e|e.to_string())?;
                let value=outlines(&paths[i]).ok().filter(|p|!p.is_empty());
                if j==0 && value.is_none(){return Err("一画目から順に骨格を確認してください。".into())}
                row.push(value);
            }
            drafts.push(row)
        }
        Ok(json!(drafts))
    })
}

#[unsafe(no_mangle)]
pub extern "C" fn stocks(sans:usize, levels:usize)->*const u8 {
    BUFFER.with_borrow_mut(|b|{
        let r=if levels==0 {parse_stock(b)} else{stage_stock(b,sans>0,levels)};
        *b=serde_json::to_vec(&r.unwrap_or_else(|msg|json!({"error":msg}))).unwrap();
        b.as_ptr()
    })
}
