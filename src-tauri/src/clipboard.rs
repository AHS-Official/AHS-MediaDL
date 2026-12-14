use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Arc;
use std::time::Duration;
use tauri::{AppHandle, Emitter};

pub fn is_media_url(url: &str) -> bool {
    let lower = url.trim().to_lowercase();
    if !lower.starts_with("http://") && !lower.starts_with("https://") {
        return false;
    }

    let domains = [
        "youtube.com", "youtu.be",
        "soundcloud.com",
        "tiktok.com",
        "facebook.com", "fb.watch",
        "instagram.com",
        "twitter.com", "x.com",
        "vimeo.com",
        "dailymotion.com",
        "twitch.tv",
        "reddit.com",
        "bilibili.com",
        "vk.com",
        "pinterest.com",
    ];

    domains.iter().any(|&d| lower.contains(d))
}

pub fn start_clipboard_monitor(app: AppHandle, enabled: Arc<AtomicBool>) {
    std::thread::spawn(move || {
        let mut last_clipboard_text = String::new();
        let mut clipboard = arboard::Clipboard::new().ok();

        loop {
            std::thread::sleep(Duration::from_millis(1500));

            if !enabled.load(Ordering::Relaxed) {
                continue;
            }

            if let Some(cb) = clipboard.as_mut() {
                if let Ok(text) = cb.get_text() {
                    let trimmed = text.trim().to_string();
                    if !trimmed.is_empty() && trimmed != last_clipboard_text {
                        last_clipboard_text = trimmed.clone();
                        if is_media_url(&trimmed) {
                            let _ = app.emit("clipboard-url-detected", trimmed);
                        }
                    }
                }
            } else {
                clipboard = arboard::Clipboard::new().ok();
            }
        }
    });
}
