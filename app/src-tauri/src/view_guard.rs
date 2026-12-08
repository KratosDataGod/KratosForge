//! Keeps the Fabric view from freezing the app (WR-824).
//!
//! The Fabric view is a WebView2 child of its window, in a browser process of its own (main.rs, `sso`).
//! Two things could leave the shell's main thread stuck for good, with the window still drawn but no
//! longer answering:
//! - A window closed with its Fabric view still in it. main.rs closes the view first, then the window.
//! - WebView2 never answering while the view starts, for example when an earlier copy's browser process
//!   for the same profile hung. The wait for its environment now happens off the main thread, with a
//!   time limit ([`wait_for`]).
//!
//! The marker covers what is left. It is written before a Fabric view starts and removed once every
//! Fabric view has closed. If the app ends any other way (frozen, then ended in Task Manager), the next
//! start finds it ([`take_at_start`]). The page that the app reopens on then doesn't start the view by
//! itself: it says so and offers to open it.

use std::path::Path;
use std::sync::mpsc::{Receiver, RecvTimeoutError};
use std::time::Duration;

/// How long a Fabric view may take to start its WebView2 environment.
#[cfg_attr(not(windows), allow(dead_code))]
pub const START_LIMIT: Duration = Duration::from_secs(30);

/// What the page shows, with an Open Fabric here button, when the last run ended with a Fabric view open.
pub const HELD_BACK: &str = "KratosForge closed with Fabric still open last time, so Fabric wasn't \
    opened again by itself. Select Open Fabric here to open it.";

/// True when the last run left the marker behind. Either way, the marker is gone afterwards.
pub fn take_at_start(marker: &Path) -> bool {
    let was = marker.exists();
    let _ = std::fs::remove_file(marker);
    was
}

/// Says a Fabric view is starting or open. False when the marker couldn't be written. The view still
/// opens, but a freeze then won't be caught at the next start.
pub fn mark_open(marker: &Path) -> bool {
    std::fs::write(marker, b"").is_ok()
}

/// Says no Fabric view is open any more.
pub fn mark_closed(marker: &Path) {
    let _ = std::fs::remove_file(marker);
}

/// The answer from `rx`, waiting at most `limit`. On time-out, the error says what didn't start.
#[cfg_attr(not(windows), allow(dead_code))]
pub fn wait_for<T>(rx: &Receiver<Result<T, String>>, limit: Duration, what: &str) -> Result<T, String> {
    match rx.recv_timeout(limit) {
        Ok(answer) => answer,
        Err(RecvTimeoutError::Timeout) => Err(format!(
            "{what} didn't start within {} seconds. Close KratosForge, wait a minute, then open it again. \
             If it happens again, restart Windows.",
            limit.as_secs()
        )),
        Err(RecvTimeoutError::Disconnected) => Err(format!("{what} stopped before it started.")),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::sync::mpsc::channel;

    #[test]
    fn a_marker_left_by_the_last_run_is_seen_once_and_then_gone() {
        let dir = std::env::temp_dir().join(format!("kf-view-guard-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        let marker = dir.join("fabric-view.open");
        let _ = std::fs::remove_file(&marker);
        assert!(!take_at_start(&marker), "a clean end leaves no marker");
        assert!(mark_open(&marker));
        assert!(take_at_start(&marker), "the view was open when the run ended");
        assert!(!marker.exists());
        assert!(!take_at_start(&marker), "only the next start is held back");
        assert!(mark_open(&marker));
        mark_closed(&marker);
        assert!(!take_at_start(&marker), "a view that closed leaves nothing behind");
        mark_closed(&marker); // closing twice is fine
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn a_marker_that_cant_be_written_is_reported() {
        let missing = std::env::temp_dir().join("kf-view-guard-no-such-folder").join("deeper").join("m");
        assert!(!mark_open(&missing));
    }

    #[test]
    fn the_wait_ends_with_the_answer_or_a_clear_error() {
        let (tx, rx) = channel::<Result<u8, String>>();
        tx.send(Ok(7)).unwrap();
        assert_eq!(wait_for(&rx, Duration::from_millis(50), "The Fabric view"), Ok(7));
        tx.send(Err("refused".into())).unwrap();
        assert_eq!(wait_for(&rx, Duration::from_millis(50), "The Fabric view"), Err("refused".into()));

        let started = std::time::Instant::now();
        let late = wait_for(&rx, Duration::from_millis(100), "The Fabric view").unwrap_err();
        assert!(started.elapsed() < Duration::from_secs(5), "a silent WebView2 doesn't hold the caller");
        assert!(late.starts_with("The Fabric view didn't start within 0 seconds."), "{late}");

        drop(tx);
        assert_eq!(wait_for(&rx, Duration::from_secs(5), "The Fabric view"), Err("The Fabric view stopped before it started.".into()));
    }

    #[test]
    fn the_time_limit_is_long_enough_for_a_slow_pc_and_short_enough_to_notice() {
        assert!((10..=60).contains(&START_LIMIT.as_secs()));
    }
}
