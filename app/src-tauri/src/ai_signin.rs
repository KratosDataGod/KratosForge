//! App Studio's AI tiles (WR-776): the provider's own key page, in a KratosForge window.
//!
//! The window shows only that provider's pages and the sign-in pages it sends people to; any other
//! address goes nowhere. It has its own label, which no capability file names, so the page can't
//! reach the app's commands (the invoke guard refuses its origin too). No new windows, no downloads,
//! no developer tools, and its own WebView2 data folder, so its sign-in is kept apart from the app's
//! and from the Fabric view's. No script is put into the page and nothing is read from it: the engine
//! picks up the key the person copies (appstudio/signin.py).

use tauri::Url;

pub const LABEL: &str = "ai-signin";

/// Each tile's key page and the hosts its window may visit: the provider's console and the sign-in
/// services it offers. Exact host names only. The engine's copy of the pages is appstudio/signin.py TILES.
pub const TILES: [(&str, &str, &[&str]); 4] = [
    ("claude", "https://console.anthropic.com/settings/keys",
     &["console.anthropic.com", "platform.claude.com", "claude.ai", "accounts.google.com"]),
    ("chatgpt", "https://platform.openai.com/api-keys",
     &["platform.openai.com", "auth.openai.com", "accounts.google.com", "login.microsoftonline.com",
       "login.live.com", "appleid.apple.com"]),
    ("gemini", "https://aistudio.google.com/apikey",
     &["aistudio.google.com", "accounts.google.com", "consent.google.com"]),
    ("mistral", "https://console.mistral.ai/api-keys",
     &["console.mistral.ai", "auth.mistral.ai", "accounts.google.com", "login.microsoftonline.com"]),
];

pub fn tile(id: &str) -> Option<(&'static str, &'static str, &'static [&'static str])> {
    TILES.iter().find(|(t, _, _)| *t == id).copied()
}

/// Whether the tile's window may go to `url`: https, no user name or port, a host on the tile's list.
pub fn allows(id: &str, url: &Url) -> bool {
    let Some((_, _, hosts)) = tile(id) else { return false };
    url.scheme() == "https" && url.username().is_empty() && url.password().is_none() && url.port().is_none()
        && url.host_str().is_some_and(|h| hosts.contains(&h))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn each_tile_opens_its_own_page_and_keeps_to_its_hosts() {
        for (id, page, _) in TILES {
            assert!(allows(id, &Url::parse(page).unwrap()), "{id}");
        }
        let ok = |id: &str, u: &str| allows(id, &Url::parse(u).unwrap());
        assert!(ok("claude", "https://accounts.google.com/o/oauth2/auth?x=1"));
        for bad in ["http://console.anthropic.com/settings/keys", "https://console.anthropic.com.evil.com/",
                    "https://evil.com/console.anthropic.com", "https://a@console.anthropic.com/",
                    "https://console.anthropic.com:8443/", "https://x.console.anthropic.com/", "https://platform.openai.com/",
                    "file:///C:/x", "javascript:alert(1)", "data:text/html,x"] {
            assert!(!ok("claude", bad), "{bad}");
        }
        assert!(!ok("nope", "https://console.anthropic.com/"));
        assert!(tile("copilot").is_none() && tile("local").is_none(), "only key tiles open a page");
    }

    #[test]
    fn the_sign_in_window_has_no_capability() {
        let caps = include_str!("../capabilities/default.json");
        assert!(!caps.contains(LABEL), "the provider's page must not reach the app's commands");
        let main_rs = include_str!("main.rs");
        let open = main_rs.split("fn ai_sign_in_open(").nth(1).expect("the command").split("\n\u{7d}").next().unwrap();
        for needed in [".devtools(false)", ".on_download(", ".data_directory(", "NewWindowResponse::Deny", "ai_signin::allows("] {
            assert!(open.contains(needed), "{needed}");
        }
    }

    #[test]
    fn the_engine_opens_the_same_pages() {
        let engine = include_str!("../../../sidecar/fabric_desktop/appstudio/signin.py");
        for (id, page, _) in TILES {
            assert!(engine.contains(&format!("\"{id}\"")) && engine.contains(&format!("\"page\": \"{page}\"")), "{id}");
        }
    }
}
