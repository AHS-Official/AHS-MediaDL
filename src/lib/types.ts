export interface VideoFormat {
  format_id: string;
  ext: string;
  resolution?: string;
  height?: number;
  width?: number;
  fps?: number;
  vcodec?: string;
  acodec?: string;
  filesize?: number;
  filesize_approx?: number;
  note?: string;
  is_audio_only: boolean;
  is_video_only: boolean;
}

export interface SubtitleTrack {
  lang: string;
  name?: string;
  ext?: string;
  is_auto: boolean;
  is_original: boolean;
}

export interface PlaylistEntry {
  id: string;
  title: string;
  url: string;
  duration?: number;
  duration_string?: string;
  thumbnail?: string;
}

export interface MediaInspection {
  is_playlist: boolean;
  id: string;
  title: string;
  url: string;
  channel?: string;
  duration?: number;
  duration_string?: string;
  thumbnail?: string;
  description?: string;
  view_count?: number;
  upload_date?: string;
  language?: string;
  formats: VideoFormat[];
  subtitles: SubtitleTrack[];
  playlist_entries?: PlaylistEntry[];
}

export interface SearchResultItem {
  id: string;
  title: string;
  url: string;
  channel?: string;
  duration?: string;
  thumbnail?: string;
}

export interface StartDownloadPayload {
  id: string;
  url: string;
  title: string;
  thumbnail?: string;
  format_code: string;
  is_audio_only: boolean;
  container: string;
  save_path: string;
  sub_lang?: string;
  embed_subtitles: boolean;
  speed_limit?: number; // in KB/s
  duration?: string;
}

export interface DownloadProgressPayload {
  id: string;
  percent: number;
  speed_str: string;
  eta_str: string;
  downloaded_bytes: number;
  total_bytes: number;
  status: 'downloading' | 'processing' | 'paused' | 'waiting' | 'completed' | 'error';
  status_code?: string | null;
  error_msg?: string;
  error_code?: string | null;
  final_path?: string;
  sub_status?: string;
  sub_lang?: string;
}

export interface HistoryRecord {
  id?: number;
  url: string;
  title: string;
  duration: string;
  size: string;
  media_type: string;
  date: string;
  thumb_path: string;
  save_path: string;
}

export interface AppSettings {
  last_save_dir: string;
  language: 'ar' | 'en' | 'system';
  notifications: boolean;
  theme: 'auto' | 'dark' | 'light';
  accent_theme: 'orange' | 'blue' | 'emerald' | 'purple' | 'rose';
  concurrent_downloads: number;
  speed_limit_type: 'unlimited' | 'custom';
  speed_limit_value: number;
  video_container: string;
  audio_container: string;
  embed_subtitles: boolean;
  primary_sub_lang: string;
  secondary_sub_lang: string;
  clipboard_monitor: boolean;
  run_in_background: boolean;
  cookies_type: string;
  custom_cookies_path: string;
  first_launch: boolean;
  remember_quality_choice: boolean;
  preferred_video_height: number;
  preferred_audio_container: string;
  mix_playlist_limit_type: '25' | '50' | '100' | '200' | '400' | 'custom';
  mix_playlist_limit_value: number;
}

export interface ActiveDownloadTask {
  id: string;
  url: string;
  title: string;
  thumbnail?: string;
  percent: number;
  speed: string;
  eta: string;
  downloadedBytes: number;
  totalBytes: number;
  status: 'downloading' | 'processing' | 'paused' | 'waiting' | 'completed' | 'error';
  statusCode?: string;
  savePath: string;
  error?: string;
  errorCode?: string;
  isAudio: boolean;
  formatCode?: string;
  container?: string;
  subLang?: string;
  subStatus?: 'downloaded' | 'failed' | 'none';
}

export interface ToolStatus {
  ytdlp_installed: boolean;
  ytdlp_version?: string;
  ffmpeg_installed: boolean;
  ffmpeg_version?: string;
}
