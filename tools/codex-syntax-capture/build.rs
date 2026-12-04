use sha2::{Digest, Sha256};
use std::{fs, path::Path};

fn main() {
    println!("cargo:rerun-if-changed=upstream.json");
    let manifest: serde_json::Value =
        serde_json::from_slice(&fs::read("upstream.json").expect("read upstream source pin"))
            .expect("parse upstream source pin");
    for file in manifest["files"].as_array().expect("pinned source files") {
        let path = file["path"].as_str().expect("pinned file path");
        assert!(
            Path::new(path).starts_with("vendor"),
            "vendor path required"
        );
        println!("cargo:rerun-if-changed={path}");
        let content = fs::read(path).expect("read pinned upstream source");
        let actual = format!("{:x}", Sha256::digest(content));
        assert_eq!(
            actual,
            file["sha256"].as_str().expect("source digest"),
            "upstream source digest differs: {path}"
        );
    }
}
