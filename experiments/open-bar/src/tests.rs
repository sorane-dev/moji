use super::*;
const INK: &str = "1:12:13:46:32:46:168$1:2:2:46:32:154:32$1:22:23:154:32:154:168$1:2:0:46:98:150:98$1:2:2:46:168:154:168";

fn probe_value(request: Value) -> Value {
    serde_json::from_str(&probe(request.to_string().as_bytes())).unwrap()
}

#[test]
fn comparison_is_local_and_repeatable() {
    for w in -1..=1 {
        let request = json!({"kage":INK,"weight":w});
        let r = probe_value(request.clone());
        assert_eq!(r, probe_value(request));
        assert_eq!(r["layers"].as_array().unwrap().len(), 5);
        assert_eq!(r["rooms"].as_array().unwrap().len(), 1);
        assert_eq!(r["rooms"][0]["index"], 3);
        assert_eq!(r["layers"][3]["tail"], 0);
        for i in [0, 1] {
            let trial = &r["trials"][i][0];
            assert_eq!(trial["report"]["decision"], "Changed");
            assert!(
                trial["report"]["after"]["diameter"].as_f64().unwrap()
                    > trial["report"]["before"]["diameter"].as_f64().unwrap()
            );
            assert_ne!(r["pixels"][0], r["pixels"][i + 1]);
        }
        assert_ne!(r["trials"][0][0]["path"], r["trials"][1][0]["path"]);
        let connected = INK.replace("1:2:0:46:98:150", "1:2:2:46:98:154");
        let r = probe_value(json!({"kage":connected,"weight":w}));
        assert_eq!(r["rooms"], json!([]));
        assert_eq!(r["pixels"][0], r["pixels"][2]);
    }
}

#[test]
fn exact_refs_have_distinct_addresses() {
    let input = "99:0:0:3:2:95:197:part@3$99:0:0:105:2:197:197:part@3";
    let result = probe_value(
        json!({"kage":input,"weight":0,"deps":{"part@3":INK,"part":"1:0:0:13:41:84:41"}}),
    );
    assert_eq!(result["layers"].as_array().unwrap().len(), 10);
    for i in 0..2 {
        assert_eq!(
            result["layers"][i * 5 + 3]["route"],
            json!([{"part":"","field":i},{"part":"part@3","field":3}])
        );
    }
    let result = probe_value(json!({"kage":input,"weight":0,"deps":{"part":INK}}));
    assert!(result["error"].is_string());
}

#[test]
fn rejects_partial_expansions_and_non_finite_coordinates() {
    let reference = "99:0:0:0:0:200:200:x";
    for r in [
        json!({"kage":INK,"weight":2}),
        json!({"kage":INK,"weight":0,"guess":true}),
        json!({"kage":reference,"deps":{"x":reference},"weight":0}),
        json!({"kage":"1:0:0:NaN:16:160:16","weight":0}),
        json!({"kage":"1:0:0:0:0:1e80:160","weight":0}),
        json!({"kage":format!("{INK}$1:0:0:1:5"),"weight":0}),
        json!({"kage":"1:0:0:40:12:42:160$".repeat(97),"weight":0}),
    ] {
        let reply = probe_value(r);
        assert!(reply["error"].is_string() && reply.get("layers").is_none());
    }
    assert!(probe(&vec![b' '; MAX_BYTES + 1]).contains("128 KiB"));
}
