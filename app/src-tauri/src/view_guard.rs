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
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::mpsc::{Receiver, RecvTimeoutError};
use std::sync::{Condvar, Mutex};
use std::time::Duration;

/// How long a Fabric view may take to start its WebView2 environment.
#[cfg_attr(not(windows), allow(dead_code))]
pub const START_LIMIT: Duration = Duration::from_secs(30);

/// What the page shows, with an Open Fabric here button, when the last run ended with a Fabric view open.
pub const HELD_BACK: &str = "KratosForge closed with Fabric still open last time, so Fabric wasn't \
    opened again by itself. Select Open Fabric here to open it.";

/// Whether a Fabric view may start now. While the start is held back (`held`), it starts only when the
/// person asked (`open`, Open Fabric here), and that lifts the hold for the rest of the run.
pub fn may_start(held: &AtomicBool, open: bool) -> Result<(), &'static str> {
    if open {
        held.store(false, Ordering::SeqCst);
        Ok(())
    } else if held.load(Ordering::SeqCst) {
        Err(HELD_BACK)
    } else {
        Ok(())
    }
}

#[cfg_attr(not(windows), allow(dead_code))]
/// Why [`wait_for`] has no answer.
#[derive(Debug, PartialEq, Eq)]
pub enum NoAnswer {
    /// Nothing came within the limit: WebView2 isn't answering.
    Late(String),
    /// The answer was an error, or the sender went away.
    Failed(String),
}

/// How long the main window waits for its page to save before it closes (WR-829).
pub const SAVE_BEFORE_CLOSE: Duration = Duration::from_secs(5);

/// The main window's close, held until its page has saved what it must keep (an open notebook's last
/// edits): the window is destroyed, not unloaded, so the page's beforeunload save never ran (WR-829).
pub struct CloseGate {
    state: Mutex<Gate>,
    ready: Condvar,
}

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
enum Gate {
    Open,
    Waiting,
    Ready,
}

/// What a close request does.
#[derive(PartialEq, Eq, Debug)]
pub enum OnClose {
    /// Ask the page to save, then wait for it.
    AskPage,
    /// A close is already waiting on the page: this one does nothing more.
    AlreadyWaiting,
}

impl CloseGate {
    pub const fn new() -> CloseGate {
        CloseGate { state: Mutex::new(Gate::Open), ready: Condvar::new() }
    }

    /// The window was asked to close (X, Alt+F4, WM_CLOSE).
    pub fn requested(&self) -> OnClose {
        let mut state = self.state.lock().unwrap();
        if *state == Gate::Waiting {
            return OnClose::AlreadyWaiting;
        }
        *state = Gate::Waiting;
        OnClose::AskPage
    }

    /// The page has saved (or had nothing to save).
    pub fn page_ready(&self) {
        let mut state = self.state.lock().unwrap();
        if *state == Gate::Waiting {
            *state = Gate::Ready;
            self.ready.notify_all();
        }
    }

    /// Waits for the page, at most `limit`. True when the page said it was ready in time. Either way
    /// the window closes next, and the gate opens again.
    pub fn wait(&self, limit: Duration) -> bool {
        let state = self.state.lock().unwrap();
        let (mut state, _) = self.ready.wait_timeout_while(state, limit, |s| *s == Gate::Waiting).unwrap();
        let saved = *state == Gate::Ready;
        *state = Gate::Open;
        saved
    }
}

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
pub fn wait_for<T>(rx: &Receiver<Result<T, String>>, limit: Duration, what: &str) -> Result<T, NoAnswer> {
    match rx.recv_timeout(limit) {
        Ok(answer) => answer.map_err(NoAnswer::Failed),
        Err(RecvTimeoutError::Timeout) => Err(NoAnswer::Late(format!(
            "{what} didn't start within {} seconds. Close KratosForge, wait a minute, then open it again. \
             If it happens again, restart Windows.",
            limit.as_secs()
        ))),
        Err(RecvTimeoutError::Disconnected) => Err(NoAnswer::Failed(format!("{what} stopped before it started."))),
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
        assert_eq!(wait_for(&rx, Duration::from_millis(50), "The Fabric view"), Err(NoAnswer::Failed("refused".into())));

        let started = std::time::Instant::now();
        let Err(NoAnswer::Late(late)) = wait_for(&rx, Duration::from_millis(100), "The Fabric view") else { panic!("not late") };
        assert!(started.elapsed() < Duration::from_secs(5), "a silent WebView2 doesn't hold the caller");
        assert!(late.starts_with("The Fabric view didn't start within 0 seconds."), "{late}");

        drop(tx);
        assert_eq!(wait_for(&rx, Duration::from_secs(5), "The Fabric view"),
                   Err(NoAnswer::Failed("The Fabric view stopped before it started.".into())));
    }

    #[test]
    fn a_held_back_view_starts_only_when_the_person_asks_and_then_stays_allowed() {
        let held = AtomicBool::new(true);
        assert_eq!(may_start(&held, false), Err(HELD_BACK), "the reopened page doesn't start it by itself");
        assert_eq!(may_start(&held, false), Err(HELD_BACK), "however often it asks");
        assert_eq!(may_start(&held, true), Ok(()), "Open Fabric here starts it");
        assert!(!held.load(Ordering::SeqCst));
        assert_eq!(may_start(&held, false), Ok(()), "and lifts the hold for the rest of the run");
        let clean = AtomicBool::new(false);
        assert_eq!(may_start(&clean, false), Ok(()), "after a clean end, it starts as usual");
        assert_eq!(may_start(&clean, true), Ok(()));
    }

    #[test]
    fn the_main_window_waits_for_its_page_once_and_no_longer_than_the_limit() {
        let gate = std::sync::Arc::new(CloseGate::new());
        // The page answers: the wait ends as soon as it does.
        assert_eq!(gate.requested(), OnClose::AskPage);
        assert_eq!(gate.requested(), OnClose::AlreadyWaiting, "a second X while it saves changes nothing");
        let page = gate.clone();
        let answer = std::thread::spawn(move || {
            std::thread::sleep(Duration::from_millis(50));
            page.page_ready();
        });
        let started = std::time::Instant::now();
        assert!(gate.wait(Duration::from_secs(20)));
        assert!(started.elapsed() < Duration::from_secs(10), "it doesn't wait out the limit once the page is ready");
        answer.join().unwrap();

        // The page never answers: the window closes at the limit anyway.
        assert_eq!(gate.requested(), OnClose::AskPage, "after a close, a new request asks again");
        let started = std::time::Instant::now();
        assert!(!gate.wait(Duration::from_millis(100)));
        assert!(started.elapsed() >= Duration::from_millis(100));

        // A ready that comes with no close waiting is ignored.
        gate.page_ready();
        assert_eq!(gate.requested(), OnClose::AskPage);
        assert!(!gate.wait(Duration::from_millis(10)), "an old ready doesn't count for a new close");
    }

    #[test]
    fn the_wait_for_the_page_is_short() {
        assert!((2..=10).contains(&SAVE_BEFORE_CLOSE.as_secs()));
    }

    #[test]
    fn the_time_limit_is_long_enough_for_a_slow_pc_and_short_enough_to_notice() {
        assert!((10..=60).contains(&START_LIMIT.as_secs()));
    }
}
