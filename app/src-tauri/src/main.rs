// Fabric Desktop shell: hosts the UI and forwards calls to the Python sidecar,
// which does all data work on this machine.
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::collections::{BTreeMap, VecDeque};
use std::io::{BufRead, BufReader, Read, Write};
use std::path::{Path, PathBuf};
use std::process::{Child, ChildStdin, ChildStdout, Command, Stdio};
use std::sync::atomic::{AtomicBool, AtomicU64, Ordering};
use std::sync::{Arc, Mutex};

use serde_json::{json, Value};
use tauri::webview::{NewWindowResponse, WebviewBuilder};
use tauri::{Emitter, LogicalPosition, LogicalSize, Manager, Url, WebviewUrl};

mod ai_signin;
mod crash;
mod deep_link;
mod disk_space;
mod engine_folder;
mod engine_patch;
mod exe_name;
mod folder_pick;
mod policy_file;
mod policy_registry;
mod policy_trust;
mod replies;
mod signature;
mod ssms_link;
mod update_guard;
mod view_guard;
mod vscode_link;
mod watchdog;
mod win_proxy;
use watchdog::Reply;

const SIDECAR_EXITED: &str = "The Python sidecar stopped. It will restart on the next action.";
const SIDECAR_STUCK: &str = "The engine stopped answering, so KratosForge restarted it.";

/// Startup check and updater, run with the user's Python before the sidecar starts.
const UPDATER: &str = include_str!("updater.py");

/// The main commit this exe was built from; empty for local builds, which skip updates.
const BUILD_COMMIT: &str = env!("FABRIC_BUILD_COMMIT");

/// The app (client) ID CI built in; the sidecar uses it unless policy or Settings name another.
const BUILTIN_CLIENT_ID: &str = env!("FABRIC_BUILTIN_CLIENT_ID");
/// The SHA-256 of this build's own engine zip and engine update zip, which CI builds before the
/// exe and bakes in (build.rs); empty in local builds. The engine for this build must match them
/// wherever it was downloaded from, so a changed copy on GitHub or in IT's own folder
/// (engine_download_url) is refused even with a version.json made to match it.
const BUILD_ENGINE_SHA256: &str = env!("FABRIC_BUILD_ENGINE_SHA256");
const BUILD_ENGINE_UPDATE_SHA256: &str = env!("FABRIC_BUILD_ENGINE_UPDATE_SHA256");

/// Reads one key of a settings file's text; None when the text isn't JSON or the key is missing.
fn setting(text: &str, key: &str) -> Option<String> {
    let value: Value = serde_json::from_str(text.trim_start_matches('\u{feff}')).ok()?;
    value.get(key)?.as_str().map(str::to_owned)
}

/// The organization's policy file (%ProgramData%\FabricDesktop\policy.json), or when it can't be
/// read, the last copy the sidecar could read (policy_file.rs), with Group Policy's values laid over
/// it (policy_registry.rs); empty for no policy.
fn policy_text() -> String {
    let file = match std::env::var_os("ProgramData") {
        Some(dir) => policy_file::text(&PathBuf::from(dir).join("FabricDesktop").join("policy.json"),
                                       &data_dir().join("policy-last-good.json")),
        None => String::new(),
    };
    policy_registry::overlay(&file, &policy_registry::read())
}

/// Whether the app may update itself. An organization that rolls out builds itself sets
/// `"auto_update": false` in its policy file or Group Policy; only those can turn updates off.
fn auto_update_allowed() -> bool {
    policy_allows_updates(&policy_text())
}

/// Whether the app registers kratosforge:// links: only `"register_link_scheme": false` in the
/// policy file stops it.
fn policy_allows_link_scheme(text: &str) -> bool {
    let value: Value = serde_json::from_str(text.trim_start_matches('\u{feff}')).unwrap_or(Value::Null);
    value.get("register_link_scheme").and_then(Value::as_bool) != Some(false)
}

fn policy_allows_updates(text: &str) -> bool {
    let value: Value = serde_json::from_str(text.trim_start_matches('\u{feff}')).unwrap_or(Value::Null);
    value.get("auto_update").and_then(Value::as_bool) != Some(false)
}

/// Where IT keeps this build's engine, from `"engine_download_url"` in the policy file: an https
/// folder holding the files of this build's `build-*` release, copied unchanged, for networks that
/// can't reach GitHub. Used only with `"auto_update": false`, since only then is the engine one
/// known build; its version.json must still name this build (check_engine_build) and the zip must
/// match its checksum. Those checks come from the same folder, so the folder is trusted only as far
/// as the policy file: it is read from policy.json itself (never the per-user last good copy), and
/// only when a standard user couldn't have written that file or its folder (policy_trust).
fn engine_mirror() -> Option<String> {
    engine_mirror_state().unwrap_or_else(|why| {
        eprintln!("engine_download_url ignored, so the engine comes from GitHub: {why}");
        None
    })
}

/// The engine folder to use, or why a valid one in a managed policy file is ignored. The file's
/// permissions are checked before it is read, so what is read is what only administrators wrote.
/// Group Policy's `engine_download_url` is trusted the same way: only when the account running the
/// app couldn't change its key (policy_registry::admin_only).
fn engine_mirror_state() -> Result<Option<String>, String> {
    let file = std::env::var_os("ProgramData").map(|dir| PathBuf::from(dir).join("FabricDesktop").join("policy.json"));
    let file_trusted = file.as_deref().map_or(Err("there is no policy file".into()), policy_trust::admin_only);
    let registry_trusted = policy_registry::admin_only(&[]);
    let file_text = file.map(|f| std::fs::read_to_string(f).unwrap_or_default()).unwrap_or_default();
    mirror_state_from(policy_registry::read_checked(), &file_text, file_trusted, registry_trusted)
}

/// engine_mirror_state for Group Policy's values (`found`, or why they couldn't be read), the policy
/// file's text and whether only administrators could have written each: none when Group Policy can't
/// be read, whatever the file says.
fn mirror_state_from(found: Result<Vec<(String, policy_registry::Raw)>, String>, file_text: &str,
                     file_trusted: Result<(), String>, registry_trusted: Result<(), String>) -> Result<Option<String>, String> {
    let found = found.map_err(gp_unreadable)?;
    let text = policy_registry::overlay(file_text, &found);
    let trusted = if policy_registry::sets(&found, "engine_download_url") { registry_trusted } else { file_trusted };
    mirror_from(&text, trusted)
}

/// Why the engine's source is the built-in one when Group Policy can't be read: IT may have set
/// engine_download_url or engine_folder there to override the policy file, so neither the file's nor a
/// half-read Group Policy's is used.
fn gp_unreadable(why: String) -> String {
    format!("Group Policy couldn't be read ({why}), so only the built-in engine source is used")
}

/// Why IT's engine_folder isn't used, from Group Policy's read (`read`): Group Policy that can't be read
/// may have been set to override the policy file's folder, so the engine is kept in this app's own one.
/// None when it was read. Passed to the engine as FABRIC_DESKTOP_ENGINE_FOLDER_IGNORED, as
/// engine_download_url's reason is, so Settings > Help and about can say it (app_settings).
fn engine_folder_ignored_from<T>(read: Result<T, String>) -> Option<String> {
    read.err().map(|why| format!("Group Policy couldn't be read ({why}), so the engine is kept in this app's own folder"))
}

fn engine_folder_ignored() -> Option<String> {
    engine_folder_ignored_from(policy_registry::read_checked())
}

/// engine_mirror_state's rule for the policy's `text` (the file with Group Policy laid over it), given
/// whether only administrators could have written the source of `engine_download_url`: an engine
/// folder only with `"auto_update": false`, a valid address, and a trusted source; a valid address
/// from an untrusted source is why it is ignored.
fn mirror_from(text: &str, trusted: Result<(), String>) -> Result<Option<String>, String> {
    if policy_allows_updates(text) {
        return Ok(None);
    }
    match (policy_engine_url(text), trusted) {
        (Some(url), Ok(())) => Ok(Some(url)),
        (Some(_), Err(why)) => Err(why),
        (None, _) => Ok(None),
    }
}

/// `engine_download_url` when it is an https address with a host name and nothing else that could
/// change where it leads (no user name, query, fragment, backslash or space), without its trailing /.
fn policy_engine_url(text: &str) -> Option<String> {
    let value: Value = serde_json::from_str(text.trim_start_matches('\u{feff}')).ok()?;
    let url = value.get("engine_download_url")?.as_str()?.trim().trim_end_matches('/');
    let rest = url.strip_prefix("https://")?;
    let authority = rest.split('/').next().unwrap_or("");
    let (host, port) = authority.split_once(':').unwrap_or((authority, "443"));
    let port_ok = !port.is_empty() && port.len() <= 5 && port.bytes().all(|b| b.is_ascii_digit());
    let clean = url.is_ascii() && !url.bytes().any(|b| b.is_ascii_control() || b" ?#@\\%".contains(&b));
    (clean && port_ok && dns_name(host)).then(|| url.to_owned())
}

/// Extra hosts the Fabric view may open for sign-in: the organization's own identity provider
/// (AD FS, Okta, Ping, ...), from `"fabric_view_sign_in_hosts"` in the policy file or Group Policy.
/// Only those can set it, and only when the account running the app couldn't change them
/// (policy_registry::trusted_hosts); a missing or unreadable file means none (its last good copy isn't used),
/// and Group Policy that is there but can't be read means none from either source.
fn fabric_view_sign_in_hosts() -> Vec<String> {
    sign_in_hosts_state().0
}

/// The sign-in hosts, and why a source's were ignored ("" for none).
fn sign_in_hosts_state() -> (Vec<String>, String) {
    let path = std::env::var_os("ProgramData").map(|dir| PathBuf::from(dir).join("FabricDesktop").join("policy.json"));
    let file = path.as_deref().and_then(|p| std::fs::read_to_string(p).ok()).unwrap_or_default();
    let file_hosts = policy_sign_in_hosts(&file);
    let file_ok = if file_hosts.is_empty() { Ok(()) } else { path.as_deref().map_or(Err("there is no policy file".into()), policy_trust::admin_only) };
    let (found, unreadable) = policy_registry::read_all();
    let registry = policy_registry::sets(&found, "fabric_view_sign_in_hosts")
        .then(|| policy_sign_in_hosts(&policy_registry::overlay("", &found)));
    let registry_ok = if registry.is_some() { policy_registry::admin_only(&["fabric_view_sign_in_hosts"]) } else { Ok(()) };
    policy_registry::trusted_hosts(unreadable, file_hosts, file_ok, registry, registry_ok)
}

/// The valid entries of `fabric_view_sign_in_hosts`, lower-cased; invalid ones are skipped.
fn policy_sign_in_hosts(text: &str) -> Vec<String> {
    let value: Value = serde_json::from_str(text.trim_start_matches('\u{feff}')).unwrap_or(Value::Null);
    let Some(list) = value.get("fabric_view_sign_in_hosts").and_then(Value::as_array) else { return Vec::new() };
    list.iter().filter_map(Value::as_str).filter(|h| dns_name(h)).map(str::to_ascii_lowercase).collect()
}

/// An exact DNS host name: two or more labels of letters, digits and inner hyphens, each at most
/// 63 long, 253 in all, not ending in a number (so no IP address). No wildcard, scheme, port,
/// path, user name or trailing dot; a non-ASCII name must be given in its xn-- form.
fn dns_name(host: &str) -> bool {
    let labels: Vec<&str> = host.split('.').collect();
    host.len() <= 253
        && labels.len() >= 2
        && labels.iter().all(|l| {
            !l.is_empty() && l.len() <= 63 && !l.starts_with('-') && !l.ends_with('-')
                && l.bytes().all(|b| b.is_ascii_alphanumeric() || b == b'-')
        })
        && !labels.last().is_some_and(|l| l.bytes().all(|b| b.is_ascii_digit()))
}

#[cfg(test)]
mod policy_tests {
    use super::{engine_folder_ignored_from, mirror_state_from, policy_allows_link_scheme, policy_allows_updates, policy_engine_url, policy_registry};

    #[test]
    fn group_policy_that_cant_be_read_leaves_only_the_built_in_engine_source() {
        let file = r#"{"auto_update": false, "engine_download_url": "https://files.contoso.com/kf/"}"#;
        // Readable and not configured: the trusted file's folder is used.
        assert_eq!(mirror_state_from(Ok(Vec::new()), file, Ok(()), Ok(())), Ok(Some("https://files.contoso.com/kf".into())));
        // Unreadable (access denied, a damaged hive): never the file's folder, and the reason is given.
        let why = mirror_state_from(Err("Windows error 5 reading HKLM\\Software\\Policies\\KratosBI\\KratosForge".into()),
                                    file, Ok(()), Ok(())).unwrap_err();
        assert!(why.starts_with("Group Policy couldn't be read (") && why.contains("Windows error 5")
                && why.ends_with("so only the built-in engine source is used"), "{why}");
        // Readable and setting its own folder: Group Policy's, trusted by its key.
        let gp = vec![("engine_download_url".to_string(), policy_registry::Raw::Text("https://gp.contoso.com/e".into()))];
        assert_eq!(mirror_state_from(Ok(gp), file, Ok(()), Ok(())), Ok(Some("https://gp.contoso.com/e".into())));
    }

    #[test]
    fn group_policy_that_cant_be_read_gives_the_engine_folder_reason() {
        assert_eq!(engine_folder_ignored_from(Ok(Vec::<(String, policy_registry::Raw)>::new())), None);
        let why = engine_folder_ignored_from::<()>(Err("Windows error 5 reading HKLM\\Software\\Policies".into())).unwrap();
        assert!(why.starts_with("Group Policy couldn't be read (Windows error 5") &&
                why.ends_with("so the engine is kept in this app's own folder"), "{why}");
    }

    #[test]
    fn engine_download_url_is_an_https_folder_or_nothing() {
        let url = |v: &str| policy_engine_url(&format!(r#"{{"engine_download_url": {v}}}"#));
        assert_eq!(url(r#""https://files.contoso.com/kratosforge/build-1/""#).as_deref(),
                   Some("https://files.contoso.com/kratosforge/build-1"));
        assert_eq!(url(r#""https://files.contoso.com:8443/kf""#).as_deref(), Some("https://files.contoso.com:8443/kf"));
        for bad in [r#""http://files.contoso.com/kf""#, r#""\\\\server\\share""#, r#""file:///C:/kf""#,
                    r#""https://user:pw@files.contoso.com/kf""#, r#""https://files.contoso.com/kf?sig=x""#,
                    r#""https://files.contoso.com/kf#x""#, r#""https://10.0.0.5/kf""#, r#""https:///kf""#,
                    r#""https://files.contoso.com:/kf""#, r#""https://files.contoso.com/a b""#,
                    r#""https://files.contoso.com/%2e%2e""#, r#""https://files.contoso.com\\kf""#, "true", "[]"] {
            assert_eq!(url(bad), None, "{bad}");
        }
        assert_eq!(policy_engine_url("{}"), None);
        assert_eq!(policy_engine_url("not json"), None);
    }

    #[test]
    fn only_policy_false_stops_the_link_scheme() {
        assert!(policy_allows_link_scheme(""));
        assert!(policy_allows_link_scheme("{}"));
        assert!(policy_allows_link_scheme(r#"{"register_link_scheme": "false"}"#));
        assert!(!policy_allows_link_scheme(r#"{"register_link_scheme": false}"#));
    }

    #[test]
    fn only_policy_false_stops_updates() {
        assert!(policy_allows_updates(""));
        assert!(policy_allows_updates("{}"));
        assert!(policy_allows_updates("not json"));
        assert!(policy_allows_updates(r#"{"auto_update": "false"}"#));
        assert!(policy_allows_updates(r#"{"auto_update": true}"#));
        assert!(!policy_allows_updates(r#"{"auto_update": false}"#));
        assert!(!policy_allows_updates("\u{feff}{\"auto_update\": false}"));
    }

    #[test]
    fn sign_in_hosts_keep_only_exact_dns_names() {
        let text = r#"{"fabric_view_sign_in_hosts": [
            "adfs.contoso.com", "Contoso.Okta.com", "sso.login-1.example.co.uk", "xn--bcher-kva.example",
            "*.okta.com", "https://adfs.contoso.com", "adfs.contoso.com:443", "adfs.contoso.com/adfs/ls",
            "user@adfs.contoso.com", "adfs.contoso.com.", ".contoso.com", "localhost", "10.0.0.5",
            "-adfs.contoso.com", "adfs-.contoso.com", "adfs..contoso.com", "adfs contoso.com", "bücher.example",
            "", 42, null, ["adfs.contoso.com"]
        ]}"#;
        assert_eq!(
            super::policy_sign_in_hosts(text),
            ["adfs.contoso.com", "contoso.okta.com", "sso.login-1.example.co.uk", "xn--bcher-kva.example"]
        );
        assert!(super::dns_name(&format!("{}.com", "a".repeat(63))));
        assert!(!super::dns_name(&format!("{}.com", "a".repeat(64))));
        assert!(!super::dns_name(&format!("{}com", "a.".repeat(126))));
        assert_eq!(super::policy_sign_in_hosts("\u{feff}{\"fabric_view_sign_in_hosts\": [\"adfs.contoso.com\"]}"), ["adfs.contoso.com"]);
    }

    #[test]
    fn no_sign_in_hosts_from_a_missing_broken_or_wrongly_typed_file() {
        for text in ["", "not json", "{", "[]", "{}", r#"{"fabric_view_sign_in_hosts": "adfs.contoso.com"}"#,
                     r#"{"fabric_view_sign_in_hosts": {"host": "adfs.contoso.com"}}"#,
                     r#"{"fabric_view_sign_in_hosts": null}"#] {
            assert!(super::policy_sign_in_hosts(text).is_empty(), "{text}");
        }
    }
}

/// The release this PC updates from: "stable" or "latest" (the Preview channel).
fn release_tag() -> &'static str {
    if channel() == "preview" { "latest" } else { "stable" }
}

/// This PC's update channel, "stable" or "preview": the organization's policy file (or its last good
/// copy) with Group Policy laid over it wins over the Settings page, as in the sidecar's app_settings.py.
/// updater.py gets it from here (updater, FABRIC_DESKTOP_CHANNEL), since it can't read Group Policy.
fn channel() -> &'static str {
    let user = std::fs::read_to_string(data_dir().join("app-settings.json")).unwrap_or_default();
    channel_name(&policy_text(), &user)
}

/// channel's rule, the sidecar's (app_settings.load): a policy that sets `"channel"` decides, and one
/// that isn't "preview" or "stable" is Stable (the default), so updates follow what Settings shows;
/// with none, the person's "preview" or "stable"; anything else, or neither, is Stable.
fn channel_name(policy: &str, user: &str) -> &'static str {
    let known = |value: &str| if value == "preview" { "preview" } else { "stable" };
    match setting(policy, "channel").as_deref() {
        Some("") | None => {}
        Some(value) => return known(value),
    }
    setting(user, "channel").as_deref().map_or("stable", known)
}

/// Where release builds get their engine: Python with the sidecar and every package it
/// needs, built and (once a certificate is set up) code-signed by CI, so the PC's own
/// Python and its unsigned packages are not involved. The channel's release, or with
/// `"auto_update": false` only this build's own (update_guard::engine_tags).
fn engine_tags() -> Vec<String> {
    update_guard::engine_tags(!own_engine_only(), release_tag(), BUILD_COMMIT)
}

/// Whether this exe is Authenticode-signed (signature.rs), read once. A signature Windows won't
/// vouch for counts as signed, so the stricter rules hold.
fn signed_build() -> bool {
    static SIGNED: std::sync::OnceLock<bool> = std::sync::OnceLock::new();
    *SIGNED.get_or_init(|| std::env::current_exe().is_ok_and(|exe| !matches!(signature::signer(&exe), Ok(None))))
}

/// Whether only this exe's own engine may be installed and run: with `"auto_update": false`
/// (#418), and for a signed build. A signed build checks who signed each app update, and the
/// engine is code too: it runs only the engine whose checksum it was built with, so a new engine
/// only ever arrives inside a signed app update.
fn own_engine_only() -> bool {
    !auto_update_allowed() || signed_build()
}

/// Only this exe's own engine build when own_engine_only, never a newer one (#418).
fn check_engine_build(commit: &str) -> Result<(), String> {
    engine_build_allowed(commit, BUILD_COMMIT, own_engine_only, auto_update_allowed)
}

/// check_engine_build's rule for the engine build `commit`, in an app built from `own`. `own_only`
/// and `updates_allowed` are asked only when needed, in that order, as check_engine_build asks them.
fn engine_build_allowed(
    commit: &str,
    own: &str,
    own_only: impl FnOnce() -> bool,
    updates_allowed: impl FnOnce() -> bool,
) -> Result<(), String> {
    if !own_only() || commit.eq_ignore_ascii_case(own) {
        return Ok(());
    }
    if updates_allowed() {
        return Err(format!(
            "This signed build runs only its own engine (build {}), and the engine offered is build {}, so it wasn't \
             installed. The next app update brings its engine with it.",
            own.get(..7).unwrap_or(own),
            commit.get(..7).unwrap_or(commit)
        ));
    }
    Err(format!(
        "Your organization rolls out builds itself, and the engine offered is build {}, not this app's build {}, \
         so it wasn't installed. Ask IT for the current KratosForge exe.",
        commit.get(..7).unwrap_or(commit),
        own.get(..7).unwrap_or(own)
    ))
}

/// Whether a failed download means the release has no such file (curl --fail reports HTTP 404),
/// the one case where a Stable PC may fall back to the Preview engine: before anything has been
/// promoted there is no Stable release. A timeout, a stall or a server error is a failure to report,
/// never a reason to install the untested Preview engine instead.
fn missing_release_file(err: &str) -> bool {
    err.contains("returned error: 404")
}

/// The host the engine comes from: IT's own folder (engine_download_url) or GitHub.
fn download_host() -> String {
    mirror_host(engine_mirror())
}

/// The host of IT's engine folder `mirror`, or GitHub's without one (or when it has no host).
fn mirror_host(mirror: Option<String>) -> String {
    mirror
        .and_then(|folder| Url::parse(&folder).ok()?.host_str().map(str::to_string))
        .unwrap_or_else(|| "github.com".into())
}

/// Whether a failed download means the network didn't let curl through (offline, a host or proxy
/// that couldn't be reached, a timeout, a certificate or proxy refusal), as opposed to the server
/// answering with an error or a file that failed its checks.
fn network_failure(err: &str) -> bool {
    ["(5)", "(6)", "(7)", "(28)", "(35)", "(56)", "(60)", "(97)"].iter().any(|code| err.contains(&format!("curl: {code}")))
}

/// A failed engine download, after one line that says what to do when the network was the cause.
/// The original line stays in brackets for IT.
fn explain_download(err: &str, host: &str) -> String {
    let hint = if (err.contains("curl: (60)") || err.contains("curl: (35)")) && certificate_dates(err) {
        format!("HTTPS to {host} was refused because its certificate isn't valid at this PC's date and time. Check \
                 that Windows' date, time and time zone are right (Settings > Time & language > Set time automatically).")
    } else if err.contains("curl: (60)") {
        format!("HTTPS to {host} was refused because its certificate isn't trusted on this PC. If your network \
                 inspects HTTPS, ask IT to add its root certificate to Windows.")
    } else if err.contains("curl: (35)") {
        // A failed TLS handshake. On Windows this is often a certificate revocation check that can't
        // reach its list through the network, rather than an untrusted certificate.
        format!("HTTPS to {host} couldn't be set up: the certificate or its revocation check failed. If your \
                 network inspects HTTPS or blocks certificate revocation lists, ask IT to allow them.")
    } else if err.contains("curl: (5)") || err.contains("curl: (56)") || err.contains("curl: (97)") {
        "The proxy server refused the connection or couldn't be reached. KratosForge uses the proxy Windows is \
         set to, or HTTPS_PROXY; a proxy that asks for a Windows sign-in of its own (407) isn't supported."
            .into()
    } else if err.contains("curl: (28)") {
        format!("{host} didn't answer in time. If your network uses a proxy or a firewall, check that it allows \
                 {host}, then choose Retry.")
    } else if network_failure(err) {
        format!("This PC couldn't reach {host}. If it's offline, connect and choose Retry. If your network blocks \
                 {host}, ask IT to allow it, or to keep the engine on a server of your own (engine_download_url \
                 in the policy file).")
    } else {
        return err.to_string();
    };
    format!("{hint} ({err})")
}

/// Whether curl refused a certificate for its dates (expired or not valid yet), which a wrong PC clock
/// causes too: OpenSSL's words, and Schannel's codes and words on Windows.
fn certificate_dates(err: &str) -> bool {
    let low = err.to_ascii_lowercase();
    ["certificate has expired", "certificate is not yet valid", "not within its validity period", "sec_e_cert_expired",
     "cert_e_expired", "0x80090328", "0x800b0101"]
        .iter()
        .any(|t| low.contains(t))
}

fn release_file(tag: &str, file: &str) -> String {
    release_url(engine_mirror(), tag, file)
}

/// Where `file` of release `tag` is downloaded from: IT's engine folder `mirror` when there is one,
/// otherwise the GitHub release.
fn release_url(mirror: Option<String>, tag: &str, file: &str) -> String {
    match mirror {
        Some(folder) => format!("{folder}/{file}"),
        None => format!("https://github.com/KratosDataGod/KratosForge/releases/download/{tag}/{file}"),
    }
}

/// curl's last arguments for downloading `url`: the proxy Windows is set to, when no proxy
/// variable is (win_proxy.rs), then the address with a cache-busting query.
fn download_args(url: &str, nocache: impl std::fmt::Display) -> Vec<String> {
    let mut args = win_proxy::curl_args(url);
    args.push(format!("{url}?nocache={nocache}"));
    args
}

/// One of Windows' own tools (curl.exe, tar.exe, rundll32.exe) by its full path. By bare name,
/// Windows looks in this exe's folder first, so a curl.exe saved next to it (in Downloads, say)
/// would run instead.
fn system_tool(name: &str) -> PathBuf {
    let root = std::env::var_os("SystemRoot").unwrap_or_else(|| "C:\\Windows".into());
    PathBuf::from(root).join("System32").join(name)
}

/// The SHA-256 of a file, as lowercase hex.
fn sha256_file(path: &std::path::Path) -> Result<String, String> {
    use sha2::{Digest, Sha256};
    let mut file = std::fs::File::open(path).map_err(|e| e.to_string())?;
    let mut hasher = Sha256::new();
    let mut buf = vec![0u8; 1 << 20];
    loop {
        let n = file.read(&mut buf).map_err(|e| e.to_string())?;
        if n == 0 {
            break;
        }
        hasher.update(&buf[..n]);
    }
    Ok(hasher.finalize().iter().map(|b| format!("{b:02x}")).collect())
}

/// Checks a downloaded engine zip against its release's version.json, which CI writes after the
/// files: the zip's SHA-256 must be the one it gives. A release that gives none is refused (every
/// release CI publishes has one, so only a stripped or hand-made version.json lacks it). Returns
/// the build the release names, if any.
fn check_engine_zip(actual_sha256: &str, release: &Value) -> Result<Option<String>, String> {
    let commit = release["commit"].as_str().filter(|c| c.len() == 40 && c.bytes().all(|b| b.is_ascii_hexdigit()));
    match release["engine_sha256"].as_str() {
        Some(expected) if expected.eq_ignore_ascii_case(actual_sha256) => Ok(commit.map(str::to_owned)),
        Some(_) => Err("The engine download doesn't match the checksum its release gives, so it wasn't installed. \
             A new build may be being published; try again in a few minutes."
            .into()),
        None => Err("The engine's release gives no checksum for it, so it wasn't installed.".into()),
    }
}

/// Checks a downloaded zip of `build`'s engine against the checksum baked into this exe for its
/// own engine (BUILD_ENGINE_SHA256 or BUILD_ENGINE_UPDATE_SHA256). An engine of another build
/// (a self-updating PC moving to a newer one) or an exe built without one is checked only
/// against its release, as before, unless `strict` (a signed build): then only this exe's own
/// build with its pinned checksum is accepted.
fn check_pinned_engine(actual_sha256: &str, pinned: &str, build: Option<&str>, own_build: &str, strict: bool) -> Result<(), String> {
    let own = build.is_none_or(|b| b.eq_ignore_ascii_case(own_build));
    if strict && (!own || pinned.is_empty()) {
        return Err("This signed build runs only the engine it was built with, and this download isn't that engine, \
             so it wasn't installed."
            .into());
    }
    if pinned.is_empty() || !own || pinned.eq_ignore_ascii_case(actual_sha256) {
        return Ok(());
    }
    Err("The engine download isn't the engine this app was built with, so it wasn't installed. \
         Ask IT to copy this build's engine files again, unchanged."
        .into())
}

/// Release builds run the bundled engine; local builds, and anyone who sets
/// FABRIC_DESKTOP_PYTHON, use a Python of their own with the sidecar pip-installed.
fn bundled() -> bool {
    !BUILD_COMMIT.is_empty() && std::env::var_os("FABRIC_DESKTOP_PYTHON").is_none()
}

/// One folder per build: engine\<commit>\python.exe.
fn engine_root() -> PathBuf {
    data_dir().join("engine")
}

/// IT's engine folder (engine_folder.rs, Preview): None when the policy file doesn't set one,
/// otherwise this build's python.exe there or why it can't be used. The policy file's permissions
/// are checked before it is read, as for engine_download_url.
fn it_engine() -> Option<Result<PathBuf, String>> {
    if let Some(why) = engine_folder_ignored() {
        eprintln!("engine_folder ignored: {why}");
        return None;
    }
    let file = PathBuf::from(std::env::var_os("ProgramData")?).join("FabricDesktop").join("policy.json");
    let trusted = policy_trust::admin_only(&file);
    let text = std::fs::read_to_string(&file).ok()?;
    let checks = engine_folder::Checks {
        policy: trusted,
        engine: &policy_trust::admin_only_engine,
        ancestor: &policy_trust::admin_only_ancestor,
    };
    engine_folder::resolve(&text, policy_allows_updates(&text), BUILD_COMMIT, checks).transpose()
}

/// This build's engine, or failing that another build's, which can still run the
/// startup check that then updates this exe or the engine. A signed build runs only its own
/// (own_engine_only); a missing one is installed from this build's release. When IT keeps the
/// engine in a folder of its own, only that one, and none when it can't be used (install_engine
/// then says why).
fn engine_python() -> Option<PathBuf> {
    if !bundled() {
        return None;
    }
    pick_engine(it_engine, &engine_root(), BUILD_COMMIT, signed_build)
}

/// engine_python's choice in `root` for build `own`: IT's folder when `it` names one (and nothing
/// when that can't be used), else this build's engine, else (unless `signed`) another build's,
/// skipping hidden folders such as a download being unpacked. `it` and `signed` are asked only
/// when needed, in that order.
fn pick_engine(
    it: impl FnOnce() -> Option<Result<PathBuf, String>>,
    root: &Path,
    own: &str,
    signed: impl FnOnce() -> bool,
) -> Option<PathBuf> {
    if let Some(it) = it() {
        return it.ok();
    }
    let exact = root.join(own).join("python.exe");
    if exact.exists() {
        return Some(exact);
    }
    if signed() {
        return None;
    }
    std::fs::read_dir(root)
        .ok()?
        .flatten()
        .filter(|e| !e.file_name().to_string_lossy().starts_with('.'))
        .map(|e| e.path().join("python.exe"))
        .find(|p| p.exists())
}

/// Shown when no interpreter may be used: the engine is missing and this build won't
/// look for a `python` on PATH, which could run whichever one comes first (SH-10).
// Published builds install their engine before starting it, so this is a build with no engine to
// download (one not built from a published commit).
const NO_ENGINE: &str = "The KratosForge engine isn't installed, and this build has none to download. \
    Install a published build of KratosForge, or set FABRIC_DESKTOP_PYTHON to the full path \
    of a Python with the sidecar installed.";

/// Picks the interpreter that runs the sidecar and the startup check, from
/// `env_override` (FABRIC_DESKTOP_PYTHON), `engine` (this or another build's engine) and
/// `dev_fallback` (whether a bare `python` from PATH may be used: debug builds only).
///
/// Outside debug builds a bare name is never returned: the override must be an absolute
/// path, and with no override and no engine the answer is an error, not `python`.
fn choose_python(env_override: Option<&str>, engine: Option<PathBuf>, dev_fallback: bool) -> Result<String, String> {
    if let Some(path) = env_override.map(str::trim).filter(|p| !p.is_empty()) {
        if dev_fallback || std::path::Path::new(path).is_absolute() {
            return Ok(path.to_string());
        }
        return Err(format!(
            "FABRIC_DESKTOP_PYTHON is set to \"{path}\", which isn't a full path. \
             Set it to the full path of python.exe, or remove it to use the app's own engine."
        ));
    }
    if let Some(engine) = engine {
        return Ok(engine.to_string_lossy().into_owned());
    }
    if dev_fallback {
        return Ok("python".into());
    }
    Err(NO_ENGINE.into())
}

/// The interpreter that runs the sidecar and the startup check.
fn python() -> Result<String, String> {
    let env_override = std::env::var("FABRIC_DESKTOP_PYTHON").ok();
    choose_python(env_override.as_deref(), engine_python(), cfg!(debug_assertions))
}

/// `--run-schedule <id>`, how Task Scheduler starts a schedule that also runs while you're signed
/// out of Windows (PB-048). That task keeps the password Windows asked for, and changing it would
/// ask again, so it runs this exe, whose path an update doesn't change, rather than an engine
/// folder, which it does. The id is a schedule id (hex) and nothing else.
fn run_schedule_arg(args: &[String]) -> Option<&str> {
    match args {
        [_, flag, id] if flag == "--run-schedule" && (1..=32).contains(&id.len())
            && id.bytes().all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b)) => Some(id.as_str()),
        _ => None,
    }
}

/// The interpreter a scheduled run uses: pythonw.exe next to `python` when it is there, so no
/// console window opens, otherwise `python` itself.
fn schedule_interpreter(python: String) -> std::ffi::OsString {
    let pythonw = PathBuf::from(&python).with_file_name("pythonw.exe");
    if pythonw.exists() { pythonw.into_os_string() } else { python.into() }
}

/// Runs the current engine's `run-schedule`, windowless, in the task's working folder, and returns
/// its exit code for Task Scheduler's "last result". No window and no single-instance claim: an
/// open copy of the app isn't involved.
fn run_schedule(id: &str) -> i32 {
    let Ok(python) = python() else { return 2 };
    let mut cmd = Command::new(schedule_interpreter(python));
    cmd.args(["-m", "fabric_desktop.cli", "run-schedule", id])
        .env("FABRIC_DESKTOP_BUILTIN_CLIENT_ID", BUILTIN_CLIENT_ID)
        .envs(win_proxy::engine_env().iter().cloned())
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null());
    hide_window(&mut cmd);
    match cmd.status() {
        Ok(status) => status.code().unwrap_or(1),
        Err(e) => schedule_start_failed(e.raw_os_error()),
    }
}

fn hide_window(cmd: &mut Command) {
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        const CREATE_NO_WINDOW: u32 = 0x0800_0000;
        cmd.creation_flags(CREATE_NO_WINDOW);
    }
    #[cfg(not(windows))]
    let _ = cmd;
}

/// The app's own data folder, where the sidecar's log and the updater's working folder live.
fn data_dir() -> PathBuf {
    let dir = std::env::var_os("LOCALAPPDATA")
        .map(|d| PathBuf::from(d).join("FabricDesktop"))
        .unwrap_or_else(std::env::temp_dir);
    let _ = std::fs::create_dir_all(&dir);
    dir
}

/// What this PC remembers about each update channel (HD-022, update_guard.rs).
fn update_state() -> PathBuf {
    data_dir().join("update-state.json")
}

/// Written by a new exe once it has started, so the exe that updated to it can exit.
fn start_marker() -> PathBuf {
    data_dir().join("update-started")
}

fn unix_now() -> i64 {
    std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map(|d| d.as_secs() as i64).unwrap_or(0)
}

/// The build the exe that started this one updated to (`--updated-to <commit>`).
fn updated_to_arg() -> Option<String> {
    updated_to(&std::env::args().collect::<Vec<_>>())
}

/// The value after the first `--updated-to` in `args`, if there is one.
fn updated_to(args: &[String]) -> Option<String> {
    args.iter().position(|a| a == "--updated-to").and_then(|i| args.get(i + 1)).cloned()
}

/// Applies the release rule to the channel's version.json as the startup check reported it,
/// remembers what it accepted, and adds `refused` with the reason when it isn't accepted.
fn apply_release_rule(latest: &mut Value) {
    if BUILD_COMMIT.is_empty() || latest["commit"].as_str().is_none() {
        return;
    }
    let channel = release_tag();
    release_rule(latest, channel, &update_state(), unix_now());
}

/// The release rule itself: `channel` is the release this PC follows when the report names none,
/// `path` is update-state.json and `now` the Unix time.
fn release_rule(latest: &mut Value, channel: &str, path: &Path, now: i64) {
    let tag = latest["tag"].as_str().unwrap_or(channel).to_string();
    match update_guard::check_manifest(latest, update_guard::load_seen(path, &tag).as_ref(), now) {
        Ok(seen) => match update_guard::refused_as_failed(&seen.commit, &update_guard::failed_builds(path)) {
            None => {
                let _ = update_guard::remember(path, &tag, Some(&seen));
            }
            Some(reason) => {
                let _ = update_guard::remember(path, &tag, None);
                latest["refused"] = json!(reason);
            }
        },
        Err(reason) => {
            let _ = update_guard::remember(path, &tag, None);
            latest["refused"] = json!(reason);
        }
    }
}

/// Windows' answers when application control refuses to start a program: AppLocker or Software
/// Restriction Policies (ERROR_ACCESS_DISABLED_BY_POLICY), App Control for Business / WDAC
/// (ERROR_SYSTEM_INTEGRITY_POLICY_VIOLATION), and an unsigned file under a signing policy
/// (ERROR_INVALID_IMAGE_HASH).
const APP_CONTROL_BLOCKED: [i32; 3] = [1260, 4551, 577];

/// Why the engine's Python didn't start, in words that say what to do: application control is
/// named with the folder IT allows, and a missing file isn't called blocked (or the reverse).
fn python_failed(e: &std::io::Error) -> String {
    python_failed_for(e.raw_os_error(), &e.to_string(), python().ok(), engine_root, || it_engine().is_some())
}

/// python_failed's words for error `code` / `error`: the folder is that of `python` (the interpreter
/// it tried), else `root`'s, and `managed` says whether IT keeps the engine. `root` and `managed` are
/// asked only when needed, in that order, as python_failed asks them.
fn python_failed_for(
    code: Option<i32>,
    error: &str,
    python: Option<String>,
    root: impl FnOnce() -> PathBuf,
    managed: impl FnOnce() -> bool,
) -> String {
    let folder = python.and_then(|p| PathBuf::from(p).parent().map(|d| d.display().to_string()))
        .unwrap_or_else(|| root().display().to_string());
    let text = python_failed_text(code, error, &folder);
    if managed() { managed_engine_text(code, text) } else { text }
}

/// With IT's own engine folder the person can't delete or repair it, so a file that may have
/// changed (577) goes to IT, who copies the engine there again before allowing anything.
fn managed_engine_text(code: Option<i32>, text: String) -> String {
    if code != Some(577) {
        return text;
    }
    text.replacen(
        "close KratosForge, delete the folder",
        "ask IT to copy this build's engine into",
        1,
    )
    .replacen(", and start KratosForge again to download a fresh engine.", " again.", 1)
}

/// Why the engine didn't start. Application control's line stands on its own; anything else keeps
/// saying it was the engine.
fn engine_start_failed(e: &std::io::Error) -> String {
    engine_start_text(e.raw_os_error(), python_failed(e))
}

fn engine_start_text(code: Option<i32>, why: String) -> String {
    match code {
        Some(c) if APP_CONTROL_BLOCKED.contains(&c) => why,
        _ => format!("Could not start the Python sidecar: {why}"),
    }
}

/// A scheduled run's exit code when its engine couldn't be started: application control's own code,
/// so Task Scheduler's "Last Run Result" shows why (0x000004EC is AppLocker), and 1 for anything else.
fn schedule_start_failed(code: Option<i32>) -> i32 {
    match code {
        Some(c) if APP_CONTROL_BLOCKED.contains(&c) => c,
        _ => 1,
    }
}

fn python_failed_text(code: Option<i32>, error: &str, folder: &str) -> String {
    match code {
        // 577 also means a file that changed after it was signed: a fresh engine comes first, so a
        // hash rule never allows a changed file. A restart alone doesn't replace it (the startup
        // check runs on the same Python), so the folder is deleted and the next start downloads it.
        Some(577) => format!(
            "Windows couldn't verify the signature on the engine's Python, so KratosForge can't start it. A file \
             may have been changed: close KratosForge, delete the folder {folder}, and start KratosForge again to \
             download a fresh engine. If it's still blocked, your organization's application control (App Control \
             for Business, also called WDAC) is refusing it: ask IT to allow the engine's files in {folder}; the \
             enterprise install guide lists the rules (Application control). ({error})"
        ),
        Some(c) if APP_CONTROL_BLOCKED.contains(&c) => format!(
            "Your organization's application control (AppLocker, or App Control for Business, also called \
             WDAC) blocked the engine's Python, so KratosForge can't start it. Ask IT to allow the engine's files in {folder}; \
             the enterprise install guide lists the rules (Application control). ({error})"
        ),
        Some(2 | 3) => format!("Python was not found ({error})."),
        _ => format!("Python could not be started ({error})."),
    }
}

fn updater(args: &[&str]) -> Result<Command, String> {
    // Run from the app's own data folder so no stray .py file in the current
    // folder can shadow a standard library module.
    let mut cmd = Command::new(python()?);
    cmd.args(["-u", "-c", UPDATER]).args(args).current_dir(data_dir()).stdin(Stdio::null());
    cmd.env("FABRIC_DESKTOP_CHANNEL", channel()); // with Group Policy's, which updater.py can't read
    cmd.envs(win_proxy::engine_env().iter().cloned()); // the proxy Windows uses, when Python can't read it itself
    hide_window(&mut cmd);
    Ok(cmd)
}

/// Runs an updater command, sending each output line to the UI as a
/// `component-log` event. Returns the last lines of output when it fails, without the
/// download's "progress <percent>" lines, which only drive the UI's progress label.
fn stream(app: &tauri::AppHandle, cmd: Command) -> Result<(), String> {
    stream_tail(app, cmd).map(|_| ())
}

/// The SHA-256 updater.py download-app printed last ("verified <sha256>"): the release checksum the
/// download matched.
fn verified_sha256(tail: &VecDeque<String>) -> Option<String> {
    tail.iter().rev().find_map(|line| {
        let sha = line.trim().strip_prefix("verified ")?.to_ascii_lowercase();
        (sha.len() == 64 && sha.bytes().all(|b| b.is_ascii_hexdigit())).then_some(sha)
    })
}

/// stream, returning the updater's last lines (updater_tail) when it succeeds.
fn stream_tail(app: &tauri::AppHandle, mut cmd: Command) -> Result<VecDeque<String>, String> {
    let mut child = cmd
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .map_err(|e| python_failed(&e))?;
    let tail = updater_tail(BufReader::new(child.stdout.take().expect("updater stdout")), |line| {
        let _ = app.emit("component-log", line);
    });
    let mut stderr = String::new();
    let _ = child.stderr.take().expect("updater stderr").read_to_string(&mut stderr);
    let status = child.wait().map_err(|e| e.to_string())?;
    if status.success() {
        return Ok(tail);
    }
    Err(updater_failure(tail, &stderr))
}

/// Reads the updater's output to the end, passing every line to `emit` (the page's log), and
/// keeps the last 12 lines that aren't progress, for the error if it fails.
fn updater_tail(out: impl BufRead, mut emit: impl FnMut(&String)) -> VecDeque<String> {
    let mut tail = VecDeque::new();
    for line in out.lines() {
        let line = line.unwrap_or_default();
        emit(&line);
        if line.starts_with("progress ") {
            continue;
        }
        if tail.len() == 12 {
            tail.pop_front();
        }
        tail.push_back(line);
    }
    tail
}

/// A failed update's error: the last 12 lines of its output followed by what it wrote to stderr.
fn updater_failure(mut tail: VecDeque<String>, stderr: &str) -> String {
    tail.extend(stderr.lines().map(str::to_string));
    let start = tail.len().saturating_sub(12);
    tail.iter().skip(start).cloned().collect::<Vec<_>>().join("\n")
}

/// Several calls can be in flight at once: each writes its request line, then waits for the
/// reply carrying its id, which a reader thread hands over (replies::Pending).
struct Sidecar {
    // Shared with SidecarState so Stop can kill the process while a call is blocked on it.
    child: Arc<Mutex<Child>>,
    stdin: Mutex<ChildStdin>,
    pending: Arc<Mutex<replies::Pending<String>>>,
    next_id: AtomicU64,
    log: PathBuf,
    started: std::time::Instant,
    /// Ended on purpose (Stop, an update): not a crash, so it doesn't count toward a crash loop.
    stopped: std::sync::atomic::AtomicBool,
    /// Whether how it ended has been added to its log, which happens once whatever number of calls hear it.
    noted: std::sync::atomic::AtomicBool,
    /// Whether its end has been counted toward a crash loop: once, however many calls were waiting.
    counted: std::sync::atomic::AtomicBool,
}

/// Reads the engine's reply lines and hands each to the call that sent its id. A reply nobody
/// waits for (its call timed out) is dropped. When the output closes, every waiting call hears so.
fn read_replies(stdout: ChildStdout, pending: Arc<Mutex<replies::Pending<String>>>) {
    let mut stdout = BufReader::new(stdout);
    loop {
        let mut line = String::new();
        match stdout.read_line(&mut line) {
            Ok(0) | Err(_) => break,
            Ok(_) => {}
        }
        let id = replies::reply_id(&line);
        let Ok(mut waiting) = pending.lock() else { break };
        if !waiting.deliver(id, line) {
            eprintln!("engine reply for {id:?} had no call waiting for it; dropped");
        }
    }
    if let Ok(mut waiting) = pending.lock() {
        waiting.close();
    }
}

/// Opens a fresh engine log, first keeping the last run's as `sidecar.prev.log`, so
/// the log of an engine that crashed survives the restart that follows. If the old log
/// can't be moved (an engine from the last run still holds it, say), it is appended to
/// rather than emptied: nothing it holds is lost either way. The log is opened to append,
/// so every write lands at its end even after [`trim_sidecar_log`] has shortened it.
fn open_sidecar_log(log: &Path) -> std::io::Result<std::fs::File> {
    let _ = std::fs::rename(log, log.with_file_name("sidecar.prev.log"));
    std::fs::OpenOptions::new().append(true).create(true).open(log)
}

/// The engine's log may grow to this while it runs; past it, only its newest half is kept.
const SIDECAR_LOG_CAP: u64 = 20 * 1024 * 1024;
const SIDECAR_LOG_TRIMMED: &str = "(earlier lines of this log were dropped to keep it under 20 MB)\n";

/// Cuts a log past `cap` down to its newest `cap / 2` bytes, from a line start, under a note
/// that lines were dropped: the end is what explains a crash. Returns whether it cut.
fn trim_sidecar_log(log: &Path, cap: u64) -> std::io::Result<bool> {
    use std::io::{Read, Seek, SeekFrom};
    let mut file = std::fs::OpenOptions::new().read(true).write(true).open(log)?;
    let len = file.metadata()?.len();
    if len <= cap {
        return Ok(false);
    }
    file.seek(SeekFrom::Start(len - cap / 2))?;
    let mut tail = Vec::new();
    file.read_to_end(&mut tail)?;
    let start = tail.iter().position(|&b| b == b'\n').map_or(tail.len(), |i| i + 1);
    let mut kept = SIDECAR_LOG_TRIMMED.as_bytes().to_vec();
    kept.extend_from_slice(&tail[start..]);
    file.set_len(0)?;
    // Written in one append, like the engine's own writes, so a line the engine writes just after
    // the cut lands before or after it, never under it.
    std::fs::OpenOptions::new().append(true).open(log)?.write_all(&kept)?;
    Ok(true)
}

/// Every half minute while the engine runs, keeps its log under [`SIDECAR_LOG_CAP`].
fn watch_sidecar_log(log: PathBuf, child: std::sync::Weak<Mutex<Child>>) {
    loop {
        std::thread::sleep(std::time::Duration::from_secs(30));
        let Some(child) = child.upgrade() else { return };
        let running = child.lock().map(|mut c| matches!(c.try_wait(), Ok(None))).unwrap_or(false);
        if !running {
            return;
        }
        if let Err(e) = trim_sidecar_log(&log, SIDECAR_LOG_CAP) {
            eprintln!("could not shorten the engine's log: {e}");
        }
    }
}

impl Sidecar {
    fn start() -> std::io::Result<Self> {
        // A windowed exe has no stderr to hand down, and Python started without one
        // exits at once. Send it to a log file instead, so crashes can be explained.
        let log = data_dir().join("sidecar.log");
        let stderr = open_sidecar_log(&log).map(Stdio::from).unwrap_or_else(|_| Stdio::null());
        let python = python().map_err(std::io::Error::other)?;
        let mut cmd = Command::new(python);
        cmd.args(["-m", "fabric_desktop.server"])
            .env("FABRIC_DESKTOP_BUILTIN_CLIENT_ID", BUILTIN_CLIENT_ID)
            // The proxy Windows uses (PAC, WPAD, or one set for the whole PC), which the engine,
            // pip, delta-rs and gRPC can't read themselves (win_proxy.rs).
            .envs(win_proxy::engine_env().iter().cloned())
            // So a schedule that also runs while signed out can run this exe (run_schedule_arg).
            .env("FABRIC_DESKTOP_APP_EXE", std::env::current_exe().unwrap_or_default())
            // So Settings > Help and about can say why IT's engine folder isn't used (app_settings).
            .env("FABRIC_DESKTOP_ENGINE_URL_IGNORED", engine_mirror_state().err().unwrap_or_default())
            // And why IT's engine_folder isn't (Group Policy that can't be read).
            .env("FABRIC_DESKTOP_ENGINE_FOLDER_IGNORED", engine_folder_ignored().unwrap_or_default())
            // And why the organization's Fabric view sign-in hosts aren't used.
            .env("FABRIC_DESKTOP_SIGN_IN_HOSTS_IGNORED", sign_in_hosts_state().1)
            .current_dir(data_dir())
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(stderr);
        hide_window(&mut cmd);
        let mut child = cmd.spawn()?;
        let stdin = Mutex::new(child.stdin.take().expect("sidecar stdin"));
        let stdout = child.stdout.take().expect("sidecar stdout");
        let pending = Arc::new(Mutex::new(replies::Pending::default()));
        let reader = pending.clone();
        std::thread::Builder::new().name("engine-replies".into()).spawn(move || read_replies(stdout, reader))?;
        let child = Arc::new(Mutex::new(child));
        let (watched, weak) = (log.clone(), Arc::downgrade(&child));
        std::thread::Builder::new().name("engine-log".into()).spawn(move || watch_sidecar_log(watched, weak))?;
        Ok(Self {
            child,
            stdin,
            pending,
            next_id: AtomicU64::new(1),
            log,
            started: std::time::Instant::now(),
            stopped: Default::default(),
            noted: Default::default(),
            counted: Default::default(),
        })
    }

    fn forget(&self, id: u64) {
        if let Ok(mut waiting) = self.pending.lock() {
            waiting.forget(id);
        }
    }

    /// Once the engine has ended, adds when and how to its log: a native crash prints nothing of its
    /// own, and its exit code is then the only reason there is. Ended on purpose, it says so instead.
    fn note_exit(&self) {
        if self.noted.swap(true, Ordering::SeqCst) {
            return;
        }
        let mut code = None;
        for _ in 0..20 {
            // Its output closes a moment before the process is gone.
            match self.child.lock().map(|mut c| c.try_wait()) {
                Ok(Ok(Some(status))) => {
                    code = Some(status.code());
                    break;
                }
                Ok(Ok(None)) => std::thread::sleep(std::time::Duration::from_millis(100)),
                _ => break,
            }
        }
        let how = if self.stopped.load(Ordering::SeqCst) {
            "KratosForge ended it (Stop or an update)".to_string()
        } else {
            code.map_or_else(|| "it was still ending".to_string(), crash::exit_reason)
        };
        let line = format!("{} The engine stopped after {} seconds: {how}.", crash::utc_stamp(unix_now()), self.started.elapsed().as_secs());
        let _ = crash::append(&self.log, u64::MAX, &line);
    }

    /// The exit message plus the last thing the sidecar wrote to its log, which is
    /// usually the Python error that stopped it.
    fn exited(&self) -> String {
        self.note_exit();
        let text = std::fs::read_to_string(&self.log).unwrap_or_default();
        let tail: Vec<&str> = text.lines().filter(|l| !l.trim().is_empty()).collect();
        let tail = tail[tail.len().saturating_sub(3)..].join("\n");
        if tail.is_empty() {
            SIDECAR_EXITED.to_string()
        } else {
            format!("{SIDECAR_EXITED}\n{tail}\nFull log: {}", self.log.display())
        }
    }

    fn call(&self, method: &str, params: Value) -> Result<Value, String> {
        let id = self.next_id.fetch_add(1, Ordering::SeqCst);
        // Waiting is set up before the request goes out, so even an instant reply finds its call.
        let reply = self.pending.lock().map_err(|e| e.to_string())?.register(id);
        let Some(reply) = reply else { return Err(self.exited()) };
        let request = json!({ "id": id, "method": method, "params": params });
        let sent = {
            let mut stdin = self.stdin.lock().map_err(|e| e.to_string())?;
            writeln!(stdin, "{request}").and_then(|_| stdin.flush())
        };
        if sent.is_err() {
            self.forget(id);
            return Err(self.exited());
        }

        let line = match watchdog::wait_reply(&reply, &self.child, watchdog::limit(method)) {
            Reply::Line(line) => line,
            Reply::Closed => return Err(self.exited()),
            Reply::TimedOut => {
                self.stopped.store(true, Ordering::SeqCst); // the watchdog ended it: not a crash
                self.forget(id);
                return Err(format!(
                    "{SIDECAR_STUCK} {method} had no answer after {} seconds. Notebook variables were cleared; \
                     run the notebook's cells again. Details are in {}",
                    watchdog::QUICK_SECONDS, self.log.display()));
            }
        };
        let response: Value = serde_json::from_str(&line).map_err(|e| e.to_string())?;
        if response.get("id").and_then(Value::as_u64) != Some(id) {
            return Err(format!("The engine's answer to {method} did not match the request. Try again."));
        }
        if let Some(error) = response.get("error") {
            return Err(error.as_str().unwrap_or("Unknown sidecar error").to_string());
        }
        Ok(response.get("result").cloned().unwrap_or(Value::Null))
    }
}

struct SidecarState {
    sidecar: Mutex<Option<Arc<Sidecar>>>,
    child: Mutex<Option<Arc<Mutex<Child>>>>,
    /// Set while update_app hands over to a new exe: the engine is stopped and must not be
    /// started again by a stray call while the new build's engine starts (HD-022).
    updating: std::sync::atomic::AtomicBool,
    /// Set while update_sidecar installs an engine: a call must not start the old engine meanwhile,
    /// since installing removes the old engine's folder and that engine would run on without its
    /// files (its certificates among them, so every sign-in failed).
    installing: std::sync::atomic::AtomicBool,
    /// Engines that ended soon after starting, so a crash at start isn't followed by a start for every call.
    crash_loop: Mutex<crash::CrashLoop>,
}

impl SidecarState {
    /// Starts the engine into an empty slot, as the first call after startup does. Not while a crash
    /// loop is being waited out: the call gets the safe-mode message instead.
    fn start_into(&self, guard: &mut Option<Arc<Sidecar>>) -> Result<(), String> {
        if guard.is_none() {
            self.crash_loop.lock().map_err(|e| e.to_string())?.may_start(std::time::Instant::now(), &data_dir())?;
            let sidecar = Sidecar::start().map_err(|e| engine_start_failed(&e))?;
            *self.child.lock().map_err(|e| e.to_string())? = Some(sidecar.child.clone());
            *guard = Some(Arc::new(sidecar));
        }
        Ok(())
    }

    /// Ends the engine the way quitting the app does: closing its stdin ends its request loop,
    /// which stops the SQL page's query processes, and the local API thread ends with the
    /// process. Calls in flight each hold the engine (an Arc), and its stdin closes only when the
    /// last of them lets go, so with calls in flight the process is ended at once and this waits
    /// for every holder to drop. One that hasn't exited within `grace` is killed. Returns whether
    /// one was running, or an error when a holder still had it at the time limit: the exe it runs
    /// from must not be swapped then.
    fn shut_down(&self, grace: std::time::Duration) -> Result<bool, String> {
        let sidecar = self.sidecar.lock().unwrap_or_else(|p| p.into_inner()).take();
        let child = self.child.lock().unwrap_or_else(|p| p.into_inner()).take();
        if let Some(engine) = &sidecar {
            engine.stopped.store(true, Ordering::SeqCst);
        }
        let Some(child) = sidecar.as_ref().map(|s| s.child.clone()).or(child) else { return Ok(false) };
        let deadline = std::time::Instant::now() + grace;
        if let Some(mut engine) = sidecar {
            if Arc::strong_count(&engine) > 1 {
                // A call is waiting on it: end the process so the call returns and lets go.
                let _ = child.lock().unwrap_or_else(|p| p.into_inner()).kill();
            }
            loop {
                match Arc::try_unwrap(engine) {
                    Ok(only) => {
                        drop(only); // closes its stdin
                        break;
                    }
                    Err(_) if std::time::Instant::now() >= deadline => {
                        return Err("The engine was still answering a call, so the new build wasn't put in place.".into());
                    }
                    Err(shared) => engine = shared,
                }
                std::thread::sleep(std::time::Duration::from_millis(50));
            }
        }
        loop {
            let mut process = child.lock().unwrap_or_else(|p| p.into_inner());
            match process.try_wait() {
                Ok(None) if std::time::Instant::now() < deadline => {}
                Ok(None) => {
                    let _ = process.kill();
                    let _ = process.wait();
                    return Ok(true);
                }
                _ => return Ok(true),
            }
            drop(process);
            std::thread::sleep(std::time::Duration::from_millis(100));
        }
    }
}

/// The origins of the app's own page (http/https on Windows, tauri:// elsewhere).
const APP_ORIGINS: [&str; 3] = ["http://tauri.localhost", "https://tauri.localhost", "tauri://localhost"];

/// Whether a call to one of the app's commands may come from this Origin header. Every command
/// goes through it (`guarded`, wrapped around the whole handler), not only `rpc`. Frames inside the
/// app (the notebook output frame, the Power BI host page) are served from their own `*.localhost`
/// protocols, which Tauri counts as local, so its capability rules alone would let them call.
/// Only the app's own page may: the whole origin must match exactly, never by prefix. A missing
/// header is the postMessage route, which WebView2 delivers only from the top page of a webview,
/// not from its frames. The frames also can't reach the IPC protocol at all: their policies allow
/// no connections (tests notebook_output_frame_has_no_network_and_only_opens_in_the_app and
/// the_embed_host_page_allows_no_connections). Loosening either policy needs a security read.
///
/// The window matters too: a pop-out window draws one section from the engine the main window started
/// (popout.js, startPopOut), so the commands that check, update or start the app, or hand over a
/// kratosforge:// link, answer the main window only.
fn invoke_allowed(command: &str, origin: Option<&str>, webview: &str) -> bool {
    origin.is_none_or(|o| APP_ORIGINS.contains(&o)) && (webview == "main" || !MAIN_WINDOW_ONLY.contains(&command))
}

/// The same rule again inside each of those commands, so it holds whatever calls them.
fn from_main_window<R: tauri::Runtime>(webview: &tauri::Webview<R>) -> bool {
    webview.label() == "main"
}

fn main_window_only<R: tauri::Runtime>(webview: &tauri::Webview<R>) -> Result<(), String> {
    if from_main_window(webview) { Ok(()) } else { Err("Only the main window can do this.".into()) }
}

const MAIN_WINDOW_ONLY: [&str; 7] = ["check_components", "confirm_started", "check_for_update", "update_sidecar", "update_app", "take_pending_link",
    "close_ready"];

const INVOKE_REFUSED: &str = "Only KratosForge's own page can use the app's commands.";

/// The app's command handler with the origin check in front: a refused call never reaches a command.
fn guarded<R: tauri::Runtime>(
    commands: impl Fn(tauri::ipc::Invoke<R>) -> bool + Send + Sync + 'static,
) -> impl Fn(tauri::ipc::Invoke<R>) -> bool + Send + Sync + 'static {
    move |invoke| {
        let origin = invoke.message.headers().get(tauri::http::header::ORIGIN).map(|v| v.to_str().unwrap_or("not text"));
        if !invoke_allowed(invoke.message.command(), origin, invoke.message.webview_ref().label()) {
            invoke.resolver.reject(INVOKE_REFUSED);
            return true;
        }
        commands(invoke)
    }
}

#[tauri::command]
async fn rpc(
    state: tauri::State<'_, SidecarState>,
    method: String,
    params: Option<Value>,
) -> Result<Value, String> {
    // The lock is held only to find or start the engine, not for the call, so a long call
    // doesn't hold up the others.
    let sidecar = {
        let mut guard = state.sidecar.lock().map_err(|e| e.to_string())?;
        // Checked under the lock: update_app sets it before it takes the engine out, so a call
        // can't start a new engine after the hand-over has stopped this one.
        if state.updating.load(Ordering::SeqCst) {
            return Err("KratosForge is starting its new build. Try again in a moment.".into());
        }
        if state.installing.load(Ordering::SeqCst) {
            return Err("KratosForge is updating its engine. Try again in a moment.".into());
        }
        state.start_into(&mut guard)?;
        guard.clone().expect("sidecar started")
    };
    let first_call = sidecar.next_id.load(Ordering::SeqCst) == 1;
    let engine = sidecar.clone();
    let params = params.unwrap_or_else(|| json!({}));
    let result = tauri::async_runtime::spawn_blocking(move || engine.call(&method, params))
        .await
        .map_err(|e| e.to_string())?;
    let outcome = call_outcome(&result, sidecar.stopped.load(Ordering::SeqCst), sidecar.started.elapsed(), first_call);
    if let Ok(mut crash_loop) = state.crash_loop.lock() {
        if let Some(why) = &outcome.crashed {
            // Counted once, however many calls were waiting on the engine that ended.
            if !sidecar.counted.swap(true, Ordering::SeqCst) {
                crash_loop.ended(sidecar.started.elapsed(), std::time::Instant::now(), why);
            }
        } else if outcome.settled {
            crash_loop.settled();
        }
    }
    let ended = outcome.ended;
    if ended {
        // Ended by the time limit, Stop or a crash: the next call starts a fresh one, unless
        // another call already did.
        let mut guard = state.sidecar.lock().map_err(|e| e.to_string())?;
        if guard.as_ref().is_some_and(|current| Arc::ptr_eq(current, &sidecar)) {
            *guard = None;
        }
    }
    if outcome.forget_verified {
        // It would not even start: have the next startup check load the engine again
        // rather than trusting that this build worked before.
        let _ = std::fs::remove_file(data_dir().join("engine-verified.json"));
    }
    result
}

/// What one engine call's result means for the engine and the crash-loop count (rpc acts on it).
#[derive(Debug, Default, PartialEq)]
struct CallOutcome {
    /// The engine ended on its own (not Stop or an update): why, from the end of its log, to count
    /// toward a crash loop.
    crashed: Option<String>,
    /// The engine answered (even with an error of its own) after running past crash::SOON, so an
    /// earlier crash loop is over.
    settled: bool,
    /// The engine is gone (crashed, stopped or stuck), so the next call starts a fresh one.
    ended: bool,
    /// It ended on the very first call: the next startup check should load the engine again.
    forget_verified: bool,
}

/// `result` of a call to an engine that was `stopped` on purpose or not and had run for `ran`;
/// `first_call` when it was the engine's first call.
fn call_outcome(result: &Result<Value, String>, stopped: bool, ran: std::time::Duration, first_call: bool) -> CallOutcome {
    let exited = matches!(result, Err(e) if e.starts_with(SIDECAR_EXITED));
    let ended = exited || matches!(result, Err(e) if e.starts_with(SIDECAR_STUCK));
    let crashed = match result {
        Err(e) if exited && !stopped => {
            let why: Vec<&str> = e.lines().skip(1).filter(|l| !l.starts_with("Full log: ")).collect();
            Some(if why.is_empty() { "nothing was written to its log".to_string() } else { why.join(" | ") })
        }
        _ => None,
    };
    let settled = crashed.is_none() && !ended && ran >= crash::SOON;
    CallOutcome { crashed, settled, ended, forget_verified: first_call && exited }
}

/// Stops a running notebook cell by ending the sidecar process. The blocked
/// `rpc` call then returns an error and the next call starts a fresh sidecar.
#[tauri::command]
fn stop_kernel(state: tauri::State<'_, SidecarState>) -> Result<(), String> {
    if let Some(engine) = state.sidecar.lock().map_err(|e| e.to_string())?.as_ref() {
        engine.stopped.store(true, Ordering::SeqCst); // ended on purpose, not a crash
    }
    if let Some(child) = state.child.lock().map_err(|e| e.to_string())?.take() {
        let _ = child.lock().map_err(|e| e.to_string())?.kill();
    }
    Ok(())
}

/// Where this exe's file was renamed to while it runs. Windows keeps reporting the name the
/// process started with, so an update later in the same session must use this one.
static RENAMED_TO: std::sync::OnceLock<PathBuf> = std::sync::OnceLock::new();

/// This exe's file, under its current name.
fn app_exe() -> std::io::Result<PathBuf> {
    RENAMED_TO.get().cloned().map_or_else(std::env::current_exe, Ok)
}

/// Renames a fabric-desktop.exe to kratosforge.exe and points its shortcuts there
/// (exe_name.rs), noting what happened in exe-rename.json for support. Once per process: the
/// startup check can run again (Retry) while a first rename is under way.
fn rename_to_kratosforge(exe: &std::path::Path) {
    static TRIED: std::sync::atomic::AtomicBool = std::sync::atomic::AtomicBool::new(false);
    if TRIED.swap(true, Ordering::SeqCst) {
        return;
    }
    #[cfg(windows)]
    {
        let note = match exe_name::migrate(exe, &mut exe_name::Windows) {
            Ok(exe_name::Outcome::Unchanged) => return,
            Ok(exe_name::Outcome::Renamed { to, shortcuts }) => {
                let shortcuts: Vec<String> = shortcuts.iter().map(|l| l.display().to_string()).collect();
                let note = json!({
                    "from": exe.display().to_string(), "to": to.display().to_string(),
                    "shortcuts": shortcuts, "error": null, "at": unix_now(),
                });
                let _ = RENAMED_TO.set(to);
                note
            }
            Err(e) => json!({ "from": exe.display().to_string(), "to": null, "shortcuts": [], "error": e, "at": unix_now() }),
        };
        let _ = std::fs::write(data_dir().join("exe-rename.json"), note.to_string());
    }
    #[cfg(not(windows))]
    let _ = exe;
}

/// Set once this exe's engine has answered (confirm_started).
static START_CONFIRMED: std::sync::atomic::AtomicBool = std::sync::atomic::AtomicBool::new(false);
static WATCHING_START: std::sync::atomic::AtomicBool = std::sync::atomic::AtomicBool::new(false);
/// How long a new build has, after its window is up, for its engine to answer. Time spent downloading
/// or installing the engine doesn't count, for up to two hours in all (update_guard::StartClock); its first start does, which is
/// slow while Windows scans each new file.
const CONFIRM_LIMIT: std::time::Duration = std::time::Duration::from_secs(20 * 60);

/// The UI calls this once the engine has answered its first call: this build works, so the
/// previous one (exe.old) can go. It goes once its process has exited. Not when this is the wrong
/// build: the exe that started it is putting itself back.
#[tauri::command]
fn confirm_started(webview: tauri::Webview) {
    if !from_main_window(&webview) {
        return;
    }
    if START_CONFIRMED.swap(true, Ordering::SeqCst) {
        return;
    }
    let updated_to = updated_to_arg();
    if updated_to.as_deref().is_some_and(|to| to != BUILD_COMMIT) {
        return;
    }
    let after_update = updated_to.is_some();
    std::thread::spawn(move || {
        let Ok(exe) = app_exe() else { return };
        let old = exe.with_extension("exe.old");
        for _ in 0..120 {
            if !old.exists() || std::fs::remove_file(&old).is_ok() {
                break;
            }
            std::thread::sleep(std::time::Duration::from_millis(500));
        }
        // The previous exe has exited and gone, so nothing else holds this file's name: a copy
        // still called fabric-desktop.exe becomes kratosforge.exe. Only after an update this PC
        // takes itself; a managed PC's file stays where IT put it.
        if after_update && !old.exists() && bundled() && auto_update_allowed() {
            rename_to_kratosforge(&exe);
        }
    });
}

/// After an update, puts the previous build back when this one's engine hasn't answered within
/// CONFIRM_LIMIT of its window coming up (EA-024): the previous exe has already exited by then, so
/// this exe does it itself. Once per build (update_guard::rolls_back), and the build is remembered
/// so this PC doesn't install it again.
fn watch_start(app: tauri::AppHandle) {
    let mut clock = update_guard::StartClock::default();
    let mut last = std::time::Instant::now();
    loop {
        if START_CONFIRMED.load(Ordering::SeqCst) {
            return;
        }
        std::thread::sleep(std::time::Duration::from_secs(1));
        let now = std::time::Instant::now();
        let installing = app.state::<SidecarState>().installing.load(Ordering::SeqCst);
        if clock.tick(now - last, installing, CONFIRM_LIMIT) {
            break;
        }
        last = now;
    }
    let state_file = update_state();
    let failed_before = update_guard::failed_builds(&state_file).iter().any(|c| c.eq_ignore_ascii_case(BUILD_COMMIT));
    if !update_guard::rolls_back(updated_to_arg().as_deref(), BUILD_COMMIT, START_CONFIRMED.load(Ordering::SeqCst), failed_before) {
        return;
    }
    let Ok(exe) = app_exe() else { return };
    let old = exe.with_extension("exe.old");
    if !old.exists() {
        return; // nothing to put back (removed by hand, say): keep running
    }
    let state = app.state::<SidecarState>();
    state.updating.store(true, Ordering::SeqCst); // so nothing starts the engine again meanwhile
    let _ = state.shut_down(std::time::Duration::from_secs(10));
    if let Err(e) = update_guard::restore_previous(&exe, &old) {
        eprintln!("could not put the previous build back: {e}");
        state.updating.store(false, Ordering::SeqCst);
        return;
    }
    // Only once it is back: a build that stays because the restore failed can still be installed again.
    let _ = update_guard::record_failed(&state_file, BUILD_COMMIT);
    INSTANCE.release(); // so the previous build claims it straight away
    if let Err(e) = Command::new(&exe).spawn() {
        eprintln!("put the previous build back but could not start it: {e}");
    }
    view_guard::mark_closed(&fabric_view_marker()); // a chosen exit, not a freeze
    app.exit(0);
}

/// Reports this exe's build, the Python and sidecar it will use, and the
/// latest release. Fails only when Python itself cannot run.
#[tauri::command]
async fn check_components(app: tauri::AppHandle, webview: tauri::Webview) -> Result<Value, String> {
    main_window_only(&webview)?;
    let updated_to = updated_to_arg();
    // The window is up and the UI has asked for this check, so this exe started. After an update,
    // the exe that started this one waits for this marker, then exits. From here this exe watches
    // its own start: until its engine answers (confirm_started), the previous build stays as exe.old.
    if updated_to.is_some() {
        let _ = update_guard::mark_started(&start_marker(), BUILD_COMMIT);
        if updated_to.as_deref() == Some(BUILD_COMMIT) && !WATCHING_START.swap(true, Ordering::SeqCst) {
            std::thread::spawn(move || watch_start(app));
        }
    }
    let mut report = if bundled() && engine_python().is_none() {
        // Nothing to run the check with until the engine is installed; the UI installs
        // it and then checks again.
        json!({
            "python": null, "python_ok": true,
            "sidecar": { "version": null, "commit": null, "editable": false },
            "latest": { "commit": null, "error": null },
        })
    } else {
        let out = updater(&["check"])?.output().map_err(|e| python_failed(&e))?;
        if !out.status.success() {
            let stderr = String::from_utf8_lossy(&out.stderr);
            return Err(format!("Python could not run the startup check. {}", stderr.trim()));
        }
        serde_json::from_slice(&out.stdout)
            .map_err(|_| "Python gave an unexpected answer to the startup check.".to_string())?
    };
    report["bundled"] = json!(bundled());
    report["auto_update"] = json!(auto_update_allowed());
    apply_release_rule(&mut report["latest"]);
    // Set by the exe that updated us, so the check can tell whether the update took.
    report["app"] = json!({
        "version": env!("CARGO_PKG_VERSION"),
        "commit": if BUILD_COMMIT.is_empty() { Value::Null } else { json!(BUILD_COMMIT) },
        "updated_to": updated_to,
    });
    Ok(report)
}

/// The channel's newest build (updater.py latest), put through the release rule, which also
/// makes it the build update_app may install.
fn channel_latest() -> Result<Value, String> {
    let out = updater(&["latest"])?.output().map_err(|e| python_failed(&e))?;
    if !out.status.success() {
        let stderr = String::from_utf8_lossy(&out.stderr);
        return Err(format!("Python could not run the update check. {}", stderr.trim()));
    }
    let mut latest: Value = serde_json::from_slice(&out.stdout)
        .map_err(|_| "Python gave an unexpected answer to the update check.".to_string())?;
    apply_release_rule(&mut latest);
    Ok(latest)
}

/// The build the channel offers right now, checked again just before a download, since a banner
/// or dialog can show a build the channel has since replaced (a newer Preview was published).
fn offered_now() -> Result<String, String> {
    let latest = channel_latest()?;
    if let Some(reason) = latest["refused"].as_str() {
        return Err(reason.to_string());
    }
    match latest["commit"].as_str() {
        Some(c) if update_guard::is_commit(c) => Ok(c.to_ascii_lowercase()),
        _ => Err(format!(
            "Could not check the update channel ({}). Try again in a few minutes.",
            latest["error"].as_str().unwrap_or("it names no build")
        )),
    }
}

/// "Check for updates" (account menu, Settings): the channel's newest build, put through the same
/// release rule as the startup check, so update_app will install it. Leaves the engine alone: the
/// new build's startup check updates it.
#[tauri::command]
async fn check_for_update(webview: tauri::Webview) -> Result<Value, String> {
    main_window_only(&webview)?;
    let latest = channel_latest()?;
    Ok(json!({
        "commit": if BUILD_COMMIT.is_empty() { Value::Null } else { json!(BUILD_COMMIT) },
        "auto_update": auto_update_allowed(),
        "latest": latest,
    }))
}

/// Installs the sidecar from the commit this exe was built from, so the two always match:
/// the bundled engine for release builds, else pip into the user's Python. Returns the
/// engine's build, which can be newer than this exe when the release has moved on (never with
/// `"auto_update": false`, which installs only this build's engine).
#[tauri::command]
async fn update_sidecar(app: tauri::AppHandle, webview: tauri::Webview, state: tauri::State<'_, SidecarState>) -> Result<Value, String> {
    main_window_only(&webview)?;
    if BUILD_COMMIT.is_empty() {
        return Err("This is a local build, so it cannot pick a sidecar version. Install it with pip.".into());
    }
    // A running sidecar holds its files open, which blocks pip and the engine swap on Windows.
    // The flag is set under the engine's lock, so no call starts the old engine again until the
    // install is over (a Monitor refresh every 15 s would otherwise).
    {
        let mut guard = state.sidecar.lock().map_err(|e| e.to_string())?;
        state.installing.store(true, Ordering::SeqCst);
        *guard = None;
    }
    struct Installing<'a>(&'a std::sync::atomic::AtomicBool);
    impl Drop for Installing<'_> {
        fn drop(&mut self) {
            self.0.store(false, Ordering::SeqCst);
        }
    }
    let _installing = Installing(&state.installing);
    stop_kernel(state.clone())?;
    if bundled() {
        return install_engine(&app).map(|commit| json!({ "engine": commit }));
    }
    stream(&app, updater(&["install-sidecar", BUILD_COMMIT])?)?;
    Ok(Value::Null)
}

/// Runs one of Windows' own tools (curl, tar), returning its error output when it fails.
fn run_tool(mut cmd: Command, what: &str) -> Result<(), String> {
    hide_window(&mut cmd);
    let out = cmd.stdin(Stdio::null()).output().map_err(|e| format!("Could not {what}: {e}"))?;
    if out.status.success() {
        return Ok(());
    }
    Err(format!("Could not {what}: {}", String::from_utf8_lossy(&out.stderr).trim()))
}

/// Downloads the latest engine (with `"auto_update": false`, this build's) and unpacks it to
/// engine\<its commit>, then removes other builds' engines. Uses curl.exe and tar.exe, which come with Windows. When an installed
/// engine already has the release's Python and packages, only the engine's own code is
/// downloaded (engine_patch.rs); the whole engine is the fallback.
fn install_engine(app: &tauri::AppHandle) -> Result<String, String> {
    if let Some(it) = it_engine() {
        // Never install into IT's folder, and never fall back to the per-user engine their rules block.
        return Err(match it {
            Ok(python) => format!(
                "Your organization manages the engine in {}, so KratosForge doesn't install or repair it. Ask IT to \
                 copy this build's engine there again.",
                python.parent().unwrap_or(&python).display()
            ),
            Err(why) => why,
        });
    }
    // A full or read-only profile disk (shared and virtual desktops) is said plainly (disk_space.rs).
    install_engine_into(app).map_err(|e| disk_space::explain(&e, &engine_root()))
}

fn install_engine_into(app: &tauri::AppHandle) -> Result<String, String> {
    let say = |line: &str| {
        let _ = app.emit("component-log", line);
    };
    let root = engine_root();
    std::fs::create_dir_all(&root).map_err(|e| e.to_string())?;
    let zip = root.join("download.zip");
    let release_json = root.join("version.json");
    let staging = root.join(".new");
    let nocache = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map(|d| d.as_secs()).unwrap_or(0);

    match update_engine_code(&root, nocache, &say) {
        Ok(Some(commit)) => return Ok(commit),
        Ok(None) => {}
        Err(e) => {
            let _ = std::fs::remove_dir_all(&staging);
            if network_failure(&e) {
                // The whole engine comes from the same host: trying it would only wait again.
                return Err(explain_download(&e, &download_host()));
            }
            say(&format!("{e} Downloading the whole engine instead."));
        }
    }

    disk_space::check_room(&root, disk_space::free_bytes(&root))?;
    say("Downloading the engine (Python and its packages, about 330 MB)…");
    let mut result = Err(String::new());
    let mut release = Value::Null;
    let mut release_tag_used = "";
    let tags = engine_tags();
    for tag in &tags {
        release_tag_used = tag.as_str();
        let mut curl = Command::new(system_tool("curl.exe"));
        let zip_name = engine_patch::named_in(&mut curl, &root, &zip); // ASCII, whatever the profile is called
        // Give up on a dead or stalled connection (under 1 KB/s for a minute) instead of
        // leaving "Downloading the engine" up for ever; Retry is then shown.
        curl.args(["-L", "--proto", "=https", "--proto-redir", "=https"]);
        curl.args(["--fail", "-sS", "--connect-timeout", "20", "--speed-limit", "1024", "--speed-time", "60",
                   "--retry", "2", "-H", "Cache-Control: no-cache", "-o"])
            .arg(zip_name)
            .args(download_args(&release_file(tag, "fabric-desktop-engine.zip"), nocache));
        result = run_tool(curl, "download the engine");
        if result.as_ref().is_err_and(|e| !missing_release_file(e)) {
            break;
        }
        if result.is_ok() {
            // Its checksum comes from the same release, fetched after the zip: CI uploads
            // version.json last, so it never names a zip older than the one just downloaded.
            let mut curl = Command::new(system_tool("curl.exe"));
            let json_name = engine_patch::named_in(&mut curl, &root, &release_json);
            curl.args(["-L", "--proto", "=https", "--proto-redir", "=https"]);
            curl.args(["--fail", "-sS", "--connect-timeout", "20", "--max-time", "60", "-H",
                       "Cache-Control: no-cache", "-o"])
                .arg(json_name)
                .args(download_args(&release_file(tag, "version.json"), nocache));
            result = run_tool(curl, "read the engine's checksum");
            release = std::fs::read_to_string(&release_json)
                .ok()
                .and_then(|text| serde_json::from_str(text.trim_start_matches('\u{feff}')).ok())
                .unwrap_or(Value::Null);
            let _ = std::fs::remove_file(&release_json);
            if result.is_ok() && !release.is_object() {
                result = Err("Could not read the engine's checksum: the release's version.json isn't valid.".into());
            }
            break;
        }
    }
    if let Err(e) = result {
        let _ = std::fs::remove_file(&zip);
        if let (Some(folder), true) = (engine_mirror(), missing_release_file(&e)) {
            return Err(format!(
                "Your organization keeps this app's engine at {folder}, and the engine for this build ({}) isn't \
                 there, so none was installed. Ask IT to copy the files of release build-{} there.",
                BUILD_COMMIT.get(..7).unwrap_or(BUILD_COMMIT),
                BUILD_COMMIT.get(..12).unwrap_or(BUILD_COMMIT)
            ));
        }
        if signed_build() && auto_update_allowed() && missing_release_file(&e) {
            return Err(format!(
                "This signed build runs only its own engine, and its release (build {}) no longer has one to download, \
                 so none was installed. Download the current KratosForge from the releases page.",
                BUILD_COMMIT.get(..7).unwrap_or(BUILD_COMMIT)
            ));
        }
        if !auto_update_allowed() && missing_release_file(&e) {
            return Err(format!(
                "Your organization rolls out builds itself, and this app's build ({}) no longer has an engine to \
                 download (release {release_tag_used}), so none was installed. Ask IT for the current KratosForge exe.",
                BUILD_COMMIT.get(..7).unwrap_or(BUILD_COMMIT)
            ));
        }
        return Err(explain_download(&e, &download_host()));
    }
    // An out-of-date version.json would install an older engine than the channel last offered.
    let state = update_state();
    match update_guard::check_manifest(&release, update_guard::load_seen(&state, release_tag_used).as_ref(), unix_now()) {
        Ok(seen) => {
            let _ = update_guard::remember(&state, release_tag_used, Some(&seen));
        }
        Err(e) => {
            let _ = std::fs::remove_file(&zip);
            return Err(e);
        }
    }
    say("Checking the download…");
    let sha = sha256_file(&zip)?;
    let named = match check_engine_zip(&sha, &release)
        .and_then(|named| check_pinned_engine(&sha, BUILD_ENGINE_SHA256, named.as_deref(), BUILD_COMMIT, signed_build()).map(|()| named))
    {
        Ok(named) => named,
        Err(e) => {
            let _ = std::fs::remove_file(&zip);
            return Err(e);
        }
    };

    say("Unpacking the engine…");
    let _ = std::fs::remove_dir_all(&staging);
    std::fs::create_dir_all(&staging).map_err(|e| e.to_string())?;
    let mut tar = Command::new(system_tool("tar.exe"));
    let (zip_name, into) = (engine_patch::named_in(&mut tar, &root, &zip), engine_patch::named_in(&mut tar, &root, &staging));
    tar.arg("-xf").arg(zip_name).arg("-C").arg(into);
    run_tool(tar, "unpack the engine")?;
    let _ = std::fs::remove_file(&zip);

    let info: Value = std::fs::read_to_string(staging.join("engine.json"))
        .ok()
        .and_then(|text| serde_json::from_str(&text).ok())
        .ok_or("The engine download has no engine.json, so it is not a KratosForge engine.")?;
    let commit = info["commit"].as_str().unwrap_or_default().to_string();
    if commit.len() != 40 || !commit.bytes().all(|b| b.is_ascii_hexdigit()) {
        let _ = std::fs::remove_dir_all(&staging);
        return Err("The engine download does not say which build it is.".into());
    }
    if named.as_deref().is_some_and(|n| n != commit) {
        let _ = std::fs::remove_dir_all(&staging);
        return Err("The engine download is a different build from the one its release names, so it wasn't installed. \
             A new build may be being published; try again in a few minutes."
            .into());
    }
    if let Err(e) = check_engine_build(&commit) {
        let _ = std::fs::remove_dir_all(&staging);
        return Err(e);
    }
    put_engine_in_place(&root, &staging, &commit)?;
    say(&format!("Installed engine build {}.", &commit[..7]));
    Ok(commit)
}

/// Moves a checked engine from `staging` to engine\<commit>, then removes other builds' engines.
fn put_engine_in_place(root: &std::path::Path, staging: &std::path::Path, commit: &str) -> Result<(), String> {
    engine_patch::put_in_place(staging, &root.join(commit))?; // waits out a virus scanner holding a new file

    // Engines of other builds are no longer needed; one still in use goes next time.
    engine_patch::prune_engines(root, &[commit, BUILD_COMMIT]);
    Ok(())
}

/// Installs the release's engine from an installed engine with the same Python and packages plus
/// the release's update zip (a few MB). Ok(None) when that can't apply: the release offers no
/// update zip, no installed engine has its runtime, or the release's build is already installed
/// (a repair, which replaces everything). An error means install_engine downloads the whole engine.
fn update_engine_code(root: &std::path::Path, nocache: u64, say: &dyn Fn(&str)) -> Result<Option<String>, String> {
    // version.json first here, to learn the runtime before downloading anything big. If a new
    // build is published in between, the zip won't match its checksum and the whole engine is
    // downloaded instead.
    let release_json = root.join("version.json");
    let mut release = Value::Null;
    let mut tag_used = "";
    let tags = engine_tags();
    for tag in &tags {
        let mut curl = Command::new(system_tool("curl.exe"));
        let json_name = engine_patch::named_in(&mut curl, root, &release_json);
        curl.args(["-L", "--proto", "=https", "--proto-redir", "=https"]);
        curl.args(["--fail", "-sS", "--connect-timeout", "20", "--max-time", "60", "-H",
                   "Cache-Control: no-cache", "-o"])
            .arg(json_name)
            .args(download_args(&release_file(tag, "version.json"), nocache));
        match run_tool(curl, "read the engine's release") {
            Ok(()) => {
                tag_used = tag.as_str();
                release = std::fs::read_to_string(&release_json)
                    .ok()
                    .and_then(|text| serde_json::from_str(text.trim_start_matches('\u{feff}')).ok())
                    .unwrap_or(Value::Null);
                break;
            }
            Err(e) if missing_release_file(&e) => continue,
            Err(e) => {
                let _ = std::fs::remove_file(&release_json);
                return Err(e);
            }
        }
    }
    let _ = std::fs::remove_file(&release_json);
    let Some((runtime, update_sha)) = engine_patch::update_of(&release) else { return Ok(None) };
    let Some(commit) = release["commit"].as_str().filter(|c| update_guard::is_commit(c)).map(str::to_ascii_lowercase) else {
        return Ok(None);
    };
    if root.join(&commit).exists() {
        return Ok(None);
    }
    check_engine_build(&commit)?;
    let Some(source) = engine_patch::find_runtime(root, &runtime) else {
        if engine_python().is_some() {
            // Say why the big download, so it doesn't look like the small update stopped working.
            say("This build updates Python's packages, so the whole engine is downloaded this once.");
        }
        return Ok(None);
    };
    let state = update_state();
    let seen = update_guard::check_manifest(&release, update_guard::load_seen(&state, tag_used).as_ref(), unix_now())?;

    say("Python and its packages are unchanged, so only the engine's own code is downloaded (a few MB)…");
    let zip = root.join("update.zip");
    let mut curl = Command::new(system_tool("curl.exe"));
    let zip_name = engine_patch::named_in(&mut curl, root, &zip);
    curl.args(["-L", "--proto", "=https", "--proto-redir", "=https"]);
    curl.args(["--fail", "-sS", "--connect-timeout", "20", "--speed-limit", "1024", "--speed-time", "60",
               "--retry", "2", "-H", "Cache-Control: no-cache", "-o"])
        .arg(zip_name)
        .args(download_args(&release_file(tag_used, engine_patch::UPDATE_ZIP), nocache));
    let checked = run_tool(curl, "download the engine update")
        .and_then(|()| sha256_file(&zip))
        .and_then(|sha| {
            engine_patch::check_update_zip(&sha, &update_sha)?;
            check_pinned_engine(&sha, BUILD_ENGINE_UPDATE_SHA256, Some(&commit), BUILD_COMMIT, signed_build())
        });
    if let Err(e) = checked {
        let _ = std::fs::remove_file(&zip);
        return Err(e);
    }

    let staging = root.join(".new");
    let staged = engine_patch::stage_runtime(&source, &staging).and_then(|()| {
        let mut tar = Command::new(system_tool("tar.exe"));
        let (zip_name, into) = (engine_patch::named_in(&mut tar, root, &zip), engine_patch::named_in(&mut tar, root, &staging));
        tar.arg("-xf").arg(zip_name).arg("-C").arg(into);
        run_tool(tar, "unpack the engine update")
    });
    let _ = std::fs::remove_file(&zip);
    staged.and_then(|()| engine_patch::check_patched(&staging, &commit, &runtime))?;
    let _ = update_guard::remember(&state, tag_used, Some(&seen));
    put_engine_in_place(root, &staging, &commit)?;
    say(&format!("Updated the engine to build {}.", &commit[..7]));
    Ok(Some(commit))
}

/// How long this exe waits for the new one to say it started (window up, startup check asked for).
/// The first start of a new build unpacks WebView2 data and can be slow on a busy PC.
const START_TIMEOUT: std::time::Duration = std::time::Duration::from_secs(90);

/// update_app's hand-over to the downloaded exe (update_guard::hand_over gives the order).
struct ExeHandover<'a> {
    app: &'a tauri::AppHandle,
    state: &'a SidecarState,
    exe: PathBuf,
    new: PathBuf,
    old: PathBuf,
    marker: PathBuf,
    commit: &'a str,
    child: Option<Child>,
    /// The SHA-256 the download was verified against (the channel release's version.json, via
    /// updater.py download-app): swap checks the file against it again once it holds it, and once
    /// it is in place, so a change while the swap waited on a scanner is never installed.
    checked_sha256: String,
}

fn sha256_of(r: &mut dyn std::io::Read) -> std::io::Result<String> {
    use sha2::{Digest, Sha256};
    let mut hasher = Sha256::new();
    std::io::copy(r, &mut hasher)?;
    Ok(hasher.finalize().iter().map(|b| format!("{b:02x}")).collect())
}

impl update_guard::Handover for ExeHandover<'_> {
    fn stop_engine(&mut self) -> Result<bool, String> {
        self.state.updating.store(true, Ordering::SeqCst);
        self.state.shut_down(std::time::Duration::from_secs(10))
    }

    fn swap(&mut self) -> Result<(), String> {
        let checked = &self.checked_sha256;
        update_guard::swap_in_checked(&self.exe, &self.new, &self.old, |r| {
            match sha256_of(r) {
                Ok(now) if now == *checked => Ok(()),
                Ok(_) => Err("The new build changed after it was checked, so it wasn't installed. Try the update again.".into()),
                Err(e) => Err(format!("Could not read the new build to check it again: {e}")),
            }
        })
    }

    fn spawn(&mut self) -> Result<(), String> {
        let _ = std::fs::remove_file(&self.marker);
        deep_link::start_handover(&data_dir());
        INSTANCE.release(); // so the new exe claims it straight away
        self.child = Some(Command::new(&self.exe).args(["--updated-to", self.commit]).spawn().map_err(|e| e.to_string())?);
        if let Some(w) = self.app.get_webview_window("main") {
            let _ = w.hide();
        }
        Ok(())
    }

    fn wait(&mut self) -> update_guard::Start {
        let (marker, commit) = (&self.marker, self.commit);
        let child = &mut self.child;
        let outcome = update_guard::wait_for_start(
            || update_guard::started_as(marker, commit),
            || child.as_mut().is_none_or(|c| c.try_wait().map(|s| s.is_some()).unwrap_or(true)),
            START_TIMEOUT,
            std::time::Duration::from_millis(250),
        );
        let _ = std::fs::remove_file(&self.marker);
        outcome
    }

    fn restore(&mut self) -> Result<(), String> {
        update_guard::restore_previous(&self.exe, &self.old)
    }

    fn resume(&mut self, engine_was_running: bool) {
        self.state.updating.store(false, Ordering::SeqCst);
        // The new exe has ended (only then is an update undone); it may take a moment to let go.
        let dir = data_dir();
        for _ in 0..20 {
            if INSTANCE.reclaim(&dir) {
                break;
            }
            std::thread::sleep(std::time::Duration::from_millis(250));
        }
        deep_link::end_handover(&dir); // only once it's ours again, so a link copy can't take it first
        if engine_was_running {
            // So the restored window works straight away; if this fails, the next call retries.
            if let Ok(mut guard) = self.state.sidecar.lock() {
                let _ = self.state.start_into(&mut guard);
            }
        }
        if let Some(w) = self.app.get_webview_window("main") {
            let _ = w.show();
            let _ = w.set_focus();
        }
    }

    fn exit(&mut self) {
        view_guard::mark_closed(&fabric_view_marker()); // a chosen exit (an update), not a freeze
        self.app.exit(0);
    }
}

/// Downloads the build the channel offers (refusing any other), swaps it in place of this one
/// and starts it, after ending this exe's engine so the new one can take the local API port and
/// the engine's files. This exe is kept as exe.old and this process waits until the new one says
/// it started; if the new one exits first, this exe is put back, its engine restarted if it was
/// running, and it keeps running (HD-022). One still running at the time limit without saying so
/// is left to run: builds from before HD-022 never say.
///
/// `commit` is the build the UI showed. The channel is checked again first, and when it has moved
/// on (a newer Preview was published since), or moves during the download, the build it names
/// now is installed instead, so an update never chases a build the release no longer holds.
#[tauri::command]
async fn update_app(app: tauri::AppHandle, webview: tauri::Webview, state: tauri::State<'_, SidecarState>, commit: String) -> Result<(), String> {
    main_window_only(&webview)?;
    if !update_guard::is_commit(&commit) {
        return Err(format!("{commit} is not a build commit"));
    }
    if !auto_update_allowed() {
        return Err("Your organization rolls out new builds itself, so the app doesn't update itself.".into());
    }
    let exe = app_exe().map_err(|e| e.to_string())?;
    update_guard::can_update_in_place(&exe)?;
    let new = exe.with_extension("exe.new");
    let old = exe.with_extension("exe.old");
    let dest = new.to_string_lossy().into_owned();
    let target = download_offered(&app, commit.to_ascii_lowercase(), &dest);
    let (target, checked_sha256) = match target {
        Ok(t) => t,
        Err(e) => {
            let _ = std::fs::remove_file(&new); // a partial or unchecked download is never left behind
            return Err(e);
        }
    };
    // A signed build takes only an update its own publisher signed (signature.rs): the checksum
    // the download was checked against comes from the same release as the file.
    if let Err(why) = signature::update_allowed(&signature::signer(&exe), &signature::signer(&new)) {
        let _ = std::fs::remove_file(&new);
        return Err(why);
    }
    update_guard::hand_over(&mut ExeHandover {
        app: &app, state: &state, exe, new, old, marker: start_marker(), commit: &target, child: None, checked_sha256,
    })
}

/// Downloads the build the channel offers now to `dest`, following it once if it moves on during
/// the download (update_app). Returns the build downloaded and the SHA-256 it was verified against.
fn download_offered(app: &tauri::AppHandle, mut target: String, dest: &str) -> Result<(String, String), String> {
    for attempt in 0..2 {
        let offered = offered_now()?;
        if offered != target {
            let _ = app.emit("component-log", format!(
                "Build {} was replaced on the update channel by build {}; installing that.", &target[..7], &offered[..7]));
            target = offered;
        }
        // Only the build the accepted check just now offered (update_guard::check_manifest).
        if update_guard::offered(&update_state()).is_none_or(|c| !c.eq_ignore_ascii_case(&target)) {
            return Err(format!("Build {} isn't the build your update channel offers, so it wasn't installed.", &target[..7]));
        }
        if !update_guard::wants_install(BUILD_COMMIT, &update_guard::Seen { commit: target.clone(), published: None }) {
            return Err(format!("This is already build {}, or a local build that doesn't update itself.", &target[..7]));
        }
        // The download runs the updater with its own Python, not the engine, so the engine keeps
        // running until the file is here and checked.
        match stream_tail(app, updater(&["download-app", dest, &target])?) {
            Ok(tail) => {
                return verified_sha256(&tail)
                    .map(|sha| (target, sha))
                    .ok_or_else(|| "The download wasn't checked against its release, so it wasn't installed.".into());
            }
            Err(out) => {
                let last = out.lines().last().unwrap_or_default().trim().to_string();
                if last.starts_with("moved ") && attempt == 0 {
                    continue; // republished meanwhile: check the channel again
                }
                return Err(if last.starts_with("moved ") {
                    "The update channel is being republished. Try again in a few minutes.".into()
                } else if last.is_empty() {
                    "The download failed. Try again in a few minutes.".into()
                } else {
                    last
                });
            }
        }
    }
    Err("The update channel is being republished. Try again in a few minutes.".into())
}

// ---- Fabric's own pages (the Monitoring hub, the OneLake catalog), shown in one second webview
// docked into the page. Fabric pages refuse to load in an iframe, but a separate webview is a
// browser of its own. Both pages share this one view, so they share one Fabric sign-in.

const FABRIC_VIEW: &str = "fabric";
/// The Fabric view in the Monitoring hub's own window (pop-out window "fabric"). It is a second
/// view on the same WebView2 profile, so it shares the sign-in, and it has the same filter.
const FABRIC_POP_OUT_VIEW: &str = "fabric-pop-out";

/// The Fabric view a window of the app shows: the main window's, or the Fabric pop-out's.
fn fabric_view_label(window: &str) -> Result<&'static str, String> {
    match window {
        "main" => Ok(FABRIC_VIEW),
        w if w == pop_out_label("fabric") => Ok(FABRIC_POP_OUT_VIEW),
        other => Err(format!("The {other} window has no Fabric view")),
    }
}
const FABRIC_MONITOR: &str = "https://app.fabric.microsoft.com/monitoringhub?experience=fabric-developer";
const FABRIC_CATALOG: &str = "https://app.fabric.microsoft.com/onelake/explore?experience=fabric-developer";

/// Domains whose cookies count as the Fabric view's sign-in (saved, restored, forgotten).
/// Only for cookies; where the view may go is `FABRIC_VIEW_HOSTS`.
const FABRIC_HOSTS: [&str; 6] = ["microsoft.com", "microsoftonline.com", "powerbi.com", "live.com", "msauth.net", "msftauth.net"];

fn fabric_host(host: &str) -> bool {
    let host = host.trim_start_matches('.');
    FABRIC_HOSTS.iter().any(|d| host == *d || host.ends_with(&format!(".{d}")))
}

/// The only hosts the Fabric view itself navigates to (top-level pages and pop-ups), matched
/// exactly, https only. Images, scripts and frames inside a page aren't filtered by this.
/// The list and its reasons are in docs/security.md (SH-12).
const FABRIC_VIEW_HOSTS: [&str; 8] = [
    "app.fabric.microsoft.com",  // Fabric's portal: Monitoring hub, OneLake catalog, item pages
    "app.powerbi.com",           // Fabric's former portal host; older item links redirect through it
    "login.microsoftonline.com", // Entra ID sign-in and sign-out
    "login.microsoft.com",       // Entra ID's other sign-in host, used on some sign-in redirects
    "login.windows.net",         // Entra ID's legacy sign-in host; older links and redirects still use it
    "device.login.microsoftonline.com", // Entra ID's device sign-in step, where Conditional Access checks the PC
    "autologon.microsoftazuread-sso.com", // Entra ID Seamless SSO: domain-joined PCs sign in without a password
    "login.live.com",            // a guest who signs in with a personal Microsoft account
];

/// What the Fabric view does with a page it is about to open.
#[derive(Debug, PartialEq, Eq)]
enum FabricNav {
    /// Open it in the view.
    Stay,
    /// Open it in the default browser instead.
    Browser,
    /// Open it nowhere.
    Refuse,
}

/// Fabric's pages and sign-in stay in the view; other web links open in the default browser;
/// anything else (http to a Microsoft host, file:, javascript:, ...) is refused. `about:blank`,
/// which the view starts on, is allowed in the view but not as a pop-up. `sign_in_hosts` are the
/// organization's own (`fabric_view_sign_in_hosts`, already checked by `policy_sign_in_hosts`)
/// and follow the same rule as the built-in hosts.
fn fabric_nav(url: &Url, new_window: bool, sign_in_hosts: &[String]) -> FabricNav {
    if url.as_str() == "about:blank" {
        return if new_window { FabricNav::Refuse } else { FabricNav::Stay };
    }
    let host = url.host_str().unwrap_or_default();
    let listed = FABRIC_VIEW_HOSTS.contains(&host) || sign_in_hosts.iter().any(|h| h == host);
    match url.scheme() {
        "https" if listed && url.username().is_empty() && url.password().is_none() && url.port().is_none() => FabricNav::Stay,
        "http" if listed => FabricNav::Refuse,
        "https" | "http" => FabricNav::Browser,
        _ => FabricNav::Refuse,
    }
}

/// Applies `fabric_nav`: true keeps the page in the view.
fn fabric_nav_allows(url: &Url, new_window: bool, sign_in_hosts: &[String]) -> bool {
    match fabric_nav(url, new_window, sign_in_hosts) {
        FabricNav::Stay => true,
        FabricNav::Browser => {
            let _ = open_in_browser(url);
            false
        }
        FabricNav::Refuse => {
            eprintln!("Fabric view: refused to open {}", url.scheme());
            false
        }
    }
}

fn open_in_browser(url: &Url) -> Result<(), String> {
    if !matches!(url.scheme(), "https" | "http") {
        return Err(format!("Not opening {url}"));
    }
    let mut cmd = if cfg!(windows) {
        let mut c = Command::new(system_tool("rundll32.exe"));
        c.args(["url.dll,FileProtocolHandler", url.as_str()]);
        c
    } else {
        let mut c = Command::new("xdg-open");
        c.arg(url.as_str());
        c
    };
    hide_window(&mut cmd);
    cmd.spawn().map(|_| ()).map_err(|e| format!("Could not open the browser: {e}"))
}

/// The page the Fabric view shows: "monitor", "catalog", or an https link to a Fabric item.
fn fabric_page(page: &str, tenant: Option<&str>) -> Result<Url, String> {
    let mut url = match page {
        "monitor" => Url::parse(FABRIC_MONITOR),
        "catalog" => Url::parse(FABRIC_CATALOG),
        link => Url::parse(link),
    }
    .map_err(|e| e.to_string())?;
    if url.scheme() != "https" || url.host_str() != Some("app.fabric.microsoft.com") {
        return Err(format!("Not a Fabric page: {page}"));
    }
    // With the tenant of the account signed in to the app, Fabric skips its
    // "Enter your work or school email" page and goes straight to that directory's sign-in.
    if let Some(tenant) = tenant.filter(|t| t.len() == 36 && t.chars().all(|c| c.is_ascii_hexdigit() || c == '-')) {
        url.query_pairs_mut().append_pair("ctid", tenant).append_pair("noSignUpCheck", "1");
    }
    Ok(url)
}

/// Which page each Fabric view was last sent to, so switching between Monitor and OneLake
/// navigates only when the page changes.
static FABRIC_SHOWN: Mutex<BTreeMap<&'static str, String>> = Mutex::new(BTreeMap::new());

/// Set at start when the last run ended with a Fabric view open (view_guard.rs): no view starts until
/// the person asks (Open Fabric here).
static FABRIC_HELD_BACK: AtomicBool = AtomicBool::new(false);

/// A Fabric view that is starting; it stops counting when this goes out of scope.
struct Starting(&'static str);

static STARTING: Mutex<Vec<&'static str>> = Mutex::new(Vec::new());

impl Starting {
    fn begin(label: &'static str) -> Option<Starting> {
        let mut starting = STARTING.lock().unwrap();
        if starting.contains(&label) {
            return None;
        }
        starting.push(label);
        Some(Starting(label))
    }
}

impl Drop for Starting {
    fn drop(&mut self) {
        STARTING.lock().unwrap().retain(|l| *l != self.0);
    }
}

fn fabric_view_marker() -> PathBuf {
    data_dir().join("fabric-view.open")
}

/// Removes the marker once no Fabric view is left, leaving out `closing`, which is on its way out.
fn forget_fabric_view_marker(app: &tauri::AppHandle, closing: Option<&str>) {
    let open = [FABRIC_VIEW, FABRIC_POP_OUT_VIEW].into_iter().any(|l| Some(l) != closing && app.get_webview(l).is_some());
    if !open {
        view_guard::mark_closed(&fabric_view_marker());
    }
}

/// The main window's close waits for its page to save (view_guard::CloseGate, WR-829).
static MAIN_CLOSE: view_guard::CloseGate = view_guard::CloseGate::new();

/// The main window asks its page to save what it must keep (app.js, app-closing), waits for its
/// close_ready for a few seconds at most, then closes. A second X while it waits does nothing more.
fn close_main_after_save(window: &tauri::Window) {
    if MAIN_CLOSE.requested() == view_guard::OnClose::AlreadyWaiting {
        return;
    }
    if let Err(e) = window.emit_to("main", "app-closing", ()) {
        eprintln!("Could not ask the page to save before closing ({e})");
        MAIN_CLOSE.page_ready();
    }
    let window = window.clone();
    std::thread::spawn(move || {
        if !MAIN_CLOSE.wait(view_guard::SAVE_BEFORE_CLOSE) {
            eprintln!("The page didn't say it had saved within {} seconds; closing anyway", view_guard::SAVE_BEFORE_CLOSE.as_secs());
        }
        close_window(&window);
    });
}

/// The main window's page has saved what it must keep, so the window may close.
#[tauri::command]
fn close_ready(webview: tauri::Webview) -> Result<(), String> {
    main_window_only(&webview)?;
    MAIN_CLOSE.page_ready();
    Ok(())
}

/// Closes a window of the app. A window holding a Fabric view closes that view first, as WebView2
/// asks: destroying the window under a live view could leave the main thread stuck, so Dock back and
/// the title bar's X did nothing and the main window stopped answering (WR-824).
fn close_window(window: &tauri::Window) {
    save_pop_out_place(window);
    let app = window.app_handle();
    if let Ok(label) = fabric_view_label(window.label()) {
        if let Some(view) = app.get_webview(label) {
            FABRIC_SHOWN.lock().unwrap().remove(label);
            if let Err(e) = view.close() {
                eprintln!("Fabric view: could not close it before its window ({e})");
            }
            forget_fabric_view_marker(app, Some(label));
        }
    }
    if let Err(e) = window.destroy() {
        eprintln!("Could not close the {} window ({e})", window.label());
    }
}

/// Shows the calling window's Fabric view over the page's placeholder, creating it the first time.
/// Coordinates are CSS pixels inside the window, which are Tauri's logical pixels.
// Each argument is a field the page sends by name; one struct would change the call the page makes.
#[tauri::command]
#[allow(clippy::too_many_arguments)]
async fn fabric_view_show(
    app: tauri::AppHandle,
    window: tauri::Window,
    x: f64,
    y: f64,
    width: f64,
    height: f64,
    tenant: Option<String>,
    page: Option<String>,
    force: Option<bool>,
    open: Option<bool>,
) -> Result<(), String> {
    let page = page.unwrap_or_else(|| "monitor".into());
    let target = fabric_page(&page, tenant.as_deref())?;
    let position = LogicalPosition::new(x, y);
    let size = LogicalSize::new(width.max(1.0), height.max(1.0));
    let label = fabric_view_label(window.label())?;
    if let Some(view) = app.get_webview(label) {
        view.set_position(position).map_err(|e| e.to_string())?;
        view.set_size(size).map_err(|e| e.to_string())?;
        // force: someone clicked a link, so go there even if it is the page last sent; they may
        // have moved around inside Fabric since.
        let changed = FABRIC_SHOWN.lock().unwrap().insert(label, page.clone()).as_ref() != Some(&page);
        if changed || force.unwrap_or(false) {
            view.navigate(target).map_err(|e| e.to_string())?;
        }
        return view.show().map_err(|e| e.to_string());
    }
    // The last run ended with a Fabric view open (it may have frozen there, WR-824): the page the app
    // reopened on doesn't start the view by itself. open is the person's Open Fabric here.
    view_guard::may_start(&FABRIC_HELD_BACK, open.unwrap_or(false))?;
    // One start at a time for each view: the page asks again on every resize while it starts, and
    // WebView2 may take a while to answer. The start under way shows it.
    let Some(_starting) = Starting::begin(label) else { return Ok(()) };
    // A sign-out whose profile delete was held up finishes before any view uses the profile.
    signin::finish_forget()?;
    if !view_guard::mark_open(&fabric_view_marker()) {
        eprintln!("Fabric view: could not note that it is open; a freeze won't be caught at the next start");
    }
    // Start blank: the saved sign-in goes in before the first Fabric request.
    let blank = Url::parse("about:blank").map_err(|e| e.to_string())?;
    // The organization's identity provider hosts, read once for this view.
    let sign_in_hosts = Arc::new(fabric_view_sign_in_hosts());
    let (app_, for_pop_ups) = (app.clone(), sign_in_hosts.clone());
    let builder = WebviewBuilder::new(label, WebviewUrl::External(blank))
        .on_navigation(move |url| fabric_nav_allows(url, false, &sign_in_hosts))
        .on_new_window(move |url, features| fabric_pop_up(&app_, &for_pop_ups, url, features));
    #[cfg(windows)]
    let builder = match sso::environment(&app) {
        Ok(environment) => builder.with_environment(environment),
        // It didn't start in time: WebView2 isn't answering, and the view would hang on it too.
        Err(view_guard::NoAnswer::Late(e)) => {
            forget_fabric_view_marker(&app, None);
            return Err(e);
        }
        Err(view_guard::NoAnswer::Failed(e)) => {
            eprintln!("Fabric view: Windows sign-in is not available ({e}); Fabric will ask for the account.");
            builder
        }
    };
    // wry creates the controller on the main thread and waits for it with no limit (WR-692).
    let watch = view_guard::Watch::start(view_guard::CREATE_LIMIT, fabric_view_stuck, close_stuck_app);
    let added = window.add_child(builder, position, size);
    watch.done();
    let view = added.map_err(|e| {
        forget_fabric_view_marker(&app, None);
        e.to_string()
    })?;
    for cookie in signin::load() {
        let _ = view.set_cookie(cookie);
    }
    FABRIC_SHOWN.lock().unwrap().insert(label, page);
    view.navigate(target).map_err(|e| e.to_string())?;
    signin::keep_saving(app.clone());
    Ok(())
}

/// What the person sees when Fabric's view has been starting for longer than CREATE_LIMIT. The
/// main thread is stuck waiting for WebView2 then, so the app can't show a page of its own: this is
/// Windows' own message box, on the watch's thread.
const FABRIC_VIEW_STUCK: &str = "Fabric's view still hasn't started after a minute, and KratosForge can't do \
    anything else until it does.\n\nSelect Retry to keep waiting, or Cancel to close KratosForge. If you \
    cancel, changes made since the last autosave are lost. The next time it opens, it won't open Fabric's \
    view by itself.";

#[cfg(windows)]
fn fabric_view_stuck() -> view_guard::Stuck {
    use windows::core::HSTRING;
    use windows::Win32::UI::WindowsAndMessaging::{
        MessageBoxW, IDCANCEL, MB_ICONWARNING, MB_RETRYCANCEL, MB_SETFOREGROUND, MB_TOPMOST,
    };
    let answer = unsafe {
        MessageBoxW(None, &HSTRING::from(FABRIC_VIEW_STUCK), &HSTRING::from("KratosForge"),
                    MB_RETRYCANCEL | MB_ICONWARNING | MB_TOPMOST | MB_SETFOREGROUND)
    };
    if answer == IDCANCEL { view_guard::Stuck::Close } else { view_guard::Stuck::Wait }
}

/// Development builds elsewhere have no WebView2: keep waiting.
#[cfg(not(windows))]
fn fabric_view_stuck() -> view_guard::Stuck {
    eprintln!("{FABRIC_VIEW_STUCK}");
    view_guard::Stuck::Wait
}

/// Cancel on that message box. The main thread can't run the app's own exit, so the process ends
/// here. The engine sees its input close and stops. The Fabric view marker stays, so the next start
/// holds the view back.
fn close_stuck_app() {
    eprintln!("Fabric view: still starting after the person chose to close; ending KratosForge");
    std::process::exit(1);
}

/// Pop-ups the Fabric view opens (sign-in windows, mostly). An allowed one gets a window the app
/// builds itself, with the same navigation and pop-up filter, rather than WebView2's own window,
/// which would share the sign-in but follow any link. The new webview is handed to WebView2 as the
/// pop-up (SetNewWindow), so `window.opener` and postMessage back to the opener keep working.
/// `window_features` puts it in the opener's WebView2 environment, so it shares the sign-in.
fn fabric_pop_up(
    app: &tauri::AppHandle,
    sign_in_hosts: &Arc<Vec<String>>,
    url: Url,
    features: tauri::webview::NewWindowFeatures,
) -> NewWindowResponse<tauri::Wry> {
    use std::sync::atomic::{AtomicUsize, Ordering};
    static NEXT: AtomicUsize = AtomicUsize::new(1);
    if !fabric_nav_allows(&url, true, sign_in_hosts) {
        return NewWindowResponse::Deny;
    }
    let label = format!("{FABRIC_VIEW}-popup-{}", NEXT.fetch_add(1, Ordering::Relaxed));
    let blank = Url::parse("about:blank").expect("about:blank parses");
    let (hosts, app_, hosts_) = (sign_in_hosts.clone(), app.clone(), sign_in_hosts.clone());
    let built = tauri::WebviewWindowBuilder::new(app, label, WebviewUrl::External(blank))
        .window_features(features)
        .title(url.host_str().unwrap_or("Sign in"))
        .on_navigation(move |u| fabric_nav_allows(u, false, &hosts))
        .on_new_window(move |u, f| fabric_pop_up(&app_, &hosts_, u, f))
        .on_document_title_changed(|window, title| {
            let _ = window.set_title(&title);
        })
        .build();
    match built {
        Ok(window) => NewWindowResponse::Create { window },
        Err(e) => {
            // Never fall back to WebView2's own, unfiltered window.
            eprintln!("Fabric view: could not open the pop-up ({e})");
            NewWindowResponse::Deny
        }
    }
}

/// Keeps the Fabric view's sign-in between launches. Microsoft's sign-in cookies are usually
/// session cookies, which WebView2 drops when the app closes, so every launch asked to sign
/// in again. The app saves them every few seconds, encrypted for this Windows user with DPAPI
/// (as Edge and Chrome protect their own cookies), and puts them back when the view opens.
mod signin {
    use std::path::PathBuf;
    use std::sync::atomic::{AtomicU64, Ordering};
    use std::sync::Mutex;
    use std::time::Duration;

    use serde_json::{json, Value};
    use tauri::webview::cookie::{time::OffsetDateTime, Cookie, Expiration, SameSite};
    use tauri::Manager;

    fn file() -> PathBuf {
        super::data_dir().join("fabric-view-signin.bin")
    }

    /// Serialises the sign-in and Fabric cookies; other sites' cookies are left out.
    pub fn encode(cookies: &[Cookie<'_>]) -> Vec<u8> {
        let list: Vec<Value> = cookies
            .iter()
            .filter(|c| c.domain().is_some_and(super::fabric_host))
            .map(|c| {
                json!({
                    "name": c.name(), "value": c.value(), "domain": c.domain(), "path": c.path(),
                    "secure": c.secure().unwrap_or(false), "http_only": c.http_only().unwrap_or(false),
                    "same_site": match c.same_site() { Some(SameSite::Strict) => "strict", Some(SameSite::Lax) => "lax", _ => "none" },
                    "expires": c.expires_datetime().map(|t| t.unix_timestamp()),
                })
            })
            .collect();
        serde_json::to_vec(&list).unwrap_or_default()
    }

    /// The saved cookies that have not expired. Session cookies come back as session cookies.
    pub fn decode(bytes: &[u8], now: i64) -> Vec<Cookie<'static>> {
        let list: Vec<Value> = serde_json::from_slice(bytes).unwrap_or_default();
        list.iter()
            .filter_map(|c| {
                let text = |k: &str| c.get(k).and_then(Value::as_str).map(str::to_owned);
                let expires = c.get("expires").and_then(Value::as_i64);
                if expires.is_some_and(|t| t <= now) {
                    return None;
                }
                let mut cookie = Cookie::build((text("name")?, text("value")?))
                    .domain(text("domain")?)
                    .path(text("path").unwrap_or_else(|| "/".into()))
                    .secure(c.get("secure").and_then(Value::as_bool).unwrap_or(false))
                    .http_only(c.get("http_only").and_then(Value::as_bool).unwrap_or(false))
                    .same_site(match c.get("same_site").and_then(Value::as_str) {
                        Some("strict") => SameSite::Strict,
                        Some("lax") => SameSite::Lax,
                        _ => SameSite::None,
                    })
                    .build();
                cookie.set_expires(match expires.and_then(|t| OffsetDateTime::from_unix_timestamp(t).ok()) {
                    Some(t) => Expiration::DateTime(t),
                    None => Expiration::Session,
                });
                Some(cookie)
            })
            .collect()
    }

    /// Forgets the saved sign-in and signs the open view out (Sign out in the account menu).
    pub fn forget(app: &tauri::AppHandle) {
        // A save still waiting out a lock sees this and takes its file back off the disk, and the
        // next save writes again even if the cookies match the last one saved. Forget never waits
        // for a save: Sign out returns at once.
        FORGETS.fetch_add(1, Ordering::SeqCst);
        if let Err(e) = remove_signin(&file()) {
            eprintln!("Fabric view: could not delete the saved sign-in {} ({e})", file().display());
        }
        let views: Vec<_> = [super::FABRIC_VIEW, super::FABRIC_POP_OUT_VIEW]
            .into_iter()
            .filter_map(|label| app.get_webview(label))
            .collect();
        if views.is_empty() {
            // No view is open, but the profile on disk still holds the cookies that signed it in, so
            // it goes whole. The marker goes first: if WebView2's browser process still holds the
            // profile (a view closed moments ago), the next view deletes it before it starts.
            let _ = std::fs::write(forget_marker(), b"");
            let _ = clear_profile();
        }
        // Both views share the profile, so either one's cookies are the sign-in.
        if let Some(view) = views.first() {
            for cookie in view.cookies().unwrap_or_default() {
                if cookie.domain().is_some_and(super::fabric_host) {
                    let _ = view.delete_cookie(cookie);
                }
            }
        }
        // The pop-out's window closes; the main view hides.
        if let Some(window) = app.get_window(&super::pop_out_label("fabric")) {
            super::close_window(&window);
        }
        if let Some(view) = app.get_webview(super::FABRIC_VIEW) {
            let _ = view.hide();
        }
        // A save may have read the cookies after the first bump but before they were deleted
        // above. Its count is from before this one, so it takes its file back, and anything it
        // already wrote goes now.
        FORGETS.fetch_add(1, Ordering::SeqCst);
        if let Err(e) = remove_signin(&file()) {
            eprintln!("Fabric view: could not delete the saved sign-in {} ({e})", file().display());
        }
    }

    fn profile() -> PathBuf {
        super::data_dir().join("fabric-view")
    }

    /// Says the Fabric view's profile must be deleted before a view uses it again: a sign-out asked
    /// for it while something still held the profile open.
    fn forget_marker() -> PathBuf {
        super::data_dir().join("fabric-view.forget")
    }

    /// Deletes the Fabric view's profile, trying three times over about a second (WebView2's browser
    /// process can hold it briefly after its last view closes), then the marker. False when the
    /// profile is still there.
    fn clear_profile() -> bool {
        for attempt in 0..3 {
            if attempt > 0 {
                std::thread::sleep(Duration::from_millis(400));
            }
            match std::fs::remove_dir_all(profile()) {
                Err(e) if e.kind() != std::io::ErrorKind::NotFound => continue,
                _ if profile().exists() => continue,
                _ => {
                    let _ = std::fs::remove_file(forget_marker());
                    return true;
                }
            }
        }
        eprintln!("Fabric view: the signed-out profile is still in use; it is deleted before the view opens again");
        false
    }

    /// Before a Fabric view starts: a sign-out that couldn't delete the profile is finished now, and
    /// the view doesn't open on a profile that still holds the old sign-in.
    pub fn finish_forget() -> Result<(), String> {
        if !forget_marker().exists() || clear_profile() {
            return Ok(());
        }
        Err("The Fabric view is still finishing your sign-out. Close KratosForge and open it again, then \
             open Fabric."
            .into())
    }

    pub fn load() -> Vec<Cookie<'static>> {
        let Some(sealed) = read_unless_forgotten(&file()) else { return Vec::new() };
        match dpapi::unprotect(&sealed) {
            Ok(bytes) => decode(&bytes, OffsetDateTime::now_utc().unix_timestamp()),
            Err(e) => {
                eprintln!("Fabric view: could not read the saved sign-in ({e})");
                Vec::new()
            }
        }
    }

    /// The sign-in last saved, with FORGETS as it was then: after a sign-out it no longer matches.
    static LAST: Mutex<(u64, Vec<u8>)> = Mutex::new((0, Vec::new()));
    static STARTED: Mutex<bool> = Mutex::new(false);
    /// How many sign-outs there have been. A save that started before one never stays on disk.
    static FORGETS: AtomicU64 = AtomicU64::new(0);

    /// Saves the cookies read after FORGETS was `forgets`.
    fn save(cookies: &[Cookie<'_>], forgets: u64) {
        let bytes = encode(cookies);
        let mut last = LAST.lock().unwrap();
        if already_saved(&last, forgets, &bytes) {
            return;
        }
        match dpapi::protect(&bytes) {
            Ok(sealed) => {
                // Its own thread, so it may wait out a lock for as long as an update does.
                let saved = save_unless_forgotten(&file(), &sealed, forgets, |path, bytes| {
                    crate::update_guard::replace_file(path, bytes, 60)
                });
                match saved {
                    Ok(true) => {
                        // The old sign-in is overwritten, so a delete still owed from a sign-out is done.
                        let _ = std::fs::remove_file(still_to_delete(&file()));
                        *last = (forgets, bytes)
                    }
                    Ok(false) => {}
                    Err(e) => eprintln!("Fabric view: could not save the sign-in to {} ({e}); it is tried again in a few seconds", file().display()),
                }
            }
            Err(e) => eprintln!("Fabric view: could not save the sign-in ({e})"),
        }
    }

    /// Writes the sealed sign-in, then removes it again if a sign-out came after the save began
    /// (`forgets` is FORGETS as it was then): a save that waited out a lock never lands after a
    /// sign-out and brings the sign-in back on the next start. False when it was taken back. A
    /// sign-out that comes after the check removes the file itself.
    fn save_unless_forgotten(
        path: &std::path::Path,
        sealed: &[u8],
        forgets: u64,
        write: impl FnOnce(&std::path::Path, &[u8]) -> std::io::Result<()>,
    ) -> std::io::Result<bool> {
        if FORGETS.load(Ordering::SeqCst) != forgets {
            return Ok(false);
        }
        write(path, sealed)?;
        if FORGETS.load(Ordering::SeqCst) != forgets {
            let _ = remove_signin(path);
            return Ok(false);
        }
        Ok(true)
    }

    /// True when `bytes` were the last sign-in saved and no sign-out has come since.
    fn already_saved(last: &(u64, Vec<u8>), forgets: u64, bytes: &[u8]) -> bool {
        last.0 == forgets && last.1 == bytes
    }

    /// Says the saved sign-in beside it must be deleted, not loaded: a sign-out couldn't delete it.
    fn still_to_delete(path: &std::path::Path) -> PathBuf {
        path.with_extension("forget")
    }

    /// Deletes the saved sign-in, waiting up to about 3 seconds while antivirus or the search
    /// indexer has the freshly written file open. Missing is fine. If it still can't, a marker
    /// says so, and the next start deletes the file instead of signing in with it.
    fn remove_signin(path: &std::path::Path) -> std::io::Result<()> {
        let removed = crate::update_guard::remove_file_retrying(path, 12);
        if removed.is_err() {
            let _ = std::fs::write(still_to_delete(path), b"");
        }
        removed
    }

    /// The saved sign-in, or None when there is none or a sign-out still owes its delete (which
    /// is tried again now).
    fn read_unless_forgotten(path: &std::path::Path) -> Option<Vec<u8>> {
        let marker = still_to_delete(path);
        if marker.exists() {
            if crate::update_guard::remove_file_retrying(path, 12).is_ok() {
                let _ = std::fs::remove_file(&marker);
            }
            return None;
        }
        std::fs::read(path).ok()
    }

    /// Reads the view's cookies on a thread of its own: on Windows, reading them from a
    /// command or an event handler deadlocks (WebView2 answers on the main thread).
    pub fn keep_saving(app: tauri::AppHandle) {
        let mut started = STARTED.lock().unwrap();
        if *started || !dpapi::AVAILABLE {
            return;
        }
        *started = true;
        std::thread::spawn(move || loop {
            std::thread::sleep(Duration::from_secs(5));
            // Either view will do: they share one profile.
            let view = app.get_webview(super::FABRIC_VIEW).or_else(|| app.get_webview(super::FABRIC_POP_OUT_VIEW));
            if let Some(view) = view {
                // Counted before the cookies are read, so a sign-out that deletes them while they
                // are read here makes this save stale.
                let forgets = FORGETS.load(Ordering::SeqCst);
                if let Ok(cookies) = view.cookies() {
                    save(&cookies, forgets);
                }
            }
        });
    }

    #[cfg(windows)]
    mod dpapi {
        use windows::Win32::Foundation::{LocalFree, HLOCAL};
        use windows::Win32::Security::Cryptography::{
            CryptProtectData, CryptUnprotectData, CRYPTPROTECT_UI_FORBIDDEN, CRYPT_INTEGER_BLOB,
        };

        pub const AVAILABLE: bool = true;

        fn run(data: &[u8], seal: bool) -> Result<Vec<u8>, String> {
            let input = CRYPT_INTEGER_BLOB { cbData: data.len() as u32, pbData: data.as_ptr() as *mut u8 };
            let mut output = CRYPT_INTEGER_BLOB::default();
            unsafe {
                if seal {
                    CryptProtectData(&input, windows::core::w!("Fabric Desktop sign-in"), None, None, None,
                                     CRYPTPROTECT_UI_FORBIDDEN, &mut output)
                } else {
                    CryptUnprotectData(&input, None, None, None, None, CRYPTPROTECT_UI_FORBIDDEN, &mut output)
                }
                .map_err(|e| e.to_string())?;
                let bytes = std::slice::from_raw_parts(output.pbData, output.cbData as usize).to_vec();
                LocalFree(Some(HLOCAL(output.pbData as _)));
                Ok(bytes)
            }
        }

        pub fn protect(data: &[u8]) -> Result<Vec<u8>, String> {
            run(data, true)
        }

        pub fn unprotect(data: &[u8]) -> Result<Vec<u8>, String> {
            run(data, false)
        }
    }

    /// Only Windows has DPAPI; elsewhere (development builds) nothing is saved.
    #[cfg(not(windows))]
    mod dpapi {
        pub const AVAILABLE: bool = false;

        pub fn protect(_: &[u8]) -> Result<Vec<u8>, String> {
            Err("not supported on this platform".into())
        }

        pub fn unprotect(_: &[u8]) -> Result<Vec<u8>, String> {
            Err("not supported on this platform".into())
        }
    }

    #[cfg(test)]
    mod tests {
        use super::*;

        #[test]
        fn keeps_sign_in_cookies_and_drops_expired_and_foreign_ones() {
            let session = Cookie::build(("ESTSAUTH", "abc")).domain("login.microsoftonline.com").path("/")
                .secure(true).http_only(true).same_site(SameSite::None).build();
            let mut expired = Cookie::build(("old", "1")).domain(".powerbi.com").path("/").build();
            expired.set_expires(OffsetDateTime::from_unix_timestamp(100).unwrap());
            let foreign = Cookie::build(("ad", "x")).domain("example.com").path("/").build();
            let back = decode(&encode(&[session, expired, foreign]), 1_000);
            assert_eq!(back.len(), 1);
            assert_eq!((back[0].name(), back[0].value(), back[0].domain()), ("ESTSAUTH", "abc", Some("login.microsoftonline.com")));
            assert_eq!(back[0].expires(), Some(Expiration::Session));
            assert_eq!((back[0].http_only(), back[0].secure(), back[0].same_site()), (Some(true), Some(true), Some(SameSite::None)));
        }

        #[test]
        fn a_save_that_lands_after_a_sign_out_is_taken_back_off_the_disk() {
            let dir = std::env::temp_dir().join(format!("kf-signin-{}", std::process::id()));
            std::fs::create_dir_all(&dir).unwrap();
            let path = dir.join("fabric-view-signin.bin");

            // Nothing forgotten: the save stays.
            let before = FORGETS.load(Ordering::SeqCst);
            assert!(save_unless_forgotten(&path, b"one", before, |p, b| std::fs::write(p, b)).unwrap());
            assert!(path.exists());

            // A sign-out while the write waits out a lock: the write lands, then goes.
            let before = FORGETS.load(Ordering::SeqCst);
            let kept = save_unless_forgotten(&path, b"two", before, |p, b| {
                FORGETS.fetch_add(1, Ordering::SeqCst);
                let _ = std::fs::remove_file(p);
                std::fs::write(p, b)
            })
            .unwrap();
            assert!(!kept);
            assert!(!path.exists());

            // A save that began before a sign-out doesn't write at all.
            let stale = FORGETS.load(Ordering::SeqCst);
            FORGETS.fetch_add(1, Ordering::SeqCst);
            assert!(!save_unless_forgotten(&path, b"three", stale, |_, _| panic!("must not write")).unwrap());
            let _ = std::fs::remove_dir_all(&dir);
        }

        #[test]
        fn a_sign_in_a_sign_out_couldnt_delete_is_deleted_at_the_next_start_not_loaded() {
            let dir = std::env::temp_dir().join(format!("kf-signin-owed-{}", std::process::id()));
            let _ = std::fs::remove_dir_all(&dir);
            std::fs::create_dir_all(&dir).unwrap();
            let path = dir.join("fabric-view-signin.bin");
            std::fs::write(&path, b"sealed").unwrap();
            assert_eq!(read_unless_forgotten(&path).as_deref(), Some(&b"sealed"[..]));
            // The sign-out's delete was refused, so it left the marker.
            std::fs::write(still_to_delete(&path), b"").unwrap();
            assert_eq!(read_unless_forgotten(&path), None);
            assert!(!path.exists() && !still_to_delete(&path).exists(), "deleted, and the marker with it");
            assert_eq!(read_unless_forgotten(&path), None);
            let _ = std::fs::remove_dir_all(&dir);
        }

        #[test]
        fn a_sign_out_makes_the_next_save_write_even_with_the_same_cookies() {
            let last = (3, b"cookies".to_vec());
            assert!(already_saved(&last, 3, b"cookies"));
            assert!(!already_saved(&last, 4, b"cookies"), "a sign-out came since");
            assert!(!already_saved(&last, 3, b"other"));
        }
    }
}

/// The Fabric view gets its own WebView2 environment that may sign in with the Windows account
/// (AllowSingleSignOnUsingOSPrimaryAccount), so a work account signed in to Windows needs no
/// password. It uses its own profile folder: WebView2 refuses two option sets on one folder.
#[cfg(windows)]
mod sso {
    use webview2_com::Microsoft::Web::WebView2::Win32::{
        CreateCoreWebView2EnvironmentWithOptions, ICoreWebView2Environment, ICoreWebView2EnvironmentOptions,
    };
    use webview2_com::{CoreWebView2EnvironmentOptions, CreateCoreWebView2EnvironmentCompletedHandler};
    use windows::core::{HSTRING, PCWSTR};
    use windows::Win32::Foundation::E_POINTER;

    /// COM objects are not Send; this one is only created and used on the main thread.
    struct OnMainThread(ICoreWebView2Environment);
    unsafe impl Send for OnMainThread {}

    /// The environment, started on the main thread and waited for here, off it (a command's thread):
    /// the main thread goes back to its own message loop, which delivers WebView2's answer. Before,
    /// the main thread waited in a loop of its own with no time limit, so a WebView2 that never
    /// answered froze the app (WR-824).
    pub fn environment(app: &tauri::AppHandle) -> Result<ICoreWebView2Environment, super::view_guard::NoAnswer> {
        let folder = super::data_dir().join("fabric-view");
        let (tx, rx) = std::sync::mpsc::channel();
        app.run_on_main_thread(move || {
            let answer = tx.clone();
            if let Err(e) = start(&folder, move |result| {
                let _ = answer.send(result.map(OnMainThread));
            }) {
                let _ = tx.send(Err(e));
            }
        })
        .map_err(|e| super::view_guard::NoAnswer::Failed(e.to_string()))?;
        super::view_guard::wait_for(&rx, super::view_guard::START_LIMIT, "The Fabric view").map(|env| env.0)
    }

    /// Asks WebView2 for the environment; `done` gets the answer later, from the main thread's loop.
    fn start(
        folder: &std::path::Path,
        done: impl FnOnce(Result<ICoreWebView2Environment, String>) + 'static,
    ) -> Result<(), String> {
        let options = CoreWebView2EnvironmentOptions::default();
        unsafe {
            // The arguments wry uses for the main view, except that SmartScreen stays on here
            // (SH-12): this view shows web pages, and it only visits Microsoft's own hosts.
            options.set_additional_browser_arguments("--disable-features=msWebOOUI,msPdfOOUI".to_string());
            options.set_allow_single_sign_on_using_os_primary_account(true);
        }
        unsafe {
            CreateCoreWebView2EnvironmentWithOptions(
                PCWSTR::null(),
                &HSTRING::from(folder.as_os_str()),
                &ICoreWebView2EnvironmentOptions::from(options),
                &CreateCoreWebView2EnvironmentCompletedHandler::create(Box::new(move |error_code, environment| {
                    let result = (|| {
                        error_code?;
                        environment.ok_or_else(|| windows::core::Error::from(E_POINTER))
                    })();
                    done(result.map_err(|e| e.to_string()));
                    Ok(())
                })),
            )
        }
        .map_err(|e| e.to_string())
    }
}

#[tauri::command]
async fn fabric_view_hide(app: tauri::AppHandle, window: tauri::Window) -> Result<(), String> {
    match app.get_webview(fabric_view_label(window.label())?) {
        Some(view) => view.hide().map_err(|e| e.to_string()),
        None => Ok(()),
    }
}

/// back, reload, home (the page's own start: page is "monitor" or "catalog"),
/// or browser (open the current page in the default browser).
#[tauri::command]
async fn fabric_view_action(app: tauri::AppHandle, window: tauri::Window, action: String, page: Option<String>) -> Result<(), String> {
    let label = fabric_view_label(window.label())?;
    let view = app.get_webview(label).ok_or("The Fabric view is not open")?;
    match action.as_str() {
        "back" => view.eval("history.back()").map_err(|e| e.to_string()),
        "reload" => view.reload().map_err(|e| e.to_string()),
        "home" => {
            let page = page.unwrap_or_else(|| "monitor".into());
            let url = fabric_page(&page, None)?;
            FABRIC_SHOWN.lock().unwrap().insert(label, page);
            view.navigate(url).map_err(|e| e.to_string())
        }
        "browser" => open_in_browser(&view.url().map_err(|e| e.to_string())?),
        _ => Err(format!("unknown action {action}")),
    }
}

/// The Fabric page the calling window's view shows, without its query or fragment, so the page can
/// offer to open the same item itself (Open in KratosForge). None when it isn't on Fabric.
#[tauri::command]
async fn fabric_view_url(app: tauri::AppHandle, window: tauri::Window) -> Result<Option<String>, String> {
    let label = fabric_view_label(window.label())?;
    let Some(view) = app.get_webview(label) else { return Ok(None) };
    Ok(fabric_page_address(&view.url().map_err(|e| e.to_string())?))
}

fn fabric_page_address(url: &Url) -> Option<String> {
    if url.scheme() != "https" || url.host_str() != Some("app.fabric.microsoft.com") {
        return None;
    }
    let mut page = url.clone();
    page.set_query(None);
    page.set_fragment(None);
    let _ = page.set_username("");
    let _ = page.set_password(None);
    let _ = page.set_port(None);
    Some(page.to_string())
}

/// Signs the Fabric view out and forgets its saved sign-in; the sidecar forgets its own.
#[tauri::command]
async fn fabric_view_sign_out(app: tauri::AppHandle) -> Result<(), String> {
    signin::forget(&app);
    Ok(())
}

// ---- Pop-out windows (Preview): a section of a page in a window of its own, to keep on another
// screen. Each is the app's own page (index.html?popout=<section>) in a second window, with the same
// policy as the main window; the UI draws only that section there. The Fabric one shows its own
// Fabric view (FABRIC_POP_OUT_VIEW). A window closes with the main window. docs/user-guide.md#pop-out-windows-preview

/// The sections that pop out, with their window titles: Monitor's From KratosForge list and
/// Fabric's Monitoring hub.
const POP_OUTS: [(&str, &str); 3] = [("runs", "From KratosForge"), ("fabric", "Fabric Monitoring hub"), ("report", "Notebook report")];
const POP_OUT_PREFIX: &str = "pop-out-";

fn pop_out_label(section: &str) -> String {
    format!("{POP_OUT_PREFIX}{section}")
}

fn pop_out_title(section: &str) -> Result<&'static str, String> {
    POP_OUTS.iter().find(|(s, _)| *s == section).map(|(_, t)| *t).ok_or_else(|| format!("Not a section that pops out: {section}"))
}

/// Where each pop-out window was when it last closed, in logical pixels, kept on this PC.
fn pop_out_places_file() -> PathBuf {
    data_dir().join("pop-out-windows.json")
}

fn pop_out_places() -> Value {
    std::fs::read_to_string(pop_out_places_file()).ok().and_then(|t| serde_json::from_str(t.trim_start_matches('\u{feff}')).ok()).unwrap_or(json!({}))
}

/// A saved place, if it is a sensible size: [x, y, width, height].
fn saved_place(places: &Value, section: &str) -> Option<[f64; 4]> {
    let p = places.get(section)?;
    let n = |k: &str| p.get(k).and_then(Value::as_f64).filter(|v| v.is_finite());
    let place = [n("x")?, n("y")?, n("width")?, n("height")?];
    (place[2] >= 200.0 && place[3] >= 150.0 && place[2] <= 20000.0 && place[3] <= 20000.0).then_some(place)
}

/// True when the window's top-left corner, plus a bit of its title bar, is on one of the screens,
/// so a window last left on a screen that has since been unplugged opens centered instead.
fn place_on_screen(place: [f64; 4], screens: &[(f64, f64, f64, f64, f64)]) -> bool {
    screens.iter().any(|&(x, y, w, h, scale)| {
        let (px, py) = ((place[0] + 40.0) * scale, (place[1] + 10.0) * scale);
        px >= x && py >= y && px < x + w && py < y + h
    })
}

fn save_pop_out_place(window: &tauri::Window) {
    let Some(section) = window.label().strip_prefix(POP_OUT_PREFIX) else { return };
    let (Ok(scale), Ok(pos), Ok(size)) = (window.scale_factor(), window.outer_position(), window.inner_size()) else { return };
    if window.is_minimized().unwrap_or(false) || window.is_maximized().unwrap_or(false) {
        return;
    }
    let (pos, size) = (pos.to_logical::<f64>(scale), size.to_logical::<f64>(scale));
    let mut places = pop_out_places();
    if !places.is_object() {
        places = json!({});
    }
    places[section] = json!({"x": pos.x, "y": pos.y, "width": size.width, "height": size.height});
    // A window closing waits for this, so a lock is waited out for about a second at most.
    if let Err(e) = update_guard::replace_file(&pop_out_places_file(), places.to_string().as_bytes(), 5) {
        eprintln!("Pop-out window: could not remember where {section} was in {} ({e})", pop_out_places_file().display());
    }
}

/// The app's own pages, which are all a pop-out window shows (tauri://localhost elsewhere,
/// http://tauri.localhost on Windows).
fn is_app_page(url: &Url) -> bool {
    url.username().is_empty() && url.password().is_none() && url.port().is_none()
        && matches!((url.scheme(), url.host_str()), ("tauri", Some("localhost")) | ("http" | "https", Some("tauri.localhost")))
}

/// The main window and the pop-out windows stay on the app's own pages; a web link opens in the
/// default browser.
fn app_page(url: &Url) -> bool {
    if is_app_page(url) {
        return true;
    }
    if matches!(url.scheme(), "https" | "http") {
        let _ = open_in_browser(url);
    }
    false
}

/// A new window asked for by the app's own page (a link opened with Ctrl or Shift, window.open):
/// always denied. An https link opens in the default browser, and nothing opens inside the app. Without this, WebView2
/// would open a window of its own, with no navigation filter.
fn app_new_window(url: Url, _features: tauri::webview::NewWindowFeatures) -> NewWindowResponse<tauri::Wry> {
    if new_window_opens_in_browser(&url) {
        let _ = open_in_browser(&url);
    }
    NewWindowResponse::Deny
}

/// The same rule as open_link: https only.
fn new_window_opens_in_browser(url: &Url) -> bool {
    url.scheme() == "https" && !is_app_page(url)
}

/// The main window, from tauri.conf.json (where it has "create": false), with the same filters as
/// the pop-out windows: the config file can't give a window a navigation or new-window filter.
fn build_main_window(app: &tauri::App) -> tauri::Result<()> {
    let config = app.config().app.windows.iter().find(|w| w.label == "main").cloned()
        .expect("tauri.conf.json has the main window");
    tauri::WebviewWindowBuilder::from_config(app, &config)?
        .on_navigation(app_page)
        .on_new_window(app_new_window)
        .build()
        .map(|_| ())
}

/// Opens a section in its own window, or brings its window forward if it is open already.
#[tauri::command]
async fn pop_out_open(app: tauri::AppHandle, section: String, on_top: Option<bool>) -> Result<(), String> {
    let title = pop_out_title(&section)?;
    let label = pop_out_label(&section);
    if let Some(window) = app.get_window(&label) {
        let _ = window.unminimize();
        window.show().map_err(|e| e.to_string())?;
        return window.set_focus().map_err(|e| e.to_string());
    }
    let url = WebviewUrl::App(format!("index.html?popout={section}").into());
    let builder = tauri::WebviewWindowBuilder::new(&app, &label, url)
        .title(format!("KratosForge · {title}"))
        .min_inner_size(360.0, 260.0)
        .zoom_hotkeys_enabled(true)  // Ctrl+= / Ctrl+- / Ctrl+0, as in the main window (tauri.conf.json)
        .always_on_top(on_top.unwrap_or(false))
        .on_navigation(app_page)
        .on_new_window(app_new_window);
    let screens: Vec<_> = app.available_monitors().unwrap_or_default().iter()
        .map(|m| (m.position().x as f64, m.position().y as f64, m.size().width as f64, m.size().height as f64, m.scale_factor()))
        .collect();
    let builder = match saved_place(&pop_out_places(), &section).filter(|p| place_on_screen(*p, &screens)) {
        Some([x, y, w, h]) => builder.position(x, y).inner_size(w, h),
        None => builder.inner_size(match section.as_str() { "fabric" => 1100.0, "report" => 920.0, _ => 720.0 }, 640.0).center(),
    };
    builder.build().map_err(|e| e.to_string())?;
    let _ = app.emit("pop-out", json!({"section": section, "open": true}));
    Ok(())
}

/// Closes a section's window, which puts the section back in the main window (Dock back).
#[tauri::command]
async fn pop_out_close(app: tauri::AppHandle, section: String) -> Result<(), String> {
    pop_out_title(&section)?;
    if let Some(window) = app.get_window(&pop_out_label(&section)) {
        close_window(&window);
    }
    Ok(())
}

/// Keep on top, for the window that asks.
#[tauri::command]
async fn pop_out_on_top(window: tauri::Window, on: bool) -> Result<(), String> {
    if !window.label().starts_with(POP_OUT_PREFIX) {
        return Err("Only a pop-out window stays on top".into());
    }
    window.set_always_on_top(on).map_err(|e| e.to_string())
}

/// The sections open in their own windows right now.
#[tauri::command]
fn pop_out_list(app: tauri::AppHandle) -> Vec<String> {
    POP_OUTS.iter().filter(|(s, _)| app.get_window(&pop_out_label(s)).is_some()).map(|(s, _)| s.to_string()).collect()
}

/// A Fabric link clicked in a pop-out window opens in the main window's Fabric view, which brings
/// the main window forward. Only Fabric pages (fabric_page) are passed on.
#[tauri::command]
async fn pop_out_open_in_fabric(app: tauri::AppHandle, page: String) -> Result<(), String> {
    fabric_page(&page, None)?;
    let main = app.get_webview_window("main").ok_or("The main window is not open")?;
    main.emit_to("main", "pop-out-open-in-fabric", page).map_err(|e| e.to_string())?;
    let _ = main.unminimize();
    main.set_focus().map_err(|e| e.to_string())
}

/// App Studio's AI tiles: opens the tile's key page in a window of its own (ai_signin.rs), or brings
/// it forward. One at a time: another tile's window is closed first.
#[tauri::command]
async fn ai_sign_in_open(app: tauri::AppHandle, tile: String) -> Result<(), String> {
    let (id, page, _) = ai_signin::tile(&tile).ok_or("Not an AI tile with a key page")?;
    if let Some(window) = app.get_webview_window(ai_signin::LABEL) {
        if window.url().ok().is_some_and(|u| ai_signin::allows(id, &u)) {
            let _ = window.unminimize();
            return window.set_focus().map_err(|e| e.to_string());
        }
        let _ = window.destroy();
    }
    let url = Url::parse(page).map_err(|e| e.to_string())?;
    let tile_id = id.to_string();
    tauri::WebviewWindowBuilder::new(&app, ai_signin::LABEL, WebviewUrl::External(url))
        .title("Sign in")
        .inner_size(1000.0, 760.0)
        .center()
        .devtools(false)
        .data_directory(data_dir().join("ai-signin-webview"))
        .on_navigation(move |u| ai_signin::allows(&tile_id, u))
        .on_new_window(|_, _| NewWindowResponse::Deny)
        .on_download(|_, _| false)
        .on_document_title_changed(|window, title| {
            let _ = window.set_title(&title);
        })
        .build()
        .map_err(|e| e.to_string())?;
    let _ = app.emit("ai-signin", json!({"tile": id, "open": true}));
    Ok(())
}

/// Closes the AI tile's window, once its key is kept or the person cancels.
#[tauri::command]
async fn ai_sign_in_close(app: tauri::AppHandle) -> Result<(), String> {
    match app.get_webview_window(ai_signin::LABEL) {
        Some(window) => window.destroy().map_err(|e| e.to_string()),
        None => Ok(()),
    }
}

fn on_window_event(window: &tauri::Window, event: &tauri::WindowEvent) {
    match event {
        // The title bar's X, Alt+F4 or WM_CLOSE: the window closes the same way as Dock back.
        tauri::WindowEvent::CloseRequested { api, .. } => {
            api.prevent_close();
            if window.label() == "main" {
                close_main_after_save(window);
            } else {
                close_window(window);
            }
        }
        tauri::WindowEvent::Destroyed => {
            let app = window.app_handle();
            if let Some(section) = window.label().strip_prefix(POP_OUT_PREFIX) {
                let _ = app.emit("pop-out", json!({"section": section, "open": false}));
            } else if window.label() == ai_signin::LABEL {
                let _ = app.emit("ai-signin", json!({"open": false}));
            } else if window.label() == "main" {
                // Pop-out windows don't outlive the app: closing the main window closes them.
                for (label, other) in app.windows() {
                    if label.starts_with(POP_OUT_PREFIX) {
                        close_window(&other);
                    }
                }
                // The app is ending cleanly, with every Fabric view closed above.
                view_guard::mark_closed(&fabric_view_marker());
            }
        }
        _ => {}
    }
}

/// Opens a link from Settings or Help in the default browser: https only, or a mailto: address
/// for an organization's support contact.
#[tauri::command]
fn open_link(url: String) -> Result<(), String> {
    let url = Url::parse(&url).map_err(|e| e.to_string())?;
    match url.scheme() {
        "https" => open_in_browser(&url),
        "mailto" => open_with_handler(url.as_str(), "the mail app"),
        other => Err(format!("Not opening a {other} link")),
    }
}

/// Hands a link to the app Windows has registered for its scheme (mailto:, vscode:).
fn open_with_handler(link: &str, what: &str) -> Result<(), String> {
    let mut cmd = if cfg!(windows) {
        let mut c = Command::new(system_tool("rundll32.exe"));
        c.args(["url.dll,FileProtocolHandler", link]);
        c
    } else {
        let mut c = Command::new("xdg-open");
        c.arg(link);
        c
    };
    hide_window(&mut cmd);
    cmd.spawn().map(|_| ()).map_err(|e| format!("Could not open {what}: {e}"))
}

/// "Open in VS Code" on a notebook: opens a notebook file, or a folder of notebooks, in VS Code
/// (or VS Code Insiders). Only an existing .ipynb file or folder inside a notebooks folder the app
/// knows, so a page can't open anything else.
#[tauri::command]
fn open_in_vscode(path: String, insiders: bool) -> Result<(), String> {
    if !vscode_link::may_look_at(&path) {
        return Err(format!("Not a notebook or folder on this PC: {path}"));
    }
    let p = PathBuf::from(&path);
    let notebook = p.is_file() && p.extension().is_some_and(|e| e.eq_ignore_ascii_case("ipynb"));
    if !(notebook || p.is_dir()) || !p.is_absolute() {
        return Err(format!("Not a notebook or folder: {path}"));
    }
    if !vscode_link::inside(&p, &notebook_folders()) {
        return Err(format!("Not in the notebooks folder or a repository opened in Source control: {path}"));
    }
    let link = vscode_link::open_link(&p, insiders)?;
    open_with_handler(&link, if insiders { "VS Code Insiders. Is it installed?" } else { "VS Code. Is it installed?" })
}

/// Open in SSMS on the Warehouse page: where SSMS is. `chosen` is a folder or ssms.exe the person
/// picked earlier ("Choose SSMS's folder…"), used when it still holds SSMS; otherwise SSMS 22, then
/// 21, where they install by default. Only an ssms.exe signed by Microsoft counts. None when none is
/// found. The page only learns whether SSMS was found: open_in_ssms finds it again itself.
#[tauri::command]
fn ssms_find(chosen: Option<String>) -> Option<String> {
    find_ssms(chosen).and_then(|p| p.to_str().map(String::from))
}

fn find_ssms(chosen: Option<String>) -> Option<PathBuf> {
    if let Some(c) = chosen.filter(|c| vscode_link::may_look_at(c)) {
        let p = PathBuf::from(&c);
        let exe = if p.is_dir() { p.join("SSMS.exe") } else { p };
        if ssms_link::named_ssms(&exe) && exe.is_file() && ssms_trusted(&exe).is_ok() {
            return Some(exe);
        }
    }
    let pf = std::env::var_os("ProgramFiles").map(PathBuf::from).unwrap_or_else(|| PathBuf::from(r"C:\Program Files"));
    ssms_link::candidates(&pf).into_iter().find(|p| p.is_file() && ssms_trusted(p).is_ok())
}

/// SSMS is started only when Windows trusts its signature and it names Microsoft (ssms_link.rs).
fn ssms_trusted(exe: &Path) -> Result<(), String> {
    ssms_link::microsoft_signed(&signature::signer(exe))
}

/// Opens SSMS on a warehouse, signed in with Microsoft Entra (ssms_link.rs). The page never names
/// the program: SSMS is found here (find_ssms, from `chosen` or the default folders) and must be
/// signed by Microsoft. `query`, when given, is written to a .sql file in the app's data folder
/// (ssms\) and opened in a query window. Files there older than a day are removed first.
#[tauri::command]
fn open_in_ssms(chosen: Option<String>, server: String, database: String, user: String, query: Option<String>) -> Result<(), String> {
    let program = find_ssms(chosen).ok_or("SSMS signed by Microsoft isn't on this PC, so it wasn't opened.")?;
    ssms_trusted(&program)?;
    ssms_link::args(&server, &database, &user, None)?;  // the connection is checked before any file is written
    let file = match query.filter(|q| !q.trim().is_empty()) {
        None => None,
        Some(q) if q.len() > ssms_link::QUERY_MAX => return Err("The query is too long to hand to SSMS.".into()),
        Some(q) => {
            let dir = data_dir().join("ssms");
            std::fs::create_dir_all(&dir).map_err(|e| format!("Couldn't save the query for SSMS: {e}"))?;
            let day = std::time::Duration::from_secs(24 * 3600);
            for old in std::fs::read_dir(&dir).into_iter().flatten().flatten() {
                let stale = old.metadata().and_then(|m| m.modified()).ok()
                    .and_then(|t| t.elapsed().ok()).is_some_and(|age| age > day);
                if stale && old.path().extension().is_some_and(|e| e == "sql") {
                    let _ = std::fs::remove_file(old.path());
                }
            }
            let stamp = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map(|d| d.as_millis()).unwrap_or(0);
            let path = dir.join(ssms_link::query_file_name(&database, stamp));
            std::fs::write(&path, q).map_err(|e| format!("Couldn't save the query for SSMS: {e}"))?;
            Some(path)
        }
    };
    let args = ssms_link::args(&server, &database, &user, file.as_deref())?;
    Command::new(&program).args(&args).spawn().map(|_| ()).map_err(|e| format!("Couldn't open SSMS: {e}"))
}

/// "Open in VS Code (MSSQL extension)" on the Warehouse page: VS Code's MSSQL extension, connected
/// to the warehouse with Microsoft Entra (ssms_link::mssql_link).
#[tauri::command]
fn open_in_mssql(server: String, database: String, user: String) -> Result<(), String> {
    let link = ssms_link::mssql_link(&server, &database, &user)?;
    open_with_handler(&link, "VS Code. Is it installed, with the MSSQL extension?")
}

/// The folders Open in VS Code may open: the app's notebooks folder and the repositories opened
/// in Source control (git_repos.json, as git_service.py keeps it).
fn notebook_folders() -> Vec<PathBuf> {
    let dir = data_dir();
    let repos: Value = std::fs::read_to_string(dir.join("git_repos.json")).ok()
        .and_then(|t| serde_json::from_str(&t).ok()).unwrap_or(Value::Null);
    let mut out = vec![dir.join("notebooks")];
    out.extend(repos["repos"].as_array().into_iter().flatten().filter_map(|r| r["path"].as_str()).map(PathBuf::from));
    out
}

/// "Add to VS Code" (Settings > Integrations): asks VS Code, or VS Code Insiders, to add the
/// KratosForge MCP server for a connected tool. VS Code shows the entry and asks before adding it.
/// The link is built here from the id and the launcher's fixed path (vscode_link.rs).
#[tauri::command]
fn add_to_vscode(client_id: String, insiders: bool) -> Result<(), String> {
    let launcher = data_dir().join("bin").join(if cfg!(windows) { "fabric-desktop-mcp.cmd" } else { "fabric-desktop-mcp" });
    if !launcher.is_file() {
        return Err("Turn on Let AI tools connect first: that sets up the command VS Code runs.".into());
    }
    let link = vscode_link::install_link(&launcher, &client_id, insiders)?;
    open_with_handler(&link, if insiders { "VS Code Insiders. Is it installed?" } else { "VS Code. Is it installed?" })
}

/// Browse… beside a folder box (#971): the Windows folder dialog, owned by the window that asked.
/// Returns the chosen folder, or None when the person cancels. The dialog gets a thread of its
/// own, so it never shares a COM apartment with anything else.
#[tauri::command]
async fn pick_folder(window: tauri::Window, start: Option<String>) -> Result<Option<String>, String> {
    #[cfg(windows)]
    let owner = window.hwnd().map_err(|e| e.to_string())?.0 as isize;
    #[cfg(not(windows))]
    let owner = { let _ = &window; 0 };
    tauri::async_runtime::spawn_blocking(move || std::thread::spawn(move || folder_pick::pick(owner, start)).join())
        .await.map_err(|e| e.to_string())?
        .map_err(|_| "The folder dialog stopped unexpectedly".to_string())?
}

/// Open .sql... and Save as .sql... on the SQL page (editor parity S38): the Windows file dialog, owned by
/// the window that asked. `save_name` asks where to save (that name suggested); without it, which file to
/// open. Returns the path, or None when the person cancels. The engine reads and writes the file.
#[tauri::command]
async fn pick_sql_file(window: tauri::Window, start: Option<String>, save_name: Option<String>) -> Result<Option<String>, String> {
    #[cfg(windows)]
    let owner = window.hwnd().map_err(|e| e.to_string())?.0 as isize;
    #[cfg(not(windows))]
    let owner = { let _ = &window; 0 };
    tauri::async_runtime::spawn_blocking(move || std::thread::spawn(move || folder_pick::pick_sql(owner, start, save_name)).join())
        .await.map_err(|e| e.to_string())?
        .map_err(|_| "The file dialog stopped unexpectedly".to_string())?
}

/// Volumes on this PC (Preview): the Windows file dialog for any file, to upload into a volume or, with
/// `save_name`, where to save a volume's file. Returns the path, or None when the person cancels. The
/// engine checks the path and copies the file.
#[tauri::command]
async fn pick_file(window: tauri::Window, start: Option<String>, save_name: Option<String>) -> Result<Option<String>, String> {
    #[cfg(windows)]
    let owner = window.hwnd().map_err(|e| e.to_string())?.0 as isize;
    #[cfg(not(windows))]
    let owner = { let _ = &window; 0 };
    tauri::async_runtime::spawn_blocking(move || std::thread::spawn(move || folder_pick::pick_any(owner, start, save_name)).join())
        .await.map_err(|e| e.to_string())?
        .map_err(|_| "The file dialog stopped unexpectedly".to_string())?
}

/// Opens one of this repository's docs pages in the default browser, such as
/// "xray-fixes.md#small-files". Only pages under docs/ on GitHub.
#[tauri::command]
fn open_doc(page: String) -> Result<(), String> {
    let ok = !page.is_empty()
        && !page.contains("..")
        && page.bytes().all(|b| b.is_ascii_alphanumeric() || b"-_.#/".contains(&b));
    if !ok {
        return Err(format!("Not a docs page: {page}"));
    }
    let url = Url::parse(&format!("https://github.com/KratosDataGod/KratosForge/blob/main/docs/{page}")).map_err(|e| e.to_string())?;
    open_in_browser(&url)
}

/// Notebook HTML output (pandas, Plotly, a %%html cell) is untrusted: anyone can write a notebook.
/// The UI shows it in a sandboxed frame loaded from this scheme (notebook.js, htmlFrame), an origin
/// that isn't the app's, so the app's policy and the Tauri API don't apply to it. The frame gets the
/// HTML from the page by postMessage and writes it into itself, keeping this page's policy: inline
/// scripts and styles (some charting libraries need eval), images and fonts only as data: or blob:, no network.
const OUTPUT_SCHEME: &str = "nbout";
const OUTPUT_CSP: &str = "default-src 'none'; script-src 'unsafe-inline' 'unsafe-eval'; style-src 'unsafe-inline'; \
    img-src data: blob:; font-src data:; media-src data: blob:; base-uri 'none'; form-action 'none'; \
    frame-ancestors http://tauri.localhost https://tauri.localhost tauri://localhost";
const OUTPUT_FRAME: &str = r#"<!doctype html><meta charset="utf-8"><script>
addEventListener("message", function take(e) {
  if (e.source !== parent || !e.data || typeof e.data.fdHtml !== "string") return;
  removeEventListener("message", take);
  document.open();
  document.write(e.data.fdHtml + "<script>(function(){function s(){parent.postMessage({fdFrameHeight:document.documentElement.scrollHeight},'*')}" +
    "addEventListener('load',s);new ResizeObserver(s).observe(document.documentElement);})();<\/script>");
  document.close();
});
</script>"#;

/// The frame page, for the app's own window only: the Fabric view can't load it.
fn output_frame(webview: &str) -> tauri::http::Response<Vec<u8>> {
    let builder = tauri::http::Response::builder();
    if webview != "main" {
        return builder.status(403).body(Vec::new()).unwrap();
    }
    builder
        .header("Content-Type", "text/html; charset=utf-8")
        .header("Content-Security-Policy", OUTPUT_CSP)
        .header("X-Content-Type-Options", "nosniff")
        .body(OUTPUT_FRAME.as_bytes().to_vec())
        .unwrap()
}


/// The Power BI embed host (Embed Studio, PBE-03; docs/architecture/power-bi-embedding.md). Microsoft's
/// powerbi-client SDK needs a page that frames app.powerbi.com, and the main window's policy frames no
/// remote site. So the shell serves the host page from this scheme (`http://pbiembed.localhost` on
/// Windows), to the main window only, with a policy of its own: its own scripts and styles, frames only
/// from app.powerbi.com, no fetches. The main window's `frame-src` adds only this scheme. The page takes
/// a fixed list of commands from the main window by postMessage (embed-host/host.js). Its origin isn't the
/// app's, so the Tauri API refuses it like any remote page.
const EMBED_SCHEME: &str = "pbiembed";
const EMBED_CSP: &str = "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; \
    frame-src https://app.powerbi.com; connect-src 'none'; base-uri 'none'; form-action 'none'; object-src 'none'; \
    frame-ancestors http://tauri.localhost https://tauri.localhost tauri://localhost";

/// The host's files, built into the exe: the page, its script and style, and the vendored SDK.
fn embed_host_file(path: &str) -> Option<(&'static str, &'static [u8])> {
    match path {
        "/host.html" => Some(("text/html; charset=utf-8", include_bytes!("../embed-host/host.html"))),
        "/host.js" => Some(("text/javascript; charset=utf-8", include_bytes!("../embed-host/host.js"))),
        "/host.css" => Some(("text/css; charset=utf-8", include_bytes!("../embed-host/host.css"))),
        "/vendor/powerbi.min.js" => Some(("text/javascript; charset=utf-8", include_bytes!("../embed-host/vendor/powerbi.min.js"))),
        _ => None,
    }
}

/// A host file, for the app's own window only: the Fabric view and the pop-out windows get nothing.
fn embed_host(webview: &str, path: &str) -> tauri::http::Response<Vec<u8>> {
    let builder = tauri::http::Response::builder();
    match (webview, embed_host_file(path)) {
        ("main", Some((kind, body))) => builder
            .header("Content-Type", kind)
            .header("Content-Security-Policy", EMBED_CSP)
            .header("X-Content-Type-Options", "nosniff")
            .header("Referrer-Policy", "no-referrer")
            .header("Cache-Control", "no-store")
            .body(body.to_vec())
            .unwrap(),
        ("main", None) => builder.status(404).body(Vec::new()).unwrap(),
        _ => builder.status(403).body(Vec::new()).unwrap(),
    }
}

/// A kratosforge:// link the app was started with, waiting for the page to ask for it (the page
/// isn't listening yet when the app starts).
struct PendingLink(Mutex<Option<String>>);

#[tauri::command]
fn take_pending_link(webview: tauri::Webview, state: tauri::State<'_, PendingLink>) -> Option<String> {
    if !from_main_window(&webview) {
        return None;
    }
    state.0.lock().ok().and_then(|mut l| l.take())
}

/// Shows a link from another copy of the app (deep_link.rs): brings the window forward and tells
/// the page what to show. Nothing the link says is run.
fn show_link(app: &tauri::AppHandle, link: deep_link::Link) {
    if let Some(w) = app.get_webview_window("main") {
        let _ = w.unminimize();
        let _ = w.set_focus();
    }
    let _ = app.emit_to("main", "deep-link", link.to_json());
}

/// Makes Windows open kratosforge:// links with this exe, for this Windows user. Release builds
/// only, so a developer build never takes the links over. An organization that doesn't want the
/// links sets `"register_link_scheme": false` in its policy file; the app then removes its own
/// registration instead.
fn register_link_scheme() {
    if !cfg!(windows) || cfg!(debug_assertions) {
        return;
    }
    let Ok(exe) = std::env::current_exe() else { return };
    let allowed = policy_allows_link_scheme(&policy_text());
    std::thread::spawn(move || {
        let steps = if allowed { deep_link::register_args(&exe.to_string_lossy()) } else { vec![deep_link::unregister_args()] };
        for args in steps {
            let mut cmd = Command::new(system_tool("reg.exe"));
            cmd.args(&args);
            hide_window(&mut cmd);
            if let Err(e) = cmd.status() {
                eprintln!("kratosforge:// links not registered: {e}");
                return;
            }
        }
    });
}

/// Why a link isn't opened when the policy file turns links off.
const LINKS_OFF: &str = "Your organization turned off kratosforge:// links.";

/// This copy's instance lock, kept for the life of the process except while an update hands over.
static INSTANCE: deep_link::InstanceLock = deep_link::InstanceLock::new();

/// Makes this the one running copy of the app (deep_link::claim_instance), so two never share the
/// sign-in cache and data. When another copy runs, hands it `url` (or just brings it to the front)
/// and returns None: this copy stops. A copy started by an update waits for the old one to let go;
/// any other copy leaves the lock alone while an update hands it over (deep_link::handing_over).
fn claim_single_instance(url: Option<&str>, updating: bool) -> Option<Option<std::fs::File>> {
    // 60 s for a copy an update started (the old copy lets go as it starts this one), or 5 s while
    // another copy starts listening or an update hands over.
    let tries = if updating { 240 } else { 20 };
    match deep_link::claim_or_forward(&data_dir(), url.unwrap_or("kratosforge://"), updating, tries, std::time::Duration::from_millis(250)) {
        deep_link::Claim::Run(lock) => Some(lock),
        deep_link::Claim::Stop => None,
    }
}

fn main() {
    crash::log_panics(data_dir().join("app-crash.log"), BUILD_COMMIT);
    if let Some(id) = run_schedule_arg(&std::env::args().collect::<Vec<_>>()) {
        std::process::exit(run_schedule(id));
    }
    win_proxy::warm_up(); // WPAD can take seconds: worked out while the window opens
    // A link is read before anything else. One that doesn't read as a link is never handed on:
    // the app only says it wasn't opened (and why, when this copy is the one that runs).
    // An organization that turned links off (register_link_scheme: false) gets none: no listener on
    // 127.0.0.1, and a link given on the command line is only refused.
    let links_on = policy_allows_link_scheme(&policy_text());
    let link = deep_link::link_arg(&std::env::args().collect::<Vec<_>>()).map(|url| match deep_link::parse(&url) {
        Ok(_) if !links_on => (deep_link::REFUSED.to_string(), deep_link::Link::Refused(LINKS_OFF.into())),
        Ok(parsed) => (url, parsed),
        Err(e) => (deep_link::REFUSED.to_string(), deep_link::Link::Refused(e)),
    });
    let Some(instance) = claim_single_instance(link.as_ref().map(|(url, _)| url.as_str()), updated_to_arg().is_some()) else {
        return;
    };
    INSTANCE.hold(instance);
    let pending = link.map(|(_, parsed)| parsed.to_json());
    if let Ok(exe) = std::env::current_exe() {
        // Left behind by an update. exe.old is not removed here: it is kept until this exe has
        // shown its window (check_components), so a build that can't start can be put back.
        let _ = std::fs::remove_file(exe.with_extension("exe.new"));
        let _ = std::fs::remove_file(exe.with_extension("exe.failed"));
    }
    // And by an engine install cut off part way (closed, asleep, power cut): the installed engine
    // is whole, since an engine goes in place by one rename once complete; this gives the space back.
    engine_patch::discard_unfinished(&engine_root());
    tauri::Builder::default()
        .manage(PendingLink(Mutex::new(pending)))
        .setup(move |app| {
            FABRIC_HELD_BACK.store(view_guard::take_at_start(&fabric_view_marker()), Ordering::SeqCst);
            build_main_window(app)?;
            let handle = app.handle().clone();
            if !links_on {
                deep_link::forget_port(&data_dir());
            } else if let Err(e) = deep_link::listen(&data_dir(), move |link| show_link(&handle, link)) {
                deep_link::forget_port(&data_dir()); // an earlier run's port: nothing of this copy's listens there
                eprintln!("kratosforge:// links from other copies won't arrive: {e}");
            }
            register_link_scheme();
            Ok(())
        })
        .manage(SidecarState {
            sidecar: Mutex::new(None),
            child: Mutex::new(None),
            updating: Default::default(),
            installing: Default::default(),
            crash_loop: Default::default(),
        })
        .register_uri_scheme_protocol(OUTPUT_SCHEME, |ctx, _| output_frame(ctx.webview_label()))
        .register_uri_scheme_protocol(EMBED_SCHEME, |ctx, request| embed_host(ctx.webview_label(), request.uri().path()))
        .on_window_event(on_window_event)
        .invoke_handler(guarded(tauri::generate_handler![
            rpc, stop_kernel, check_components, confirm_started, check_for_update, update_sidecar, update_app,
            fabric_view_show, fabric_view_hide, fabric_view_action, fabric_view_url, open_doc, fabric_view_sign_out, open_link, add_to_vscode, open_in_vscode, ssms_find, open_in_ssms, open_in_mssql, take_pending_link, pick_folder, pick_sql_file, pick_file,
            close_ready, pop_out_open, pop_out_close, pop_out_on_top, pop_out_list, pop_out_open_in_fabric, ai_sign_in_open, ai_sign_in_close
        ]))
        .run(tauri::generate_context!())
        .expect("error while running KratosForge");
}

#[cfg(test)]
mod python_choice_tests {
    use super::*;

    fn engine() -> Option<PathBuf> {
        Some(PathBuf::from(r"C:\Users\a\AppData\Local\FabricDesktop\engine\abc\python.exe"))
    }

    fn absolute() -> &'static str {
        if cfg!(windows) { r"C:\Python312\python.exe" } else { "/usr/bin/python3" }
    }

    #[test]
    fn run_schedule_takes_only_a_schedule_id() {
        let args = |v: &[&str]| v.iter().map(|s| s.to_string()).collect::<Vec<_>>();
        assert_eq!(run_schedule_arg(&args(&["kf.exe", "--run-schedule", "0a1b2c3d4e5f"])), Some("0a1b2c3d4e5f"));
        for bad in [&["kf.exe", "--run-schedule"][..], &["kf.exe", "--run-schedule", ""], &["kf.exe", "--run-schedule", "../x"],
                    &["kf.exe", "--run-schedule", "ABC"], &["kf.exe", "--run-schedule", "a b"], &["kf.exe", "--run-schedule", "ab", "more"],
                    &["kf.exe", "kratosforge://open"], &["kf.exe", "--run-schedule", &"a".repeat(33)]] {
            assert_eq!(run_schedule_arg(&args(bad)), None, "{bad:?}");
        }
    }

    #[test]
    fn release_never_picks_bare_python() {
        // Every kind of input a release build can see.
        let engine_path = engine().unwrap().to_string_lossy().into_owned();
        for env in [None, Some(""), Some("  "), Some("python"), Some("python.exe"), Some(r".\python.exe"), Some("py"), Some(absolute())] {
            for eng in [None, engine()] {
                if let Ok(chosen) = choose_python(env, eng.clone(), false) {
                    assert!(
                        std::path::Path::new(&chosen).is_absolute() || chosen == engine_path,
                        "release picked {chosen:?} for env={env:?} engine={eng:?}"
                    );
                    assert_ne!(chosen, "python");
                }
            }
        }
    }

    #[test]
    fn release_with_no_engine_and_no_override_is_a_clear_error() {
        assert_eq!(choose_python(None, None, false).unwrap_err(), NO_ENGINE);
        assert_eq!(choose_python(Some(""), None, false).unwrap_err(), NO_ENGINE);
        assert!(NO_ENGINE.contains("engine isn't installed"));
    }

    #[test]
    fn release_uses_the_engine() {
        assert_eq!(choose_python(None, engine(), false).unwrap(), engine().unwrap().to_string_lossy());
    }

    #[test]
    fn release_honours_an_absolute_override_only() {
        assert_eq!(choose_python(Some(absolute()), None, false).unwrap(), absolute());
        assert_eq!(choose_python(Some(absolute()), engine(), false).unwrap(), absolute());
        for bare in ["python", "python3", r".\python.exe"] {
            let err = choose_python(Some(bare), engine(), false).unwrap_err();
            assert!(err.contains("isn't a full path"), "{err}");
        }
    }

    #[test]
    fn debug_keeps_the_developer_fallbacks() {
        assert_eq!(choose_python(None, None, true).unwrap(), "python");
        assert_eq!(choose_python(Some("python3"), None, true).unwrap(), "python3");
        assert_eq!(choose_python(None, engine(), true).unwrap(), engine().unwrap().to_string_lossy());
    }
}

#[cfg(test)]
mod updated_to_tests {
    use super::updated_to;

    fn args(a: &[&str]) -> Vec<String> {
        a.iter().map(|s| s.to_string()).collect()
    }

    #[test]
    fn the_build_after_updated_to_is_read() {
        assert_eq!(updated_to(&args(&["kf.exe", "--updated-to", "abc123"])).as_deref(), Some("abc123"));
        assert_eq!(updated_to(&args(&["kf.exe", "--other", "--updated-to", "abc123", "more"])).as_deref(), Some("abc123"));
    }

    #[test]
    fn the_first_updated_to_counts() {
        assert_eq!(updated_to(&args(&["kf.exe", "--updated-to", "first", "--updated-to", "second"])).as_deref(), Some("first"));
    }

    #[test]
    fn without_a_value_or_the_flag_there_is_none() {
        assert_eq!(updated_to(&args(&["kf.exe"])), None);
        assert_eq!(updated_to(&args(&["kf.exe", "--updated-to"])), None);
        assert_eq!(updated_to(&args(&["kf.exe", "--updated-to=abc123"])), None);
        assert_eq!(updated_to(&args(&["kf.exe", "--UPDATED-TO", "abc123"])), None);
        assert_eq!(updated_to(&[]), None);
    }
}

#[cfg(test)]
mod integrity_tests {
    use super::*;

    const BUILD: &str = "13cd5dfa54ee4be7c066919bd3828eda3e5c1326";

    #[test]
    fn hashes_a_file_as_lowercase_hex() {
        let path = std::env::temp_dir().join(format!("fd-sha-{}", std::process::id()));
        std::fs::write(&path, b"abc").unwrap();
        let sha = sha256_file(&path).unwrap();
        let _ = std::fs::remove_file(&path);
        assert_eq!(sha, "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad");
    }

    #[test]
    fn an_engine_matching_its_release_checksum_is_accepted() {
        let release = json!({ "commit": BUILD, "engine_sha256": "AB".repeat(32) });
        assert_eq!(check_engine_zip(&"ab".repeat(32), &release), Ok(Some(BUILD.to_string())));
    }

    #[test]
    fn an_engine_not_matching_its_release_checksum_is_refused() {
        let release = json!({ "commit": BUILD, "engine_sha256": "ab".repeat(32) });
        let err = check_engine_zip(&"cd".repeat(32), &release).unwrap_err();
        assert!(err.contains("doesn't match the checksum"), "{err}");
    }

    #[test]
    fn this_builds_engine_must_match_the_checksum_baked_into_the_exe() {
        let (pin, other) = ("ab".repeat(32), "cd".repeat(32));
        assert_eq!(check_pinned_engine(&pin.to_uppercase(), &pin, Some(BUILD), BUILD, false), Ok(()));
        assert_eq!(check_pinned_engine(&pin, &pin, None, BUILD, false), Ok(()));
        let err = check_pinned_engine(&other, &pin, Some(&BUILD.to_uppercase()), BUILD, false).unwrap_err();
        assert!(err.contains("isn't the engine this app was built with"), "{err}");
        assert!(check_pinned_engine(&other, &pin, None, BUILD, false).is_err());  // no build named: treated as this one
        // Another build's engine (self-updating to a newer one) and local builds with no pin.
        assert_eq!(check_pinned_engine(&other, &pin, Some(&"1".repeat(40)), BUILD, false), Ok(()));
        assert_eq!(check_pinned_engine(&other, "", Some(BUILD), BUILD, false), Ok(()));
    }

    #[test]
    fn a_signed_build_takes_only_its_own_pinned_engine() {
        let (pin, other) = ("ab".repeat(32), "cd".repeat(32));
        assert_eq!(check_pinned_engine(&pin, &pin, Some(BUILD), BUILD, true), Ok(()));
        assert!(check_pinned_engine(&other, &pin, Some(BUILD), BUILD, true).is_err());
        // Another build's engine, even one matching its own release, and an exe with no pin.
        let err = check_pinned_engine(&other, &pin, Some(&"1".repeat(40)), BUILD, true).unwrap_err();
        assert!(err.contains("runs only the engine it was built with"), "{err}");
        assert!(check_pinned_engine(&pin, "", Some(BUILD), BUILD, true).is_err());
    }

    #[test]
    fn a_release_without_an_engine_checksum_is_refused() {
        let release = json!({ "commit": BUILD, "notes": "first stable" });
        let err = check_engine_zip(&"cd".repeat(32), &release).unwrap_err();
        assert!(err.contains("gives no checksum"), "{err}");
        assert!(check_engine_zip(&"cd".repeat(32), &json!({ "commit": "not-a-commit" })).is_err());
    }

    #[test]
    fn only_a_missing_release_file_falls_back_to_another_channel() {
        assert!(missing_release_file("Could not download the engine: curl: (22) The requested URL returned error: 404"));
        for err in [
            "Could not download the engine: curl: (22) The requested URL returned error: 503",
            "Could not download the engine: curl: (28) Operation too slow. Less than 1024 bytes/sec transferred the last 60 seconds",
            "Could not download the engine: curl: (6) Could not resolve host: github.com",
            "Could not download the engine: curl: (7) Failed to connect to github.com port 443",
        ] {
            assert!(!missing_release_file(err), "{err}");
        }
    }

    #[test]
    fn a_python_that_application_control_blocks_says_so_and_names_the_folder() {
        let folder = r"C:\Users\a\AppData\Local\FabricDesktop\engine\abc";
        for code in [1260, 4551, 577] {
            let text = python_failed_text(Some(code), "This program is blocked by group policy. (os error 1260)", folder);
            assert!(text.contains("application control (") && text.contains("WDAC") && text.contains(folder), "{text}");
            assert!(text.ends_with("(This program is blocked by group policy. (os error 1260))"));
            // The engine's start says only that, not "Could not start the Python sidecar" before it.
            assert_eq!(engine_start_text(Some(code), text.clone()), text);
            assert_eq!(schedule_start_failed(Some(code)), code); // Task Scheduler shows the policy's code
        }
        assert!(engine_start_text(Some(2), "Python was not found (x).".into()).starts_with("Could not start the Python sidecar: "));
        assert_eq!(schedule_start_failed(Some(2)), 1);
        assert_eq!(schedule_start_failed(None), 1);
        let changed = python_failed_text(Some(577), "Windows cannot verify the digital signature for this file. (os error 577)", folder);
        assert!(changed.starts_with("Windows couldn't verify the signature on the engine's Python"), "{changed}");
        assert!(changed.contains(&format!("close KratosForge, delete the folder {folder}, and start KratosForge again")), "{changed}");
        assert!(changed.contains("If it's still blocked, your organization's application control (App Control"), "{changed}");
        assert!(!python_failed_text(Some(1260), "x", folder).contains("may have been changed"));
        // IT's engine folder: the person can't delete it, so IT copies the engine there again.
        let managed = managed_engine_text(Some(577), changed.clone());
        assert!(managed.contains(&format!("A file may have been changed: ask IT to copy this build's engine into {folder} again.")), "{managed}");
        assert!(!managed.contains("delete the folder") && managed.contains("If it's still blocked"));
        assert_eq!(managed_engine_text(Some(1260), "x".into()), "x");
        assert_eq!(python_failed_text(Some(2), "not found", folder), "Python was not found (not found).");
        assert_eq!(python_failed_text(Some(5), "Access is denied", folder), "Python could not be started (Access is denied).");
    }

    #[test]
    fn a_certificate_refused_for_its_dates_asks_to_check_the_clock() {
        for err in ["curl: (60) SSL certificate problem: certificate has expired",
                    "curl: (60) SSL certificate problem: certificate is not yet valid",
                    "curl: (60) schannel: SEC_E_CERT_EXPIRED (0x80090328) - The received certificate has expired."] {
            let text = explain_download(err, "github.com");
            assert!(text.contains("this PC's date and time"), "{text}");
            assert!(!text.contains("root certificate"), "{text}");
        }
        assert!(explain_download("curl: (60) SSL certificate problem: unable to get local issuer certificate", "github.com")
            .contains("root certificate"));
    }

    #[test]
    fn a_download_the_network_stopped_says_what_to_do() {
        let offline = explain_download("Could not download the engine: curl: (6) Could not resolve host: github.com", "github.com");
        assert!(offline.starts_with("This PC couldn't reach github.com. If it's offline"), "{offline}");
        assert!(offline.contains("engine_download_url") && offline.ends_with("(Could not download the engine: curl: (6) Could not resolve host: github.com)"));
        let refused = explain_download("Could not download the engine: curl: (7) Failed to connect to files.contoso.com port 443", "files.contoso.com");
        assert!(refused.starts_with("This PC couldn't reach files.contoso.com."), "{refused}");
        assert!(explain_download("curl: (28) Operation too slow", "github.com").starts_with("github.com didn't answer in time"));
        assert!(explain_download("curl: (60) SSL certificate problem: unable to get local issuer certificate", "github.com")
            .starts_with("HTTPS to github.com was refused because its certificate"));
        assert!(explain_download("curl: (35) schannel: next InitializeSecurityContext failed: CRYPT_E_NO_REVOCATION_CHECK", "github.com")
            .starts_with("HTTPS to github.com couldn't be set up: the certificate or its revocation check failed."));
        assert!(explain_download("curl: (56) CONNECT tunnel failed, response 407", "github.com").starts_with("The proxy server refused"));
        for other in ["curl: (22) The requested URL returned error: 503", "The engine's checksum doesn't match."] {
            assert_eq!(explain_download(other, "github.com"), other);
            assert!(!network_failure(other));
        }
    }

    #[test]
    fn notebook_output_frame_has_no_network_and_only_opens_in_the_app() {
        let page = output_frame("main");
        assert_eq!(page.status(), 200);
        let csp = page.headers()["Content-Security-Policy"].to_str().unwrap();
        assert!(csp.starts_with("default-src 'none';"), "{csp}");
        let sources = csp.split("frame-ancestors").next().unwrap();
        assert!(!sources.contains("connect-src") && !sources.contains("http") && !sources.contains("*"), "{csp}");
        assert_eq!(output_frame(FABRIC_VIEW).status(), 403);
    }

    #[test]
    fn windows_tools_run_from_system32() {
        let tool = system_tool("curl.exe");
        assert!(tool.ends_with("System32/curl.exe") || tool.ends_with("System32\\curl.exe"), "{}", tool.display());
        assert!(tool.is_absolute() || std::env::var_os("SystemRoot").is_none());
    }
}

#[cfg(test)]
mod schedule_interpreter_tests {
    use super::schedule_interpreter;

    #[test]
    fn a_scheduled_run_prefers_pythonw_next_to_the_engines_python() {
        let dir = std::env::temp_dir().join(format!("kf-schedule-python-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).unwrap();
        let python = dir.join("python.exe").display().to_string();
        assert_eq!(schedule_interpreter(python.clone()), std::ffi::OsString::from(&python));
        std::fs::write(dir.join("pythonw.exe"), "stand-in").unwrap();
        assert_eq!(schedule_interpreter(python), dir.join("pythonw.exe").into_os_string());
        std::fs::remove_dir_all(&dir).unwrap();
    }
}

#[cfg(test)]
mod fabric_nav_tests {
    use super::*;

    #[test]
    fn the_page_address_is_fabric_only_and_drops_the_query() {
        let page = |u: &str| fabric_page_address(&Url::parse(u).unwrap());
        assert_eq!(page("https://app.fabric.microsoft.com/groups/ws/datawarehouses/wh?experience=fabric-developer&ctid=t#x"),
                   Some("https://app.fabric.microsoft.com/groups/ws/datawarehouses/wh".into()));
        assert_eq!(page("https://login.microsoftonline.com/common/oauth2"), None);
        assert_eq!(page("http://app.fabric.microsoft.com/groups/ws"), None);
        assert_eq!(page("https://u:p@app.fabric.microsoft.com:8443/groups/ws"),
                   Some("https://app.fabric.microsoft.com/groups/ws".into()));
    }

    fn nav(url: &str) -> FabricNav {
        fabric_nav(&Url::parse(url).unwrap(), false, &[])
    }

    #[test]
    fn fabric_pages_and_sign_in_stay_in_the_view() {
        for url in [
            FABRIC_MONITOR,
            FABRIC_CATALOG,
            "https://app.fabric.microsoft.com/groups/me/list?experience=fabric-developer",
            "https://APP.Fabric.Microsoft.com:443/home",
            "https://app.powerbi.com/groups/me/reports/1",
            "https://login.microsoftonline.com/common/oauth2/v2.0/authorize?client_id=x",
            "https://login.microsoft.com/common/oauth2/authorize",
            "https://login.windows.net/common/oauth2/authorize",
            "https://device.login.microsoftonline.com/?request=x",
            "https://autologon.microsoftazuread-sso.com/contoso.com/winauth/sso?client-request-id=x",
            "https://login.live.com/oauth20_authorize.srf?client_id=x",
            "about:blank",
        ] {
            assert_eq!(nav(url), FabricNav::Stay, "{url}");
        }
        let item = fabric_page("https://app.fabric.microsoft.com/groups/1/lakehouses/2", Some("72f988bf-86f1-41af-91ab-2d7cd011db47")).unwrap();
        assert_eq!(fabric_nav(&item, false, &[]), FabricNav::Stay);
    }

    #[test]
    fn look_alike_and_other_hosts_open_in_the_browser() {
        for url in [
            "https://app.fabric.microsoft.com.evil.com/",
            "https://evil.com/app.fabric.microsoft.com",
            "https://app-fabric.microsoft.com/",
            "https://appfabric.microsoft.com/",
            "https://evil.app.fabric.microsoft.com/",
            "https://fabric.microsoft.com/",
            "https://microsoft.com/",
            "https://learn.microsoft.com/fabric/",
            "https://login.microsoftonline.com.evil.com/",
            "https://login.windows.net.evil.com/",
            "https://login.live.com.evil.com/",
            "https://evil-microsoftazuread-sso.com/",
            "https://x.autologon.microsoftazuread-sso.com/",
            "https://windows.net/",
            "https://account.live.com/",  // managing a personal account isn't signing in
            "https://app.fabric.microsoft.com./",
            "https://app.fabric.microsoft.com:8443/",
            "https://\u{0430}pp.fabric.microsoft.com/", // Cyrillic a
            "http://example.com/",
        ] {
            assert_eq!(nav(url), FabricNav::Browser, "{url}");
        }
    }

    #[test]
    fn user_info_never_counts_as_the_host() {
        // The host is evil.com; the allowed name is only the user name.
        assert_eq!(nav("https://app.fabric.microsoft.com@evil.com/"), FabricNav::Browser);
        assert_eq!(nav("https://app.fabric.microsoft.com:pw@evil.com/"), FabricNav::Browser);
        assert_eq!(nav("https://login.microsoftonline.com%2F@evil.com/"), FabricNav::Browser);
        // Allowed host, but with credentials in the link: not kept in the view.
        assert_eq!(nav("https://user@app.fabric.microsoft.com/"), FabricNav::Browser);
        assert_eq!(nav("https://user:pw@login.microsoftonline.com/"), FabricNav::Browser);
    }

    #[test]
    fn plain_http_and_other_schemes_are_refused() {
        for url in [
            "http://app.fabric.microsoft.com/monitoringhub",
            "http://login.microsoftonline.com/common",
            "javascript:alert(1)",
            "file:///C:/Windows/System32/calc.exe",
            "data:text/html,<script>alert(1)</script>",
            "ms-settings:privacy",
            "about:srcdoc",
            "blob:https://evil.com/0b0b",
        ] {
            assert_eq!(nav(url), FabricNav::Refuse, "{url}");
        }
    }

    #[test]
    fn pop_ups_follow_the_same_rule_but_not_blank_ones() {
        let popup = |u: &str| fabric_nav(&Url::parse(u).unwrap(), true, &[]);
        assert_eq!(popup("https://login.microsoftonline.com/common/oauth2/authorize"), FabricNav::Stay);
        assert_eq!(popup("https://example.com/"), FabricNav::Browser);
        assert_eq!(popup("about:blank"), FabricNav::Refuse);
        assert_eq!(popup("javascript:alert(1)"), FabricNav::Refuse);
    }

    #[test]
    fn pop_ups_never_get_webview2s_own_unfiltered_window() {
        // Allow hands the pop-up to WebView2's own window, which has no navigation filter;
        // allowed pop-ups must be Create with fabric_pop_up's filtered window instead.
        let allow = ["NewWindowResponse", "::Allow"].concat();
        assert!(!include_str!("main.rs").contains(&allow));
    }

    #[test]
    fn a_fabric_view_starts_once_however_often_the_page_asks() {
        let first = Starting::begin(FABRIC_POP_OUT_VIEW).expect("nothing is starting");
        assert!(Starting::begin(FABRIC_POP_OUT_VIEW).is_none(), "a second ask while it starts does nothing");
        drop(first);
        assert!(Starting::begin(FABRIC_POP_OUT_VIEW).is_some(), "once it has started or failed, it may start again");
    }

    #[test]
    fn each_window_has_its_own_fabric_view() {
        assert_eq!(fabric_view_label("main"), Ok(FABRIC_VIEW));
        assert_eq!(fabric_view_label("pop-out-fabric"), Ok(FABRIC_POP_OUT_VIEW));
        assert!(fabric_view_label("pop-out-runs").is_err());
        assert!(fabric_view_label(FABRIC_VIEW).is_err());
        // The pop-out's view is not one of the Fabric view's pop-up windows, nor a pop-out window.
        assert!(!FABRIC_POP_OUT_VIEW.starts_with(&format!("{FABRIC_VIEW}-popup-")));
        assert!(!FABRIC_POP_OUT_VIEW.starts_with(POP_OUT_PREFIX));
    }

    #[test]
    fn only_listed_sections_pop_out() {
        assert_eq!(pop_out_title("runs"), Ok("From KratosForge"));
        assert_eq!(pop_out_title("fabric"), Ok("Fabric Monitoring hub"));
        assert_eq!(pop_out_title("report"), Ok("Notebook report"));
        for bad in ["", "main", "../runs", "runs?x=1", "Fabric"] {
            assert!(pop_out_title(bad).is_err(), "{bad}");
        }
    }

    #[test]
    fn pop_out_windows_stay_on_the_apps_own_pages() {
        let page = |u: &str| is_app_page(&Url::parse(u).unwrap());
        assert!(page("tauri://localhost/index.html?popout=runs"));
        assert!(page("http://tauri.localhost/index.html?popout=fabric"));
        assert!(page("https://tauri.localhost/index.html"));
        for other in ["https://app.fabric.microsoft.com/", "http://tauri.localhost.evil.com/", "https://x@tauri.localhost/",
                      "http://tauri.localhost:8080/", "file:///C:/index.html", "javascript:alert(1)", "about:blank"] {
            assert!(!page(other), "{other}");
        }
    }

    #[test]
    fn pop_out_windows_reopen_where_they_were_if_that_is_on_a_screen() {
        let places = json!({"runs": {"x": 100.0, "y": 50.0, "width": 700.0, "height": 600.0},
                            "fabric": {"x": 1.0, "y": 1.0, "width": 10.0, "height": 600.0},
                            "odd": {"x": "1", "y": 1, "width": 700, "height": 600}});
        assert_eq!(saved_place(&places, "runs"), Some([100.0, 50.0, 700.0, 600.0]));
        assert_eq!(saved_place(&places, "fabric"), None); // too small to use
        assert_eq!(saved_place(&places, "odd"), None);
        assert_eq!(saved_place(&json!([]), "runs"), None);
        let one_screen = [(0.0, 0.0, 1920.0, 1080.0, 1.0)];
        assert!(place_on_screen([100.0, 50.0, 700.0, 600.0], &one_screen));
        assert!(!place_on_screen([2500.0, 50.0, 700.0, 600.0], &one_screen)); // a screen since unplugged
        // A second screen to the right at 150%: logical 1400 is physical 2100.
        let two = [(0.0, 0.0, 1920.0, 1080.0, 1.0), (1920.0, 0.0, 2880.0, 1620.0, 1.5)];
        assert!(place_on_screen([1400.0, 100.0, 700.0, 600.0], &two));
    }

    #[test]
    fn the_organizations_sign_in_hosts_follow_the_same_rule() {
        let hosts = policy_sign_in_hosts(r#"{"fabric_view_sign_in_hosts": ["adfs.contoso.com", "Contoso.Okta.com", "*.ping.com"]}"#);
        let with = |u: &str| fabric_nav(&Url::parse(u).unwrap(), false, &hosts);
        assert_eq!(with("https://adfs.contoso.com/adfs/ls/?SAMLRequest=x"), FabricNav::Stay);
        assert_eq!(with("https://ADFS.contoso.com:443/adfs/ls/"), FabricNav::Stay);
        assert_eq!(with("https://contoso.okta.com/app/office365/sso/wsfed/passive"), FabricNav::Stay);
        assert_eq!(fabric_nav(&Url::parse("https://contoso.okta.com/").unwrap(), true, &hosts), FabricNav::Stay);
        assert_eq!(with(FABRIC_MONITOR), FabricNav::Stay); // the built-in hosts still apply
        for url in [
            "https://adfs.contoso.com.evil.com/",
            "https://evil.adfs.contoso.com/",
            "https://contoso.com/",
            "https://adfs-contoso.com/",
            "https://adfs.contoso.com@evil.com/",
            "https://user@adfs.contoso.com/",
            "https://adfs.contoso.com:8443/",
            "https://adfs.contoso.com./",
            "https://x.ping.com/",
            "https://evil-okta.com/",
        ] {
            assert_eq!(with(url), FabricNav::Browser, "{url}");
        }
        assert_eq!(with("http://adfs.contoso.com/adfs/ls/"), FabricNav::Refuse);
        // Without the policy, the same host leaves the view.
        assert_eq!(nav("https://adfs.contoso.com/adfs/ls/"), FabricNav::Browser);
    }
}

#[cfg(test)]
mod embed_host_tests {
    use super::*;

    fn header(r: &tauri::http::Response<Vec<u8>>, name: &str) -> String {
        r.headers().get(name).map(|v| v.to_str().unwrap().to_string()).unwrap_or_default()
    }

    #[test]
    fn the_main_window_gets_each_host_file_with_the_host_policy() {
        for path in ["/host.html", "/host.js", "/host.css", "/vendor/powerbi.min.js"] {
            let r = embed_host("main", path);
            assert_eq!(r.status(), 200, "{path}");
            assert!(!r.body().is_empty(), "{path}");
            assert_eq!(header(&r, "Content-Security-Policy"), EMBED_CSP);
            assert_eq!(header(&r, "X-Content-Type-Options"), "nosniff");
        }
        assert!(header(&embed_host("main", "/host.html"), "Content-Type").starts_with("text/html"));
    }

    #[test]
    fn the_embed_host_page_allows_no_connections() {
        assert!(EMBED_CSP.contains("connect-src 'none'"), "{EMBED_CSP}");
        assert!(!EMBED_CSP.contains('*'), "{EMBED_CSP}");
    }

    #[test]
    fn only_the_apps_own_page_can_use_the_apps_commands() {
        let main_rs = include_str!("main.rs");
        let list = main_rs.split("invoke_handler(guarded(tauri::generate_handler![").nth(1).expect("the handler is guarded")
            .split("]").next().unwrap();
        let commands: Vec<&str> = list.split(',').map(str::trim).filter(|c| !c.is_empty()).collect();
        assert!(commands.len() >= 22 && commands.contains(&"rpc") && commands.contains(&"update_app") && commands.contains(&"open_link"), "{commands:?}");
        for command in &commands {
            for ok in [None, Some("http://tauri.localhost"), Some("https://tauri.localhost"), Some("tauri://localhost")] {
                assert!(invoke_allowed(command, ok, "main"), "{command} {ok:?}");
            }
            for bad in ["null", "http://nbout.localhost", "http://pbiembed.localhost", "http://tauri.localhost.evil",
                    "http://tauri.localhost.evil.com", "http://tauri.localhost:8080", "http://evil.tauri.localhost",
                    "https://app.fabric.microsoft.com", "http://localhost", "HTTP://TAURI.LOCALHOST", "",
                    "http://tauri.localhost/", "not text"] {
                assert!(!invoke_allowed(command, Some(bad), "main"), "{command} {bad}");
            }
        }
        // A pop-out window has the same page, less what checks, updates or starts the app.
        for command in MAIN_WINDOW_ONLY {
            assert!(commands.contains(&command), "{command} is a command");
            for view in ["pop-out-runs", "pop-out-fabric", "fabric", ""] {
                assert!(!invoke_allowed(command, Some("http://tauri.localhost"), view), "{command} from {view}");
            }
        }
        // And inside each of them, by the calling webview's label.
        for command in MAIN_WINDOW_ONLY {
            let body = main_rs.split(&format!("fn {command}(")).nth(1).expect("the command").split("\n\u{7d}").next().unwrap();
            let check = body.find("main_window_only(&webview)?").or_else(|| body.find("if !from_main_window(&webview)"));
            assert!(check.is_some_and(|at| at < 400), "{command} checks its window first");
        }
        for command in ["rpc", "open_link", "open_doc", "pop_out_close", "pop_out_on_top", "pop_out_open_in_fabric", "fabric_view_show"] {
            assert!(invoke_allowed(command, Some("http://tauri.localhost"), "pop-out-runs"), "{command}");
        }
    }

    #[test]
    fn every_window_of_the_apps_own_page_keeps_to_it_and_sends_web_links_to_the_browser() {
        // The main window is built in code so it can have the filters (build_main_window).
        let conf: Value = serde_json::from_str(include_str!("../tauri.conf.json")).unwrap();
        let windows = conf["app"]["windows"].as_array().unwrap();
        assert_eq!(windows.len(), 1);
        assert_eq!((windows[0]["label"].as_str(), windows[0]["create"].as_bool()), (Some("main"), Some(false)));
        // Every window the shell builds sets both filters.
        let main_rs = include_str!("main.rs");
        let (new, from_config) = (["WebviewWindowBuilder::", "new("].concat(), ["WebviewWindowBuilder::", "from_config("].concat());
        let builders = main_rs.split(new.as_str()).skip(1).chain(main_rs.split(from_config.as_str()).skip(1));
        let mut n = 0;
        for rest in builders {
            let chain = rest.split(".build()").next().unwrap();
            assert!(chain.contains(".on_navigation(") && chain.contains(".on_new_window("), "{chain}");
            n += 1;
        }
        assert_eq!(n, 4, "the main window, the pop-out windows, the Fabric view's pop-ups and the AI tiles' sign-in window");
        // A new-window request always gets Deny; only a web link that isn't the app's own page goes to the browser.
        assert!(main_rs.split("fn app_new_window(").nth(1).unwrap().split("\n\u{7d}").next().unwrap().ends_with("NewWindowResponse::Deny"));
        let browser = |u: &str| new_window_opens_in_browser(&Url::parse(u).unwrap());
        assert!(browser("https://learn.microsoft.com/fabric/"));
        for page in ["http://example.com/", "tauri://localhost/index.html", "http://tauri.localhost/#", "https://tauri.localhost/index.html?popout=runs",
                     "javascript:alert(1)", "file:///C:/x.ipynb", "about:blank", "nbout://frame", "ms-settings:privacy"] {
            assert!(!browser(page), "{page}");
        }
    }

    #[test]
    fn the_main_windows_policy_allows_no_eval_wildcard_or_remote_connection() {
        let conf: Value = serde_json::from_str(include_str!("../tauri.conf.json")).unwrap();
        let csp = conf["app"]["security"]["csp"].as_object().unwrap();
        assert_eq!(csp["default-src"], "'none'");
        assert_eq!(csp["connect-src"], "ipc: http://ipc.localhost");
        for (name, value) in csp {
            let value = value.as_str().unwrap();
            assert!(!value.contains("unsafe-") && !value.contains('*'), "{name}: {value}");
            assert!(!value.split_whitespace().any(|s| matches!(s, "https:" | "http:" | "data:" | "blob:") && name != "img-src"), "{name}: {value}");
        }
        assert!(conf["app"]["security"].get("dangerousDisableAssetCspModification").is_none());
    }

    #[test]
    fn other_webviews_and_other_paths_get_nothing() {
        for view in ["fabric", "fabric-pop-out", "pop-out-runs", "pop-out-fabric", ""] {
            let r = embed_host(view, "/host.html");
            assert_eq!(r.status(), 403, "{view}");
            assert!(r.body().is_empty());
        }
        for path in ["/", "/index.html", "/host.html/", "/../host.html", "/vendor/", "/HOST.HTML", "/vendor/powerbi.js"] {
            assert_eq!(embed_host("main", path).status(), 404, "{path}");
        }
    }

    #[test]
    fn the_host_policy_frames_only_power_bi_and_fetches_nothing() {
        let parts: Vec<&str> = EMBED_CSP.split(';').map(str::trim).collect();
        assert!(parts.contains(&"default-src 'none'"));
        assert!(parts.contains(&"frame-src https://app.powerbi.com"));
        assert!(parts.contains(&"connect-src 'none'"));
        assert!(parts.contains(&"script-src 'self'"));
        assert!(!EMBED_CSP.contains("unsafe"), "no inline or eval in the host");
    }

    #[test]
    fn the_main_window_frames_the_host_scheme_but_never_power_bi_itself() {
        let conf: Value = serde_json::from_str(include_str!("../tauri.conf.json")).unwrap();
        let frames = conf["app"]["security"]["csp"]["frame-src"].as_str().unwrap();
        assert!(frames.split_whitespace().any(|s| s == "http://pbiembed.localhost"));
        assert!(!frames.contains("powerbi.com"), "{frames}");
        assert!(!frames.contains("https://*") && !frames.split_whitespace().any(|s| s == "https:" || s == "*"));
    }

    #[test]
    fn the_apps_pages_get_only_the_tauri_permissions_they_use() {
        // The pages use the Tauri bridge for exactly this; everything else is one of the app's own commands.
        let cap: Value = serde_json::from_str(include_str!("../capabilities/default.json")).unwrap();
        let perms: Vec<&str> = cap["permissions"].as_array().unwrap().iter().map(|p| p.as_str().expect("a plain permission name")).collect();
        assert_eq!(perms, ["core:event:allow-listen", "core:event:allow-unlisten"]);
        assert!(cap.get("remote").is_none(), "no remote pages");
        let ui = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("../ui");
        let mut used = std::collections::BTreeSet::new();
        let (mut folders, mut scripts) = (vec![ui], Vec::new());
        while let Some(folder) = folders.pop() {
            for entry in std::fs::read_dir(&folder).unwrap() {
                let path = entry.unwrap().path();
                if path.is_dir() {
                    folders.push(path);
                } else if path.extension().is_some_and(|e| e == "js") {
                    scripts.push(path);
                }
            }
        }
        assert!(scripts.len() > 10, "the pages' scripts were found");
        for path in scripts {
            {
                let src = std::fs::read_to_string(&path).unwrap();
                for (i, _) in src.match_indices("__TAURI__") {
                    let rest: String = src[i + "__TAURI__".len()..].chars().take_while(|c| c.is_alphanumeric() || *c == '.' || *c == '?').collect();
                    used.insert(rest.replace('?', ""));
                }
            }
        }
        // core.invoke reaches only the app's commands; convertFileSrc builds a URL in the page; event.listen is the one permission.
        let known: std::collections::BTreeSet<String> = ["", ".core", ".core.invoke", ".core.convertFileSrc", ".event", ".event.listen"].iter().map(|s| s.to_string()).collect();
        assert!(used.is_subset(&known), "a page uses more of the Tauri bridge than the capability grants: {used:?}");
    }
}

#[cfg(test)]
mod python_failed_tests {
    use super::python_failed_for;
    use std::cell::Cell;
    use std::path::PathBuf;

    const CHANGED: &str = "Windows cannot verify the digital signature for this file. (os error 577)";

    fn engine() -> PathBuf {
        PathBuf::from("data").join("engine").join("abc")
    }

    #[test]
    fn the_folder_named_is_the_pythons_own() {
        let python = engine().join("python.exe").display().to_string();
        let asked = Cell::new(false);
        let text = python_failed_for(Some(1260), "blocked", Some(python), || { asked.set(true); PathBuf::from("root") }, || false);
        assert!(text.contains(&format!("allow the engine's files in {};", engine().display())), "{text}");
        assert!(!asked.get(), "the engine root isn't asked for when the Python is known");
    }

    #[test]
    fn without_a_python_the_engine_root_is_named() {
        let text = python_failed_for(Some(1260), "blocked", None, || PathBuf::from("root"), || false);
        assert!(text.contains("allow the engine's files in root;"), "{text}");
    }

    #[test]
    fn with_its_own_folder_a_changed_file_goes_to_it() {
        let python = Some(engine().join("python.exe").display().to_string());
        let mine = python_failed_for(Some(577), CHANGED, python.clone(), || PathBuf::from("root"), || false);
        assert!(mine.contains("close KratosForge, delete the folder"), "{mine}");
        let its = python_failed_for(Some(577), CHANGED, python, || PathBuf::from("root"), || true);
        assert!(its.contains(&format!("ask IT to copy this build's engine into {} again.", engine().display())), "{its}");
        assert!(!its.contains("delete the folder"), "{its}");
    }

    #[test]
    fn other_errors_read_the_same_either_way() {
        for managed in [false, true] {
            assert_eq!(python_failed_for(Some(2), "not found", None, || PathBuf::from("root"), || managed), "Python was not found (not found).");
            assert_eq!(python_failed_for(None, "odd", None, || PathBuf::from("root"), || managed), "Python could not be started (odd).");
        }
    }
}

#[cfg(test)]
mod sidecar_log_tests {
    use super::*;
    use std::io::Write;

    #[test]
    fn a_restart_keeps_the_last_runs_log() {
        let dir = std::env::temp_dir().join(format!("kf-sidecar-log-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).unwrap();
        let log = dir.join("sidecar.log");
        let prev = dir.join("sidecar.prev.log");

        writeln!(open_sidecar_log(&log).unwrap(), "first run crashed").unwrap();
        assert!(!prev.exists());
        writeln!(open_sidecar_log(&log).unwrap(), "second run").unwrap();
        assert_eq!(std::fs::read_to_string(&prev).unwrap(), "first run crashed\n");
        assert_eq!(std::fs::read_to_string(&log).unwrap(), "second run\n");

        // A third start replaces the older copy with the second run's log.
        open_sidecar_log(&log).unwrap();
        assert_eq!(std::fs::read_to_string(&prev).unwrap(), "second run\n");
        assert_eq!(std::fs::read_to_string(&log).unwrap(), "");
        std::fs::remove_dir_all(&dir).unwrap();
    }

    #[test]
    fn a_log_past_its_cap_keeps_its_newest_lines_and_the_engine_keeps_writing_at_its_end() {
        let dir = std::env::temp_dir().join(format!("kf-sidecar-cap-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).unwrap();
        let log = dir.join("sidecar.log");
        let mut engine = open_sidecar_log(&log).unwrap(); // the handle the engine writes through
        for i in 0..100 {
            writeln!(engine, "line {i:03}").unwrap(); // 9 bytes a line
        }
        assert!(!trim_sidecar_log(&log, 2000).unwrap()); // 900 bytes: under the cap, left alone
        assert!(trim_sidecar_log(&log, 400).unwrap());
        writeln!(engine, "after the trim").unwrap();
        let text = std::fs::read_to_string(&log).unwrap();
        assert!(text.starts_with(SIDECAR_LOG_TRIMMED), "{text}");
        let lines: Vec<&str> = text.lines().skip(1).collect();
        assert_eq!(lines.last(), Some(&"after the trim"));
        assert_eq!(lines[lines.len() - 2], "line 099");
        assert!(lines[..lines.len() - 1].iter().all(|l| l.len() == 8 && l.starts_with("line ")), "{text}");
        assert!(text.len() <= SIDECAR_LOG_TRIMMED.len() + 200 + 15);
        assert!(!text.contains('\0'));
        std::fs::remove_dir_all(&dir).unwrap();
    }

    #[test]
    fn a_log_cut_inside_one_long_line_keeps_only_the_note_and_what_follows() {
        let dir = std::env::temp_dir().join(format!("kf-sidecar-line-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).unwrap();
        let log = dir.join("sidecar.log");
        let mut engine = open_sidecar_log(&log).unwrap();
        // One line longer than the half kept: no line start to cut at, so no half line is kept.
        engine.write_all(&[b'x'; 1000]).unwrap();
        assert!(trim_sidecar_log(&log, 400).unwrap());
        assert_eq!(std::fs::read_to_string(&log).unwrap(), SIDECAR_LOG_TRIMMED);
        writeln!(engine, "next").unwrap();
        assert_eq!(std::fs::read_to_string(&log).unwrap(), format!("{SIDECAR_LOG_TRIMMED}next\n"));
        std::fs::remove_dir_all(&dir).unwrap();
    }

    #[test]
    fn a_log_exactly_at_its_cap_is_left_alone_and_a_missing_one_is_an_error() {
        let dir = std::env::temp_dir().join(format!("kf-sidecar-edge-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).unwrap();
        let log = dir.join("sidecar.log");
        std::fs::write(&log, [b'a'; 400]).unwrap();
        assert!(!trim_sidecar_log(&log, 400).unwrap());
        assert_eq!(std::fs::metadata(&log).unwrap().len(), 400);
        // Trimming twice in a row cuts once: the trimmed log is under the cap.
        std::fs::write(&log, "a\n".repeat(300)).unwrap();
        assert!(trim_sidecar_log(&log, 400).unwrap());
        assert!(!trim_sidecar_log(&log, 400).unwrap());
        assert!(trim_sidecar_log(&dir.join("gone.log"), 400).is_err());
        std::fs::remove_dir_all(&dir).unwrap();
    }

    #[test]
    fn a_log_in_a_missing_folder_cant_be_opened_and_the_engine_starts_without_one() {
        // Sidecar::start falls back to no stderr when this fails, rather than not starting.
        let dir = std::env::temp_dir().join(format!("kf-sidecar-nofolder-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        assert!(open_sidecar_log(&dir.join("sidecar.log")).is_err());
        assert!(!dir.exists());
    }

    #[test]
    fn a_crash_log_is_kept_even_when_the_last_run_left_an_older_copy() {
        let dir = std::env::temp_dir().join(format!("kf-sidecar-crash-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).unwrap();
        let log = dir.join("sidecar.log");
        let prev = dir.join("sidecar.prev.log");
        std::fs::write(&prev, "two runs ago\n").unwrap();
        std::fs::write(&log, "Traceback: the crash\n").unwrap();
        let mut engine = open_sidecar_log(&log).unwrap();
        writeln!(engine, "restarted").unwrap();
        assert_eq!(std::fs::read_to_string(&prev).unwrap(), "Traceback: the crash\n");
        assert_eq!(std::fs::read_to_string(&log).unwrap(), "restarted\n");
        std::fs::remove_dir_all(&dir).unwrap();
    }
}

#[cfg(test)]
mod updater_output_tests {
    use super::{updater_failure, updater_tail, verified_sha256};
    use std::collections::VecDeque;

    fn lines(range: std::ops::RangeInclusive<u32>) -> String {
        range.map(|i| format!("line {i}\n")).collect()
    }

    #[test]
    fn the_verified_checksum_is_read_from_the_downloads_last_lines() {
        let sha = "AB".repeat(32);
        let tail = updater_tail(format!("progress 100\nverified {sha}\n").as_bytes(), |_| {});
        assert_eq!(verified_sha256(&tail), Some(sha.to_ascii_lowercase()));
        for out in ["done\n", "verified abc\n", "verified \n"] {
            assert_eq!(verified_sha256(&updater_tail(out.as_bytes(), |_| {})), None, "{out}");
        }
    }

    #[test]
    fn every_line_reaches_the_log_and_progress_is_left_out_of_the_tail() {
        let mut logged = Vec::new();
        let tail = updater_tail("checking\nprogress 10\nprogress 20\ndone\n".as_bytes(), |l| logged.push(l.clone()));
        assert_eq!(logged, ["checking", "progress 10", "progress 20", "done"]);
        assert_eq!(tail, ["checking", "done"]);
    }

    #[test]
    fn the_tail_keeps_the_last_twelve_lines() {
        let tail = updater_tail(lines(1..=20).as_bytes(), |_| {});
        assert_eq!(tail.len(), 12);
        assert_eq!(tail.front().map(String::as_str), Some("line 9"));
        assert_eq!(tail.back().map(String::as_str), Some("line 20"));
    }

    #[test]
    fn a_failure_ends_with_stderr_and_keeps_twelve_lines() {
        let tail: VecDeque<String> = ["out 1", "out 2"].map(String::from).into();
        assert_eq!(updater_failure(tail, "err 1\nerr 2\n"), "out 1\nout 2\nerr 1\nerr 2");
        let full = updater_tail(lines(1..=12).as_bytes(), |_| {});
        let text = updater_failure(full, "Traceback\nValueError: bad zip\n");
        assert_eq!(text.lines().count(), 12);
        assert!(text.starts_with("line 3\n") && text.ends_with("Traceback\nValueError: bad zip"), "{text}");
    }

    #[test]
    fn a_failure_with_no_output_is_empty() {
        assert_eq!(updater_failure(VecDeque::new(), ""), "");
    }
}

/// The bridge between the app and the engine (`Sidecar::call`, `read_replies`, `exited`) and how an
/// engine is stopped (`SidecarState::shut_down`) or held back after a crash loop (`start_into`), against a
/// stand-in engine: this test binary run again as `fake_engine`, which speaks the engine's line protocol
/// on stdin and stdout. It starts the same way on Windows and Linux, with no Python.
#[cfg(test)]
mod sidecar_bridge_tests {
    use super::*;
    use std::time::{Duration, Instant};

    const FAKE: &str = "KRATOSFORGE_FAKE_ENGINE";

    /// Not a test of its own: with `FAKE` set it is the stand-in engine, and without it, it returns at once.
    ///
    /// - `echo`: answers each request with its method and params, until its input closes.
    /// - `reverse`: reads two requests, answers the second first, then echoes.
    /// - `error`, `error_object`, `no_result`: answers with an error text, an error that isn't text, or no result.
    /// - `crash`: writes a Python-style error to its log and exits with code 3 without answering.
    /// - `hang`: never answers and ignores its input closing.
    #[test]
    fn fake_engine() {
        let Ok(mode) = std::env::var(FAKE) else { return };
        let mut out = std::io::stdout();
        let mut answer = |reply: Value| {
            writeln!(out, "{reply}").unwrap();
            out.flush().unwrap();
        };
        let echo = |request: &Value| json!({ "id": request["id"], "result": { "method": request["method"], "params": request["params"] } });
        let mut lines = std::io::stdin().lock().lines().map_while(Result::ok).map(|l| serde_json::from_str::<Value>(&l).unwrap());
        match mode.as_str() {
            "crash" => {
                let mut err = std::io::stderr();
                err.write_all(b"engine starting\n\nTraceback (most recent call last):\n  File \"server.py\", line 1\nValueError: bad settings file\n").unwrap();
                err.flush().unwrap();
                std::process::exit(3);
            }
            "hang" => loop {
                std::thread::sleep(Duration::from_secs(60));
            },
            "reverse" => {
                let (first, second) = (lines.next().unwrap(), lines.next().unwrap());
                answer(echo(&second));
                answer(echo(&first));
            }
            _ => {}
        }
        for request in lines {
            answer(match mode.as_str() {
                "error" => json!({ "id": request["id"], "error": "That notebook doesn't exist." }),
                "error_object" => json!({ "id": request["id"], "error": { "code": 7 } }),
                "no_result" => json!({ "id": request["id"] }),
                _ => echo(&request),
            });
        }
    }

    fn folder(name: &str) -> PathBuf {
        let dir = std::env::temp_dir().join(format!("kf-bridge-{name}-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).unwrap();
        dir
    }

    /// A stand-in engine wired up the way `Sidecar::start` wires the real one.
    fn start(mode: &str, log: &Path) -> Sidecar {
        let stderr = open_sidecar_log(log).map(Stdio::from).unwrap_or_else(|_| Stdio::null());
        let mut child = Command::new(std::env::current_exe().unwrap())
            // Terse (-q), so the test runner's own output is whole lines the bridge drops (they carry no id)
            // and never the start of a line an answer is written on.
            .args(["sidecar_bridge_tests::fake_engine", "--exact", "--nocapture", "--test-threads=1", "-q", "--color", "never"])
            .env(FAKE, mode)
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(stderr)
            .spawn()
            .unwrap();
        let stdin = Mutex::new(child.stdin.take().unwrap());
        let stdout = child.stdout.take().unwrap();
        let pending = Arc::new(Mutex::new(replies::Pending::default()));
        let reader = pending.clone();
        std::thread::spawn(move || read_replies(stdout, reader));
        Sidecar {
            child: Arc::new(Mutex::new(child)),
            stdin,
            pending,
            next_id: AtomicU64::new(1),
            log: log.to_path_buf(),
            started: Instant::now(),
            stopped: Default::default(),
            noted: Default::default(),
            counted: Default::default(),
        }
    }

    fn state() -> SidecarState {
        SidecarState {
            sidecar: Mutex::new(None),
            child: Mutex::new(None),
            updating: Default::default(),
            installing: Default::default(),
            crash_loop: Mutex::new(crash::CrashLoop::default()),
        }
    }

    fn running(engine: &Sidecar) -> bool {
        matches!(engine.child.lock().unwrap().try_wait(), Ok(None))
    }

    #[test]
    fn each_call_gets_the_answer_to_its_own_request() {
        let dir = folder("echo");
        let engine = start("echo", &dir.join("sidecar.log"));
        let first = engine.call("list_notebooks", json!({ "folder": "Sales" })).unwrap();
        assert_eq!(first, json!({ "method": "list_notebooks", "params": { "folder": "Sales" } }));
        let second = engine.call("app_settings", json!({})).unwrap();
        assert_eq!(second["method"], "app_settings");
        assert_eq!(engine.next_id.load(Ordering::SeqCst), 3, "each request takes the next id");
        drop(engine);
        std::fs::remove_dir_all(&dir).unwrap();
    }

    #[test]
    fn answers_that_come_back_out_of_order_still_reach_their_own_calls() {
        let dir = folder("reverse");
        let engine = Arc::new(start("reverse", &dir.join("sidecar.log")));
        let calls: Vec<_> = ["run_cell", "poll_cell"]
            .into_iter()
            .map(|method| {
                let engine = engine.clone();
                let call = std::thread::spawn(move || engine.call(method, json!({ "cell": method })));
                // The first request goes out before the second, so the engine answers the second first.
                std::thread::sleep(Duration::from_millis(200));
                (method, call)
            })
            .collect();
        for (method, call) in calls {
            let answer = call.join().unwrap().unwrap();
            assert_eq!(answer["method"], method);
            assert_eq!(answer["params"]["cell"], method);
        }
        drop(engine);
        std::fs::remove_dir_all(&dir).unwrap();
    }

    #[test]
    fn an_engine_error_comes_back_as_its_text_and_an_answer_without_a_result_is_null() {
        let dir = folder("errors");
        for (mode, want) in [
            ("error", Err("That notebook doesn't exist.".to_string())),
            ("error_object", Err("Unknown sidecar error".to_string())),
            ("no_result", Ok(Value::Null)),
        ] {
            let engine = start(mode, &dir.join(format!("{mode}.log")));
            assert_eq!(engine.call("open_notebook", json!({ "name": "missing" })), want, "{mode}");
        }
        std::fs::remove_dir_all(&dir).unwrap();
    }

    #[test]
    fn an_engine_that_dies_reports_the_end_of_its_log_and_how_it_ended_once() {
        let dir = folder("crash");
        let log = dir.join("sidecar.log");
        let engine = start("crash", &log);
        let err = engine.call("open_notebook", json!({})).unwrap_err();
        let lines: Vec<&str> = err.lines().collect();
        assert_eq!(lines[0], SIDECAR_EXITED);
        // The last three lines that aren't blank: the error, and the line saying how it ended.
        assert_eq!(lines[1], "  File \"server.py\", line 1");
        assert_eq!(lines[2], "ValueError: bad settings file");
        assert!(lines[3].ends_with("seconds: it exited with code 3."), "{err}");
        assert_eq!(lines[4], format!("Full log: {}", log.display()));

        // Every later call hears the same at once, and how it ended is written to the log only once.
        let again = engine.call("list_notebooks", json!({})).unwrap_err();
        assert!(again.starts_with(SIDECAR_EXITED), "{again}");
        let text = std::fs::read_to_string(&log).unwrap();
        assert_eq!(text.matches("The engine stopped after").count(), 1, "{text}");
        assert!(text.starts_with("engine starting\n"), "the engine's own output is kept: {text}");
        drop(engine);
        std::fs::remove_dir_all(&dir).unwrap();
    }

    #[test]
    fn an_engine_ended_on_purpose_is_logged_as_such_and_with_no_log_the_message_stands_alone() {
        let dir = folder("stopped");
        let log = dir.join("sidecar.log");
        let engine = start("hang", &log);
        engine.stopped.store(true, Ordering::SeqCst);
        engine.child.lock().unwrap().kill().unwrap();
        let err = engine.call("run_cell", json!({})).unwrap_err();
        assert!(err.contains("KratosForge ended it (Stop or an update)."), "{err}");
        drop(engine);

        // A log that can't be written or read leaves the plain message, with no empty tail or path.
        let engine = start("crash", &dir.join("missing").join("sidecar.log"));
        assert_eq!(engine.call("run_cell", json!({})).unwrap_err(), SIDECAR_EXITED);
        drop(engine);
        std::fs::remove_dir_all(&dir).unwrap();
    }

    #[test]
    fn shutting_down_with_no_engine_says_none_was_running() {
        assert_eq!(state().shut_down(Duration::from_millis(100)), Ok(false));
    }

    #[test]
    fn an_idle_engine_ends_when_its_input_closes() {
        let dir = folder("idle");
        let state = state();
        let engine = Arc::new(start("echo", &dir.join("sidecar.log")));
        engine.call("app_settings", json!({})).unwrap();
        let child = engine.child.clone();
        *state.child.lock().unwrap() = Some(child.clone());
        *state.sidecar.lock().unwrap() = Some(engine);

        assert_eq!(state.shut_down(Duration::from_secs(20)), Ok(true));
        assert!(state.sidecar.lock().unwrap().is_none() && state.child.lock().unwrap().is_none());
        // It ended on its own, because its input closed: exit code 0, not killed.
        assert_eq!(child.lock().unwrap().try_wait().unwrap().and_then(|s| s.code()), Some(0));
        std::fs::remove_dir_all(&dir).unwrap();
    }

    #[test]
    fn an_engine_that_ignores_its_input_closing_is_ended_after_the_grace_time() {
        let dir = folder("hang");
        let state = state();
        let engine = Arc::new(start("hang", &dir.join("sidecar.log")));
        let child = engine.child.clone();
        *state.sidecar.lock().unwrap() = Some(engine);

        let began = Instant::now();
        assert_eq!(state.shut_down(Duration::from_millis(500)), Ok(true));
        assert!(began.elapsed() >= Duration::from_millis(500), "it waited the grace time first");
        assert!(child.lock().unwrap().try_wait().unwrap().is_some(), "the process is gone");
        std::fs::remove_dir_all(&dir).unwrap();
    }

    #[test]
    fn an_engine_a_call_still_holds_is_ended_and_the_hand_over_is_refused() {
        let dir = folder("held");
        let state = state();
        let engine = Arc::new(start("hang", &dir.join("sidecar.log")));
        let held = engine.clone(); // a call in flight
        *state.sidecar.lock().unwrap() = Some(engine);

        let err = state.shut_down(Duration::from_millis(300)).unwrap_err();
        assert_eq!(err, "The engine was still answering a call, so the new build wasn't put in place.");
        assert!(held.stopped.load(Ordering::SeqCst), "it's marked as ended on purpose, not a crash");
        // The process was ended so the call could return.
        assert!(held.child.lock().unwrap().wait().is_ok());
        assert!(!running(&held));
        assert!(state.sidecar.lock().unwrap().is_none());
        drop(held);
        std::fs::remove_dir_all(&dir).unwrap();
    }

    #[test]
    fn an_engine_is_not_started_while_a_crash_loop_is_waited_out() {
        let state = state();
        {
            let mut crash_loop = state.crash_loop.lock().unwrap();
            for _ in 0..crash::STRIKES {
                crash_loop.ended(Duration::from_secs(1), Instant::now(), "ValueError: bad settings file");
            }
        }
        let mut slot = None;
        let err = state.start_into(&mut slot).unwrap_err();
        assert!(err.starts_with(crash::SAFE_MODE), "{err}");
        assert!(err.ends_with("The last time: ValueError: bad settings file"), "{err}");
        assert!(slot.is_none() && state.child.lock().unwrap().is_none(), "nothing was started");
    }

    #[test]
    fn a_running_engine_is_kept_even_while_a_crash_loop_is_waited_out() {
        let dir = folder("kept");
        let state = state();
        {
            let mut crash_loop = state.crash_loop.lock().unwrap();
            for _ in 0..crash::STRIKES {
                crash_loop.ended(Duration::from_secs(1), Instant::now(), "crashed");
            }
        }
        let engine = Arc::new(start("echo", &dir.join("sidecar.log")));
        let mut slot = Some(engine.clone());
        assert_eq!(state.start_into(&mut slot), Ok(()));
        assert!(slot.as_ref().is_some_and(|kept| Arc::ptr_eq(kept, &engine)));
        drop((slot, engine));
        std::fs::remove_dir_all(&dir).unwrap();
    }
}

#[cfg(test)]
mod policy_rule_tests {
    use super::{channel_name, mirror_from};

    const MIRROR: &str = r#"{"auto_update": false, "engine_download_url": "https://files.contoso.com/kf/"}"#;

    #[test]
    fn the_policy_files_channel_wins_over_the_persons() {
        assert_eq!(channel_name(r#"{"channel": "stable"}"#, r#"{"channel": "preview"}"#), "stable");
        assert_eq!(channel_name(r#"{"channel": "preview"}"#, r#"{"channel": "stable"}"#), "preview");
        // No policy, or one that doesn't set the channel as text: the person's choice.
        assert_eq!(channel_name("", r#"{"channel": "preview"}"#), "preview");
        assert_eq!(channel_name(r#"{"channel": ""}"#, r#"{"channel": "preview"}"#), "preview");
        assert_eq!(channel_name(r#"{"channel": 1}"#, r#"{"channel": "preview"}"#), "preview");
        assert_eq!(channel_name("\u{feff}{\"channel\": \"preview\"}", ""), "preview", "a byte-order mark is skipped");
    }

    #[test]
    fn a_policy_channel_that_isnt_one_is_stable_as_settings_shows() {
        // app_settings.load: an unknown policy value is reported and the default applies, not the person's.
        for policy in [r#"{"channel": "nightly"}"#, r#"{"channel": "Preview"}"#] {
            assert_eq!(channel_name(policy, r#"{"channel": "preview"}"#), "stable", "{policy}");
        }
    }

    #[test]
    fn group_policys_channel_reaches_the_rule() {
        use crate::policy_registry::{overlay, Raw};
        let gp = [("channel".to_string(), Raw::Text("preview".into()))];
        assert_eq!(channel_name(&overlay(r#"{"channel": "stable"}"#, &gp), ""), "preview");
        let gp = [("channel".to_string(), Raw::Text("nightly".into()))];
        assert_eq!(channel_name(&overlay(r#"{"channel": "preview"}"#, &gp), r#"{"channel": "preview"}"#), "stable");
    }

    #[test]
    fn stable_is_the_default_for_anything_else() {
        for (policy, user) in [("", ""), ("not json", "{"), ("", r#"{"channel": "Preview"}"#), (r#"{"channel": 1}"#, r#"{"channel": null}"#)] {
            assert_eq!(channel_name(policy, user), "stable", "{policy:?} {user:?}");
        }
    }

    #[test]
    fn its_engine_folder_is_used_only_from_a_trusted_file_with_updates_off() {
        assert_eq!(mirror_from(MIRROR, Ok(())), Ok(Some("https://files.contoso.com/kf".into())));
        assert_eq!(mirror_from(MIRROR, Err("a standard user can change it".into())), Err("a standard user can change it".into()));
        // With updates on the engine isn't one known build, so the folder isn't used, trusted or not.
        let updates_on = r#"{"engine_download_url": "https://files.contoso.com/kf"}"#;
        assert_eq!(mirror_from(updates_on, Ok(())), Ok(None));
        assert_eq!(mirror_from(updates_on, Err("untrusted".into())), Ok(None));
    }

    #[test]
    fn no_or_an_unusable_address_means_github_whatever_the_trust() {
        for text in [r#"{"auto_update": false}"#, r#"{"auto_update": false, "engine_download_url": "http://files.contoso.com/kf"}"#,
                     r#"{"auto_update": false, "engine_download_url": "https://user@files.contoso.com/kf"}"#] {
            assert_eq!(mirror_from(text, Ok(())), Ok(None), "{text}");
            assert_eq!(mirror_from(text, Err("untrusted".into())), Ok(None), "{text}");
        }
        // No readable policy file: updates are on, so there is no engine folder.
        for text in ["", "not json"] {
            assert_eq!(mirror_from(text, Err("missing".into())), Ok(None), "{text}");
        }
    }
}

/// The page asks the shell to open links and files; these are the asks it refuses before anything is
/// started. (The ones it allows start the browser, the mail app or VS Code, so they aren't run here.)
#[cfg(test)]
mod open_refusal_tests {
    use super::*;

    #[test]
    fn only_https_and_mailto_links_are_opened() {
        for (link, scheme) in [
            ("http://example.com/", "http"),
            ("file:///C:/Windows/System32/notepad.exe", "file"),
            ("javascript:alert(1)", "javascript"),
            ("kratosforge://open?notebook=x", "kratosforge"),
            ("vscode://file/C:/x.ipynb", "vscode"),
            ("ms-settings:privacy", "ms-settings"),
        ] {
            assert_eq!(open_link(link.into()), Err(format!("Not opening a {scheme} link")), "{link}");
        }
        // Not a whole address at all.
        assert!(open_link("notepad.exe".into()).is_err());
        assert!(open_link(String::new()).is_err());
    }

    #[test]
    fn vs_code_opens_only_a_notebook_or_folder_on_this_pc_inside_the_notebooks_folders() {
        for path in ["notebooks/sales.ipynb", r"\\host\share\sales.ipynb", "//host/share/sales.ipynb"] {
            assert_eq!(
                open_in_vscode(path.into(), false),
                Err(format!("Not a notebook or folder on this PC: {path}")),
                "{path}"
            );
        }
        let dir = std::env::temp_dir().join(format!("kf-open-vscode-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).unwrap();
        let missing = dir.join("missing.ipynb");
        let text = dir.join("notes.txt");
        std::fs::write(&text, "not a notebook").unwrap();
        for path in [&missing, &text] {
            let path = path.to_string_lossy().to_string();
            assert_eq!(open_in_vscode(path.clone(), true), Err(format!("Not a notebook or folder: {path}")));
        }
        // A real notebook, and a folder, outside the app's notebooks folder and its repositories.
        let notebook = dir.join("sales.IPYNB");
        std::fs::write(&notebook, "{}").unwrap();
        for path in [&notebook, &dir] {
            let path = path.to_string_lossy().to_string();
            assert_eq!(
                open_in_vscode(path.clone(), false),
                Err(format!("Not in the notebooks folder or a repository opened in Source control: {path}"))
            );
        }
        std::fs::remove_dir_all(&dir).unwrap();
    }
}

#[cfg(test)]
mod release_rule_tests {
    use super::*;

    const A: &str = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa";
    const B: &str = "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb";
    const NOW: i64 = 1_760_800_000;

    fn state(name: &str) -> (PathBuf, PathBuf) {
        let dir = std::env::temp_dir().join(format!("kf-release-rule-{name}-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).unwrap();
        let path = dir.join("update-state.json");
        (dir, path)
    }

    fn release(commit: &str, published: i64, tag: Option<&str>) -> Value {
        let mut r = json!({ "commit": commit, "exe_sha256": "e".repeat(64), "published": published });
        if let Some(t) = tag {
            r["tag"] = json!(t);
        }
        r
    }

    #[test]
    fn a_valid_release_is_remembered_and_offered() {
        let (dir, path) = state("valid");
        let mut r = release(A, NOW, None);
        release_rule(&mut r, "stable", &path, NOW);
        assert!(r.get("refused").is_none());
        assert_eq!(update_guard::offered(&path).as_deref(), Some(A));
        assert_eq!(update_guard::load_seen(&path, "stable").map(|s| s.commit).as_deref(), Some(A));
        std::fs::remove_dir_all(&dir).unwrap();
    }

    #[test]
    fn the_reports_own_tag_picks_the_channel() {
        let (dir, path) = state("tag");
        let mut r = release(A, NOW, Some("latest"));
        release_rule(&mut r, "stable", &path, NOW);
        assert!(update_guard::load_seen(&path, "latest").is_some());
        assert!(update_guard::load_seen(&path, "stable").is_none());
        std::fs::remove_dir_all(&dir).unwrap();
    }

    #[test]
    fn an_older_release_is_refused_and_nothing_is_offered() {
        let (dir, path) = state("older");
        release_rule(&mut release(A, NOW, None), "stable", &path, NOW);
        let mut older = release(B, NOW - 3600, None);
        release_rule(&mut older, "stable", &path, NOW);
        assert!(older["refused"].as_str().unwrap().contains("older release"));
        assert_eq!(update_guard::offered(&path), None);
        assert_eq!(update_guard::load_seen(&path, "stable").map(|s| s.commit).as_deref(), Some(A));
        std::fs::remove_dir_all(&dir).unwrap();
    }

    #[test]
    fn a_build_rolled_back_here_is_refused() {
        let (dir, path) = state("failed");
        update_guard::record_failed(&path, A).unwrap();
        let mut r = release(A, NOW, None);
        release_rule(&mut r, "stable", &path, NOW);
        assert!(r["refused"].as_str().unwrap().contains("didn't finish starting on this PC"));
        assert_eq!(update_guard::offered(&path), None);
        std::fs::remove_dir_all(&dir).unwrap();
    }

    #[test]
    fn a_release_without_a_checksum_is_refused() {
        let (dir, path) = state("nosum");
        let mut r = json!({ "commit": A, "published": NOW });
        release_rule(&mut r, "stable", &path, NOW);
        assert!(r["refused"].as_str().unwrap().contains("no checksum"));
        assert_eq!(update_guard::offered(&path), None);
        std::fs::remove_dir_all(&dir).unwrap();
    }
}

#[cfg(test)]
mod engine_choice_tests {
    use super::{engine_build_allowed, pick_engine};
    use std::cell::Cell;
    use std::path::PathBuf;

    const OWN: &str = "aaaaaaa1111111111111111111111111111111111";
    const OTHER: &str = "bbbbbbb2222222222222222222222222222222222";

    fn root(name: &str, builds: &[&str]) -> PathBuf {
        let dir = std::env::temp_dir().join(format!("kf-engine-choice-{name}-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        for build in builds {
            std::fs::create_dir_all(dir.join(build)).unwrap();
            std::fs::write(dir.join(build).join("python.exe"), "stand-in").unwrap();
        }
        std::fs::create_dir_all(&dir).unwrap();
        dir
    }

    fn none() -> Option<Result<PathBuf, String>> {
        None
    }

    #[test]
    fn this_builds_engine_is_used_before_any_other() {
        let dir = root("own", &[OTHER, OWN]);
        let asked = Cell::new(false);
        let got = pick_engine(none, &dir, OWN, || { asked.set(true); false });
        assert_eq!(got, Some(dir.join(OWN).join("python.exe")));
        assert!(!asked.get(), "whether the build is signed isn't asked when its own engine is there");
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn an_unsigned_build_falls_back_to_another_builds_engine_but_a_signed_one_never_does() {
        let dir = root("other", &[OTHER, ".unpacking"]);
        assert_eq!(pick_engine(none, &dir, OWN, || false), Some(dir.join(OTHER).join("python.exe")));
        assert_eq!(pick_engine(none, &dir, OWN, || true), None);
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn a_hidden_folder_such_as_a_download_being_unpacked_is_never_run() {
        let dir = root("hidden", &[".unpacking"]);
        assert_eq!(pick_engine(none, &dir, OWN, || false), None);
        assert_eq!(pick_engine(none, &dir.join("missing"), OWN, || false), None);
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn its_engine_folder_wins_and_one_that_cant_be_used_means_no_engine_at_all() {
        let dir = root("it", &[OWN, OTHER]);
        let it = PathBuf::from(r"C:\Program Files\KratosForge\engine\x\python.exe");
        let signed_asked = Cell::new(false);
        let got = pick_engine(|| Some(Ok(it.clone())), &dir, OWN, || { signed_asked.set(true); false });
        assert_eq!(got, Some(it));
        // IT asked for its folder, so the per-user engines their rules block are not a fallback.
        assert_eq!(pick_engine(|| Some(Err("not admin-only".into())), &dir, OWN, || false), None);
        assert!(!signed_asked.get());
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn any_engine_build_is_allowed_unless_only_this_builds_own_may_run() {
        let updates_asked = Cell::new(false);
        assert_eq!(engine_build_allowed(OTHER, OWN, || false, || { updates_asked.set(true); true }), Ok(()));
        assert!(!updates_asked.get());
        assert_eq!(engine_build_allowed(&OWN.to_uppercase(), OWN, || true, || true), Ok(()), "build ids match without case");
    }

    #[test]
    fn a_signed_build_refuses_another_engine_and_says_an_app_update_brings_its_own() {
        let why = engine_build_allowed(OTHER, OWN, || true, || true).unwrap_err();
        assert!(why.starts_with("This signed build runs only its own engine (build aaaaaaa)"), "{why}");
        assert!(why.contains("the engine offered is build bbbbbbb"), "{why}");
    }

    #[test]
    fn with_updates_off_another_engine_is_refused_and_it_is_asked_for_the_exe() {
        let why = engine_build_allowed(OTHER, OWN, || true, || false).unwrap_err();
        assert!(why.starts_with("Your organization rolls out builds itself, and the engine offered is build bbbbbbb, not this app's build aaaaaaa"), "{why}");
    }
}

#[cfg(test)]
mod download_source_tests {
    use super::{mirror_host, release_url, setting};

    #[test]
    fn a_setting_is_read_from_json_text() {
        assert_eq!(setting(r#"{"channel":"latest"}"#, "channel").as_deref(), Some("latest"));
        assert_eq!(setting("\u{feff}{\"a\":\"b\"}", "a").as_deref(), Some("b"));
    }

    #[test]
    fn a_missing_or_unreadable_setting_is_none() {
        assert_eq!(setting(r#"{"a":"b"}"#, "c"), None);
        assert_eq!(setting(r#"{"a":true}"#, "a"), None);
        assert_eq!(setting(r#"{"a":null}"#, "a"), None);
        assert_eq!(setting("not json", "a"), None);
        assert_eq!(setting("", "a"), None);
        assert_eq!(setting(r#"["a"]"#, "a"), None);
    }

    #[test]
    fn files_come_from_the_github_release_without_an_it_folder() {
        assert_eq!(
            release_url(None, "stable", "version.json"),
            "https://github.com/KratosDataGod/KratosForge/releases/download/stable/version.json"
        );
        assert_eq!(mirror_host(None), "github.com");
    }

    #[test]
    fn files_come_from_the_it_folder_when_there_is_one() {
        let folder = Some("https://files.example.com/kratosforge/build-13cd5dfa54ee".to_string());
        assert_eq!(
            release_url(folder.clone(), "stable", "engine.zip"),
            "https://files.example.com/kratosforge/build-13cd5dfa54ee/engine.zip"
        );
        assert_eq!(mirror_host(folder), "files.example.com");
    }

    #[test]
    fn a_folder_without_a_host_names_github() {
        assert_eq!(mirror_host(Some("not a url".to_string())), "github.com");
        assert_eq!(mirror_host(Some("file:///C:/engines".to_string())), "github.com");
    }
}

#[cfg(test)]
mod call_outcome_tests {
    use super::{call_outcome, CallOutcome, SIDECAR_EXITED, SIDECAR_STUCK};
    use serde_json::json;
    use std::time::Duration;

    const SOON: Duration = crate::crash::SOON;
    const BRIEF: Duration = Duration::from_secs(5);

    fn exited(tail: &str) -> Result<serde_json::Value, String> {
        Err(format!("{SIDECAR_EXITED}\n{tail}\nFull log: C:\\Users\\a\\AppData\\Local\\FabricDesktop\\sidecar.log"))
    }

    #[test]
    fn an_engine_that_crashes_counts_toward_a_crash_loop_with_the_end_of_its_log() {
        let got = call_outcome(&exited("Traceback (most recent call last):\nValueError: bad settings file"), false, BRIEF, false);
        assert_eq!(got, CallOutcome {
            crashed: Some("Traceback (most recent call last): | ValueError: bad settings file".into()),
            settled: false,
            ended: true,
            forget_verified: false,
        });
        // Nothing in its log but the full-log line, or no tail at all.
        let quiet = format!("{SIDECAR_EXITED}\nFull log: C:\\x\\sidecar.log");
        assert_eq!(call_outcome(&Err(quiet), false, BRIEF, false).crashed.as_deref(), Some("nothing was written to its log"));
        assert_eq!(call_outcome(&Err(SIDECAR_EXITED.into()), false, SOON * 2, false).crashed.as_deref(), Some("nothing was written to its log"));
    }

    #[test]
    fn an_engine_stopped_on_purpose_ends_but_never_counts() {
        let got = call_outcome(&exited("killed"), true, BRIEF, false);
        assert_eq!(got, CallOutcome { crashed: None, settled: false, ended: true, forget_verified: false });
    }

    #[test]
    fn a_stuck_engine_ends_without_counting_or_settling() {
        let got = call_outcome(&Err(format!("{SIDECAR_STUCK} It didn't answer list_notebooks.")), false, SOON * 2, false);
        assert_eq!(got, CallOutcome { crashed: None, settled: false, ended: true, forget_verified: false });
    }

    #[test]
    fn an_answer_after_the_engine_has_run_a_while_ends_a_crash_loop() {
        for result in [Ok(json!({"ok": true})), Err("That notebook doesn't exist.".to_string())] {
            assert_eq!(call_outcome(&result, false, SOON, false), CallOutcome { settled: true, ..Default::default() }, "{result:?}");
            // Too soon after starting to know the engine is healthy.
            assert_eq!(call_outcome(&result, false, SOON - Duration::from_millis(1), false), CallOutcome::default(), "{result:?}");
        }
    }

    #[test]
    fn only_an_engine_that_ends_on_its_first_call_has_its_check_forgotten() {
        assert!(call_outcome(&exited("x"), false, BRIEF, true).forget_verified);
        // Stopped on the first call still means it never answered once.
        assert!(call_outcome(&exited("x"), true, BRIEF, true).forget_verified);
        assert!(!call_outcome(&exited("x"), false, BRIEF, false).forget_verified);
        assert!(!call_outcome(&Err(SIDECAR_STUCK.into()), false, BRIEF, true).forget_verified);
        assert!(!call_outcome(&Ok(json!(1)), false, BRIEF, true).forget_verified);
    }
}
