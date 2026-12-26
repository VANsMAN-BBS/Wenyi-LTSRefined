fn main() {
    println!("cargo:rerun-if-env-changed=WENYI_DESKTOP_VERSION");
    println!("cargo:rerun-if-env-changed=WENYI_BUILD_PYTHON_VERSION");
    println!("cargo:rerun-if-env-changed=WENYI_BUILD_TAG");
    println!("cargo:rerun-if-env-changed=TAURI_CONFIG");
    // Direct cargo run/test must use the same identity as the packaging launcher.
    let root = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("../..");
    // Observe tracked sources, not ignored workspaces, book data or build caches.
    let tracked = std::process::Command::new("git")
        .args(["ls-files", "-z"])
        .current_dir(&root)
        .output()
        .expect("Git is required for Desktop builds");
    assert!(tracked.status.success(), "Cannot enumerate tracked sources");
    for file in String::from_utf8_lossy(&tracked.stdout).split('\0') {
        if !file.is_empty() {
            println!("cargo:rerun-if-changed={}", root.join(file).display());
        }
    }
    for name in ["HEAD", "index", "refs", "packed-refs"] {
        let location = std::process::Command::new("git")
            .args(["rev-parse", "--path-format=absolute", "--git-path", name])
            .current_dir(&root)
            .output()
            .expect("Cannot locate Git metadata");
        assert!(location.status.success(), "Cannot locate Git metadata");
        println!(
            "cargo:rerun-if-changed={}",
            String::from_utf8_lossy(&location.stdout).trim()
        );
    }
    let (version, python_version) = application_versions(&root);
    let mut config: serde_json::Value =
        serde_json::from_str(&std::env::var("TAURI_CONFIG").unwrap_or_else(|_| "{}".into()))
            .expect("Invalid TAURI_CONFIG");
    println!("cargo:rustc-env=WENYI_DESKTOP_VERSION={version}");
    println!("cargo:rustc-env=WENYI_BUILD_PYTHON_VERSION={python_version}");
    config["version"] = version.into();
    let config = config.to_string();
    std::env::set_var("TAURI_CONFIG", &config);
    println!("cargo:rustc-env=TAURI_CONFIG={config}");
    tauri_build::try_build(
        tauri_build::Attributes::new()
            .windows_attributes(tauri_build::WindowsAttributes::new().app_manifest(APP_MANIFEST)),
    )
    .expect("failed to run tauri-build");
}

/// The launcher supplies both forms from one Git identity. Direct Cargo builds
/// resolve the same pair themselves; do not mix either form with a stale override.
fn application_versions(root: &std::path::Path) -> (String, String) {
    let versions = match (
        std::env::var("WENYI_DESKTOP_VERSION"),
        std::env::var("WENYI_BUILD_PYTHON_VERSION"),
    ) {
        (Ok(native), Ok(python)) => (native, python),
        (Err(std::env::VarError::NotPresent), Err(std::env::VarError::NotPresent)) => {
            let output = std::process::Command::new("uv")
                .args([
                    "run",
                    "--no-project",
                    "--with",
                    "hatch-vcs",
                    "python",
                    "scripts/release/release_version.py",
                ])
                .current_dir(root)
                .output()
                .expect("uv is required to resolve the Git application version");
            assert!(
                output.status.success(),
                "Cannot resolve application version: {}",
                String::from_utf8_lossy(&output.stderr)
            );
            let identity: serde_json::Value =
                serde_json::from_slice(&output.stdout).expect("Invalid version helper response");
            let get = |key: &str| {
                identity[key]
                    .as_str()
                    .expect("Missing version in helper response")
                    .to_owned()
            };
            (get("version"), get("python"))
        }
        _ => {
            panic!("WENYI_DESKTOP_VERSION and WENYI_BUILD_PYTHON_VERSION must be supplied together")
        }
    };
    for version in [&versions.0, &versions.1] {
        assert!(
            !version.is_empty()
                && version
                    .bytes()
                    .all(|b| b.is_ascii_alphanumeric() || matches!(b, b'.' | b'+' | b'-')),
            "Invalid application version"
        );
    }
    versions
}


/// The Windows application manifest embedded in the executable.
///
/// `longPathAware` is what makes the process use the extended-length path rules
/// instead of the legacy 260-character limit. Without it, a path that Python can
/// open through the extended-length prefix is still refused by every Win32 call the
/// native side makes, so a deep workspace would work in one layer and fail in
/// the other.
///
/// The Common-Controls v6 dependency is kept verbatim from the manifest
/// `tauri-build` ships by default: without it the file dialogs fall back to the
/// legacy control set and lose their modern layout.
const APP_MANIFEST: &str = r#"<assembly xmlns="urn:schemas-microsoft-com:asm.v1" manifestVersion="1.0">
  <dependency>
    <dependentAssembly>
      <assemblyIdentity
        type="win32"
        name="Microsoft.Windows.Common-Controls"
        version="6.0.0.0"
        processorArchitecture="*"
        publicKeyToken="6595b64144ccf1df"
        language="*"
      />
    </dependentAssembly>
  </dependency>
  <application xmlns="urn:schemas-microsoft-com:asm.v3">
    <windowsSettings>
      <longPathAware xmlns="http://schemas.microsoft.com/SMI/2016/WindowsSettings">true</longPathAware>
    </windowsSettings>
  </application>
</assembly>
"#;
