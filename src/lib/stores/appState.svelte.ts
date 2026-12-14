import { invoke } from '@tauri-apps/api/core';
import { listen } from '@tauri-apps/api/event';
import type {
  ActiveDownloadTask,
  AppSettings,
  DownloadProgressPayload,
  HistoryRecord,
  MediaInspection,
  StartDownloadPayload,
  ToolStatus,
} from '$lib/types';
import { translations, type Language } from '$lib/locales/i18n';

export class AppState {
  currentTab = $state<'search' | 'inspect' | 'downloads' | 'history' | 'settings'>('search');
  
  settings = $state<AppSettings>({
    last_save_dir: '',
    language: 'ar',
    notifications: true,
    theme: 'dark',
    accent_theme: 'orange',
    concurrent_downloads: 3,
    speed_limit_type: 'unlimited',
    speed_limit_value: 1024,
    video_container: 'mp4',
    audio_container: 'mp3',
    embed_subtitles: true,
    primary_sub_lang: 'ar',
    secondary_sub_lang: 'en',
    clipboard_monitor: true,
    run_in_background: true,
    cookies_type: 'none',
    custom_cookies_path: '',
    first_launch: true,
    remember_quality_choice: false,
    preferred_video_height: 1080,
    preferred_audio_container: 'mp3',
    mix_playlist_limit_type: '25',
    mix_playlist_limit_value: 25,
  });

  activeTasks = $state<ActiveDownloadTask[]>([]);
  historyList = $state<HistoryRecord[]>([]);
  toolStatus = $state<ToolStatus>({ ytdlp_installed: false, ffmpeg_installed: false });
  speedHistory = $state<number[]>(new Array(40).fill(0));
  
  // Modals and Inline Inspection state
  inspectModal = $state<MediaInspection | null>(null);
  playlistModal = $state<MediaInspection | null>(null);
  inlineInspection = $state<MediaInspection | null>(null);
  inspectInputUrl = $state<string>('');
  inspectLoading = $state<boolean>(false);
  clipboardToastUrl = $state<string | null>(null);
  dualUrlModalUrl = $state<string | null>(null);
  showOnboarding = $state<boolean>(false);

  // Derived language getter
  get lang(): Language {
    return this.settings.language === 'en' ? 'en' : 'ar';
  }

  get t() {
    return translations[this.lang];
  }

  get isRtl(): boolean {
    return this.lang === 'ar';
  }

  get accentColorHex(): string {
    switch (this.settings.accent_theme) {
      case 'blue': return '#3b82f6';
      case 'emerald': return '#10b981';
      case 'purple': return '#a855f7';
      case 'rose': return '#f43f5e';
      default: return '#f97316'; // orange
    }
  }

  async init() {
    try {
      const s = await invoke<AppSettings>('get_settings');
      this.settings = s;
      if (s.first_launch) {
        this.showOnboarding = true;
      }
      this.applyTheme();
    } catch (e) {
      console.error('Failed to load settings:', e);
    }

    try {
      this.toolStatus = await invoke<ToolStatus>('check_tools_status');
    } catch (e) {
      console.error('Failed to check tools:', e);
    }

    await this.fetchHistory();
    this.setupListeners();
    this.setupSpeedChartTimer();
  }

  applyTheme() {
    const isDark = this.settings.theme === 'dark' || (this.settings.theme === 'auto' && window.matchMedia('(prefers-color-scheme: dark)').matches);
    if (isDark) {
      document.documentElement.classList.add('dark');
    } else {
      document.documentElement.classList.remove('dark');
    }
  }

  async updateSettings(newSettings: AppSettings): Promise<boolean> {
    const concurrencyChanged = this.settings.concurrent_downloads !== newSettings.concurrent_downloads;
    try {
      await invoke('save_settings', { settings: newSettings });
    } catch (e) {
      console.error('Failed to save settings:', e);
      return false;
    }

    // Publish the new state only after persistence succeeds. A runtime
    // concurrency update is separate: its failure must not roll back settings
    // that have already been safely written to disk.
    this.settings = newSettings;
    this.applyTheme();

    if (concurrencyChanged) {
      try {
        await invoke('set_concurrency_limit', { limit: newSettings.concurrent_downloads });
      } catch (e) {
        console.error('Failed to apply concurrency setting:', e);
      }
    }

    return true;
  }

  async fetchHistory() {
    try {
      this.historyList = await invoke<HistoryRecord[]>('get_history_items');
    } catch (e) {
      console.error('Failed to fetch history:', e);
    }
  }

  async deleteHistory(id: number) {
    try {
      await invoke('delete_history_item', { id });
      this.historyList = this.historyList.filter(h => h.id !== id);
    } catch (e) {
      console.error('Failed to delete history item:', e);
    }
  }

  async clearHistory() {
    try {
      await invoke('clear_history_items');
      this.historyList = [];
    } catch (e) {
      console.error('Failed to clear history:', e);
    }
  }

  async openFile(path: string) {
    try {
      await invoke('open_file', { path });
    } catch (e) {
      console.error('Failed to open file:', e);
    }
  }

  async openFolder(path: string) {
    try {
      await invoke('open_folder', { path });
    } catch (e) {
      console.error('Failed to open folder:', e);
    }
  }

  isDualPlaylistVideoUrl(url: string): boolean {
    const trimmed = url.trim().toLowerCase();
    return (trimmed.includes('watch?v=') || trimmed.includes('youtu.be/')) && trimmed.includes('list=');
  }

  requestInspect(url: string, forceType?: 'video' | 'playlist') {
    const trimmed = url.trim();
    if (!trimmed) return;

    if (!forceType && this.isDualPlaylistVideoUrl(trimmed)) {
      this.dualUrlModalUrl = trimmed;
      this.currentTab = 'inspect';
      return;
    }

    let finalUrl = trimmed;
    if (forceType === 'video') {
      try {
        const u = new URL(trimmed);
        u.searchParams.delete('list');
        u.searchParams.delete('start_radio');
        u.searchParams.delete('index');
        u.searchParams.delete('pp');
        finalUrl = u.toString();
      } catch {
        finalUrl = trimmed.replace(/([?&])list=[^&]+(&|$)/, '$1').replace(/[?&]$/, '');
      }
    } else if (forceType === 'playlist') {
      try {
        const u = new URL(trimmed);
        const listId = u.searchParams.get('list');
        if (listId && (listId.startsWith('PL') || listId.startsWith('OL') || listId.startsWith('UL') || listId.startsWith('UU'))) {
          finalUrl = `https://www.youtube.com/playlist?list=${listId}`;
        }
      } catch {
        // Keep original
      }
    }

    this.inspectUrl(finalUrl);
  }

  async inspectUrl(url: string) {
    const cleanUrl = url.trim();
    if (!cleanUrl) return;

    this.inspectLoading = true;
    this.inspectInputUrl = cleanUrl;
    this.currentTab = 'inspect';
    try {
      const data = await invoke<MediaInspection>('inspect_media_url', { url: cleanUrl });
      this.inlineInspection = data;
    } catch (e: any) {
      alert(`خطأ أثناء فحص الرابط: ${e}`);
    } finally {
      this.inspectLoading = false;
    }
  }

  clearInspection() {
    this.inlineInspection = null;
    this.inspectInputUrl = '';
  }

  async startDownload(payload: StartDownloadPayload) {
    const existingIndex = this.activeTasks.findIndex(t => t.id === payload.id);
    const newTask: ActiveDownloadTask = {
      id: payload.id,
      url: payload.url,
      title: payload.title,
      thumbnail: payload.thumbnail,
      percent: 0,
      speed: '0 KB/s',
      eta: '00:00',
      downloadedBytes: 0,
      totalBytes: 0,
      status: 'waiting',
      statusCode: 'waiting',
      savePath: payload.save_path,
      isAudio: payload.is_audio_only,
      formatCode: payload.format_code,
      container: payload.container,
      subLang: payload.sub_lang,
    };

    if (existingIndex >= 0) {
      this.activeTasks[existingIndex] = newTask;
    } else {
      this.activeTasks.push(newTask);
    }

    try {
      await invoke('start_download_task', { payload });
    } catch (e: any) {
      const task = this.activeTasks.find(t => t.id === payload.id);
      if (task) {
        task.status = 'error';
        task.statusCode = 'error';
        task.errorCode = 'download_failed';
        task.error = String(e);
      }
    }
  }

  async pauseDownload(id: string) {
    try {
      await invoke('pause_download_task', { id });
      const task = this.activeTasks.find(t => t.id === id);
      if (task) task.status = 'paused';
    } catch (e) {
      console.error('Failed to pause task:', e);
    }
  }

  async resumeDownload(id: string) {
    try {
      await invoke('resume_download_task', { id });
    } catch (e) {
      console.error('Failed to resume task:', e);
    }
  }

  async retryDownload(task: ActiveDownloadTask) {
    task.status = 'waiting';
    task.statusCode = 'waiting';
    task.percent = 0;
    task.error = undefined;
    task.errorCode = undefined;
    const payload: StartDownloadPayload = {
      id: task.id,
      url: task.url,
      title: task.title,
      thumbnail: task.thumbnail,
      format_code: task.formatCode || 'bestvideo+bestaudio/best',
      is_audio_only: task.isAudio,
      container: task.container || 'mp4',
      save_path: task.savePath,
      sub_lang: task.subLang,
      embed_subtitles: !!task.subLang,
      speed_limit: this.settings.speed_limit_type === 'custom' ? this.settings.speed_limit_value : undefined,
    };
    try {
      await invoke('retry_download_task', { payload });
    } catch (e) {
      task.status = 'error';
      task.statusCode = 'error';
      task.errorCode = 'download_failed';
      task.error = String(e);
      console.error('Failed to retry task:', e);
    }
  }

  async cancelDownload(id: string) {
    try {
      await invoke('cancel_download_task', { id });
      this.activeTasks = this.activeTasks.filter(t => t.id !== id);
    } catch (e) {
      console.error('Failed to cancel task:', e);
    }
  }

  async pauseAll() {
    try {
      await invoke('pause_all_tasks');
    } catch (e) {
      console.error('Failed to pause all:', e);
    }
  }

  async resumeAll() {
    try {
      await invoke('resume_all_tasks');
    } catch (e) {
      console.error('Failed to resume all:', e);
    }
  }

  async cancelAll() {
    try {
      await invoke('cancel_all_tasks');
      this.activeTasks = [];
    } catch (e) {
      console.error('Failed to cancel all:', e);
    }
  }

  clearCompletedDownloads() {
    this.activeTasks = this.activeTasks.filter(t => t.status === 'downloading' || t.status === 'processing' || t.status === 'waiting' || t.status === 'paused');
  }

  private setupListeners() {
    listen<DownloadProgressPayload>('download-progress', (event) => {
      const p = event.payload;
      const task = this.activeTasks.find(t => t.id === p.id);
      if (task) {
        task.percent = p.percent;
        task.speed = p.speed_str;
        task.eta = p.eta_str;
        task.downloadedBytes = p.downloaded_bytes;
        task.totalBytes = p.total_bytes;
        task.status = p.status;
        task.statusCode = p.status_code || p.status;
        task.error = p.error_msg;
        task.errorCode = p.error_code || undefined;
        if (p.sub_status) {
          task.subStatus = p.sub_status as 'downloaded' | 'failed' | 'none';
        }
        if (p.sub_lang) {
          task.subLang = p.sub_lang;
        }

        if (p.status === 'completed') {
          if (p.final_path) {
            task.savePath = p.final_path;
          }
          this.fetchHistory();
        }
      }
    });

    listen<string>('clipboard-url-detected', (event) => {
      if (this.settings.clipboard_monitor) {
        this.clipboardToastUrl = event.payload;
      }
    });
  }

  private setupSpeedChartTimer() {
    setInterval(() => {
      let currentTotalBytesPerSec = 0;
      for (const task of this.activeTasks) {
        if (task.status === 'downloading') {
          const speedStr = task.speed.toLowerCase();
          if (speedStr.includes('mib/s') || speedStr.includes('mb/s')) {
            const val = parseFloat(speedStr);
            if (!isNaN(val)) currentTotalBytesPerSec += val * 1024 * 1024;
          } else if (speedStr.includes('kib/s') || speedStr.includes('kb/s')) {
            const val = parseFloat(speedStr);
            if (!isNaN(val)) currentTotalBytesPerSec += val * 1024;
          }
        }
      }

      const next = [...this.speedHistory.slice(1), currentTotalBytesPerSec];
      this.speedHistory = next;
    }, 1000);
  }
}

export const appState = new AppState();
