//! Test-only executable copied to the exact Console checkout's examples/.
//! Calls real Router and reads actual accepted in-memory observation after
//! each isolated sequential request. Not a production capture hook.
#![forbid(unsafe_code)]
#[path = "../src/adapters.rs"] mod adapters;
#[path = "../src/model.rs"] mod model;
#[path = "../src/model_import.rs"] mod model_import;
#[path = "../src/module_manager.rs"] mod module_manager;
#[path = "../src/boot_manager.rs"] mod boot_manager;
#[path = "../src/host_inventory.rs"] mod host_inventory;
#[path = "../src/imu.rs"] mod imu;
#[path = "../src/peripherals.rs"] mod peripherals;
#[path = "../src/routes.rs"] mod routes;
#[path = "../src/state.rs"] mod state;

use axum::{body::{Body, to_bytes}, http::{Request, StatusCode}};
use serde::Deserialize;
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::io::{self, Read};
use tower::ServiceExt;

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Case { body: String, authorized: bool, content_type: String }

#[tokio::main(flavor = "current_thread")]
async fn main() {
    // All credentials and source claims in this disposable process are fixtures.
    let token = "synthetic-test-token-not-a-real-secret";
    std::env::set_var("CONSOLE_IMU_INGEST_TOKEN", token);
    std::env::set_var("CONSOLE_IMU_ALLOWED_ROBOT_IDS", "paky-01");
    let base = concat!(env!("CARGO_MANIFEST_DIR"), "/../../.github/fixtures/");
    let directory = std::env::var("RI_PAIR_TEMP").expect("isolated temporary directory required");
    let state = state::AppState::from_files_with_data(
        &format!("{base}robots.json"), &format!("{base}modules.json"), &directory
    ).expect("fixture registry");
    let app = routes::router(state.clone());
    let mut rx = state.stream.subscribe();
    let mut bytes = Vec::new();
    io::stdin().take(131073).read_to_end(&mut bytes).unwrap();
    assert!(bytes.len() <= 131072);
    let cases: Vec<Case> = serde_json::from_slice(&bytes).unwrap();
    assert!(!cases.is_empty() && cases.len() <= 16);
    let mut output: Vec<Value> = Vec::new();
    let mut ordinal = 0u64;
    for case in cases {
        assert!(case.body.len() <= 8192);
        let before = serde_json::to_value(&*state.imu_latest.read().await).unwrap();
        let body_sha256 = format!("{:x}", Sha256::digest(case.body.as_bytes()));
        let body_size = case.body.len();
        let request = Request::builder().method("POST").uri("/api/v1/imu/observations")
            .header("content-type", case.content_type)
            .header("x-openrgd-imu-token", if case.authorized { token } else { "wrong" })
            .body(Body::from(case.body)).unwrap();
        let response = app.clone().oneshot(request).await.unwrap();
        let status = response.status();
        if status != StatusCode::ACCEPTED {
            assert_eq!(before, serde_json::to_value(&*state.imu_latest.read().await).unwrap());
            assert!(matches!(rx.try_recv(), Err(tokio::sync::broadcast::error::TryRecvError::Empty)));
            output.push(json!({"status":status.as_u16()}));
            continue;
        }
        let reply: Value = serde_json::from_slice(&to_bytes(response.into_body(),4096).await.unwrap()).unwrap();
        assert_eq!(reply, json!({"accepted":true,"schema_version":imu::OBSERVATION_SCHEMA,"actuation_enabled":false}));
        let observation = state.imu_latest.read().await.get("paky-01").unwrap().clone();
        let actual = serde_json::to_value(&observation).unwrap();
        let frame = rx.try_recv().expect("actual existing fan-out");
        assert_eq!(frame.event_type, "imu");
        assert_eq!(frame.data, actual);
        assert!(matches!(rx.try_recv(), Err(tokio::sync::broadcast::error::TryRecvError::Empty)));
        let get = app.clone().oneshot(Request::builder().uri("/api/v1/robots/paky-01/imu")
            .body(Body::empty()).unwrap()).await.unwrap();
        assert_eq!(get.status(),StatusCode::OK);
        let latest: Value = serde_json::from_slice(&to_bytes(get.into_body(),4096).await.unwrap()).unwrap();
        assert_eq!(latest,actual);
        let normalized = serde_json::to_string(&observation).unwrap();
        let normalized_sha256 = format!("{:x}",Sha256::digest(normalized.as_bytes()));
        ordinal += 1;
        output.push(json!({"status":202,"ordinal":ordinal,"body_size":body_size,
            "body_sha256":body_sha256,"normalized":normalized,"normalized_sha256":normalized_sha256}));
    }
    println!("{}",serde_json::to_string(&output).unwrap());
}
