mod models;
pub mod process;
mod binaries;
mod database;
mod settings;
mod downloader;
mod inspect;
mod search;
mod clipboard;
mod commands;
pub mod error;

use std::sync::Arc;
use tauri::{
    menu::{Menu, MenuItem},
    tray::TrayIconBuilder,
    Manager,
};
use tauri_plugin_dialog::{DialogExt, MessageDialogButtons, MessageDialogKind};

use crate::commands::*;
use crate::database::DatabaseManager;
use crate::downloader::DownloadManager;
use crate::settings::SettingsManager;

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() -> crate::error::AppResult<()> {
    let db = Arc::new(DatabaseManager::new()?);
    let settings_mgr = Arc::new(SettingsManager::new()?);
    let settings_warning = settings_mgr.load_warning();
    let initial_concurrency = settings_mgr.get().concurrent_downloads as usize;
    let download_mgr = Arc::new(DownloadManager::new(db.clone(), settings_mgr.clone(), initial_concurrency));
    let clip_enabled = Arc::new(std::sync::atomic::AtomicBool::new(settings_mgr.get().clipboard_monitor));

    tauri::Builder::default()
        .plugin(tauri_plugin_opener::init())
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_notification::init())
        .plugin(tauri_plugin_clipboard_manager::init())
        .plugin(tauri_plugin_single_instance::init(|app, _args, _cwd| {
            if let Some(window) = app.get_webview_window("main") {
                let _ = window.show();
                let _ = window.unminimize();
                let _ = window.set_focus();
            }
        }))
        .manage(db)
        .manage(settings_mgr)
        .manage(download_mgr)
        .manage(clip_enabled.clone())
        .on_window_event(|window, event| {
            if let tauri::WindowEvent::CloseRequested { api, .. } = event {
                api.prevent_close();
                let app = window.app_handle().clone();
                let download_mgr: Arc<DownloadManager> = (*app.state::<Arc<DownloadManager>>()).clone();
                let settings_mgr: Arc<SettingsManager> = (*app.state::<Arc<SettingsManager>>()).clone();

                let has_active = download_mgr.active_count() > 0;
                let run_in_bg = settings_mgr.get().run_in_background;

                if has_active {
                    let app_clone = app.clone();
                    let mgr_clone = download_mgr.clone();
                    let msg = "هناك مهام تحميل جارية حالياً!\n\nهل ترغب في إلغاء كافة التحميلات وإغلاق التطبيق نهائياً؟\n\n- اضغط (نعم / Yes) لإيقاف كافة العمليات فوراً وإغلاق التطبيق.\n- اضغط (لا / No) للعودة إلى التطبيق ومتابعة التحميل.";

                    window.dialog()
                        .message(msg)
                        .title("تحذير: توجد تنزيلات جارية - AHS-MediaDL")
                        .kind(MessageDialogKind::Warning)
                        .buttons(MessageDialogButtons::YesNo)
                        .show(move |confirmed| {
                            if confirmed {
                                mgr_clone.cancel_all(&app_clone);
                                app_clone.exit(0);
                            }
                        });
                } else if run_in_bg {
                    let _ = window.hide();
                } else {
                    app.exit(0);
                }
            }
        })
        .setup(move |app| {
            if let Some(warning) = settings_warning.as_deref() {
                app.dialog()
                    .message(warning)
                    .title("تنبيه الإعدادات / Settings warning")
                    .kind(MessageDialogKind::Warning)
                    .buttons(MessageDialogButtons::Ok)
                    .show(|_| {});
            }

            // Setup System Tray
            let show_i = MenuItem::with_id(app, "show", "إظهار التطبيق / Show", true, None::<&str>)?;
            let quit_i = MenuItem::with_id(app, "quit", "إغلاق / Exit", true, None::<&str>)?;
            let menu = Menu::with_items(app, &[&show_i, &quit_i])?;

            if let Some(icon) = app.default_window_icon() {
                let _ = TrayIconBuilder::new()
                    .icon(icon.clone())
                    .menu(&menu)
                    .on_menu_event(|app, event| match event.id.as_ref() {
                        "show" => {
                            if let Some(w) = app.get_webview_window("main") {
                                let _ = w.show();
                                let _ = w.unminimize();
                                let _ = w.set_focus();
                            }
                        }
                        "quit" => {
                            let download_mgr = app.state::<Arc<DownloadManager>>();
                            download_mgr.cancel_all(app);
                            app.exit(0);
                        }
                        _ => {}
                    })
                    .on_tray_icon_event(|tray, event| {
                        if let tauri::tray::TrayIconEvent::Click { .. } = event {
                            let app = tray.app_handle();
                            if let Some(w) = app.get_webview_window("main") {
                                let _ = w.show();
                                let _ = w.unminimize();
                                let _ = w.set_focus();
                            }
                        }
                    })
                    .build(app);
            }

            clipboard::start_clipboard_monitor(app.handle().clone(), clip_enabled);

            Ok(())
        })
        .invoke_handler(tauri::generate_handler![
            get_settings,
            save_settings,
            inspect_media_url,
            search_youtube_media,
            start_download_task,
            cancel_download_task,
            pause_download_task,
            resume_download_task,
            retry_download_task,
            pause_all_tasks,
            resume_all_tasks,
            cancel_all_tasks,
            set_concurrency_limit,
            get_history_items,
            delete_history_item,
            clear_history_items,
            check_tools_status,
            update_ytdlp_tool,
            update_ffmpeg_tool,
            open_folder,
            open_file,
            check_media_url
        ])
        .run(tauri::generate_context!())
        .map_err(|error| crate::error::AppError::Custom(format!("تعذر تشغيل التطبيق: {error}")))?;

    Ok(())
}
