// The app's own commands are declared here, so each gets an `allow-<name>`
// permission and the capability file can grant them one by one. A command not
// listed here cannot be granted, and one not granted cannot be called (D61).
const COMMANDS: &[&str] = &[
    "engine_info",
    "history",
    "run_lines",
    "why",
    "start",
    "plan",
    "approve",
    "edit",
    "cancel",
    "stop",
    "undo",
    "recover",
    "settings_get",
    "settings_set_mode",
    "follow_events",
    "setup_check",
    "setup_pull_status",
    "setup_pull_start",
    "cloud_get",
    "cloud_set",
    "cloud_key_set",
    "cloud_key_remove",
    "cloud_models",
];

fn main() {
    // On Windows the manifest is embedded by the linker into every binary,
    // tests included (see windows-app-manifest.xml), instead of by tauri-build
    // into the app alone.
    let windows = tauri_build::WindowsAttributes::new_without_app_manifest();
    tauri_build::try_build(
        tauri_build::Attributes::new()
            .windows_attributes(windows)
            .app_manifest(tauri_build::AppManifest::new().commands(COMMANDS)),
    )
    .expect("failed to run the tauri build script");

    let target = std::env::var("TARGET").unwrap_or_default();
    if target.contains("windows") && target.contains("msvc") {
        let manifest = std::path::Path::new(&std::env::var("CARGO_MANIFEST_DIR").unwrap())
            .join("windows-app-manifest.xml");
        println!("cargo:rerun-if-changed={}", manifest.display());
        println!("cargo:rustc-link-arg=/MANIFEST:EMBED");
        println!("cargo:rustc-link-arg=/MANIFESTINPUT:{}", manifest.display());
    }
}
