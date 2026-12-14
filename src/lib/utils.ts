import type { MediaInspection, VideoFormat, SubtitleTrack } from '$lib/types';

export function formatViews(views?: number, isAr: boolean = true): string {
  if (!views && views !== 0) return '';
  const v = Number(views);
  if (isNaN(v)) return '';

  if (isAr) {
    if (v >= 1_000_000_000) return `${(v / 1_000_000_000).toFixed(1)} مليار مشاهدة`;
    if (v >= 1_000_000) return `${(v / 1_000_000).toFixed(1)} مليون مشاهدة`;
    if (v >= 1_000) return `${(v / 1_000).toFixed(1)} ألف مشاهدة`;
    return `${v} مشاهدة`;
  } else {
    if (v >= 1_000_000_000) return `${(v / 1_000_000_000).toFixed(1)}B views`;
    if (v >= 1_000_000) return `${(v / 1_000_000).toFixed(1)}M views`;
    if (v >= 1_000) return `${(v / 1_000).toFixed(1)}K views`;
    return `${v} views`;
  }
}

export function getRelativeTime(uploadDateStr?: string, isAr: boolean = true): string {
  if (!uploadDateStr || uploadDateStr.length !== 8) return '';
  try {
    const year = parseInt(uploadDateStr.substring(0, 4), 10);
    const month = parseInt(uploadDateStr.substring(4, 6), 10) - 1;
    const day = parseInt(uploadDateStr.substring(6, 8), 10);
    const uploadDate = new Date(year, month, day);
    const now = new Date();
    const diffMs = now.getTime() - uploadDate.getTime();
    const days = Math.floor(diffMs / (1000 * 60 * 60 * 24));

    if (isAr) {
      if (days <= 0) return 'اليوم';
      if (days === 1) return 'قبل يوم';
      if (days === 2) return 'قبل يومين';
      if (days < 11) return `قبل ${days} أيام`;
      if (days < 14) return 'قبل أسبوع';
      if (days < 30) return `قبل ${Math.floor(days / 7)} أسابيع`;
      if (days < 60) return 'قبل شهر';
      if (days < 365) {
        const months = Math.floor(days / 30);
        if (months === 2) return 'قبل شهرين';
        if (months < 11) return `قبل ${months} أشهر`;
        return `قبل ${months} شهراً`;
      }
      const years = Math.floor(days / 365);
      if (years === 1) return 'قبل سنة';
      if (years === 2) return 'قبل سنتين';
      return `قبل ${years} سنوات`;
    } else {
      if (days <= 0) return 'today';
      if (days === 1) return 'yesterday';
      if (days < 7) return `${days} days ago`;
      if (days < 14) return '1 week ago';
      if (days < 30) return `${Math.floor(days / 7)} weeks ago`;
      if (days < 60) return '1 month ago';
      if (days < 365) return `${Math.floor(days / 30)} months ago`;
      const years = Math.floor(days / 365);
      if (years === 1) return '1 year ago';
      return `${years} years ago`;
    }
  } catch {
    return '';
  }
}

export function formatFileSize(bytes?: number): string {
  if (!bytes || bytes <= 0) return '';
  const units = ['B', 'KB', 'MB', 'GB', 'TB'];
  let size = bytes;
  let unitIndex = 0;
  while (size >= 1024 && unitIndex < units.length - 1) {
    size /= 1024;
    unitIndex++;
  }
  return `${size.toFixed(1)} ${units[unitIndex]}`;
}

export interface FormattedQualityOption {
  id: string;
  type: 'video' | 'audio';
  label: string;
  subLabel?: string;
  height?: number;
  container: string;
  formatCode: string;
  sizeStr?: string;
  rawBytes?: number;
  isAudioOnly: boolean;
}

export function extractQualityOptions(inspection: MediaInspection): {
  videoOptions: FormattedQualityOption[];
  audioOptions: FormattedQualityOption[];
} {
  const formats = inspection.formats || [];
  const duration = inspection.duration || 0;

  // Find best audio stream size to add to video streams
  let bestAudioSize = 0;
  const audioFormats = formats.filter(f => f.is_audio_only || (f.acodec && f.acodec !== 'none' && (!f.vcodec || f.vcodec === 'none')));
  for (const af of audioFormats) {
    const s = af.filesize || af.filesize_approx || 0;
    if (s > bestAudioSize) bestAudioSize = s;
  }
  if (bestAudioSize === 0 && duration > 0) {
    // Approx 160 kbps audio
    bestAudioSize = Math.floor(duration * 160 * 1024 / 8);
  }

  // Find max available video height
  let maxHeight = 0;
  for (const f of formats) {
    if (f.height && f.height > maxHeight) {
      maxHeight = f.height;
    }
  }

  // Predefined standard resolution targets
  const standardHeights = [
    { h: 2160, label: '4K Ultra' },
    { h: 1440, label: '2K QHD' },
    { h: 1080, label: '1080p FHD' },
    { h: 720, label: '720p HD' },
    { h: 480, label: '480p SD' },
    { h: 360, label: '360p' },
  ];

  const videoOptions: FormattedQualityOption[] = [];

  if (maxHeight === 0) {
    // When yt-dlp cannot report a height, do not invent selectable 4K/1080p
    // options. Expose one honest automatic option instead.
    videoOptions.push({
      id: 'v-best-available',
      type: 'video',
      label: 'best_available_quality',
      container: 'mp4',
      formatCode: 'bestvideo+bestaudio/best',
      isAudioOnly: false,
    });
  }

  for (const target of (maxHeight === 0 ? [] : standardHeights)) {
    // Only include resolutions that are at or below the max available height.
    // Do not advertise 1080p for a source whose best format is lower.
    if (maxHeight > 0 && target.h > maxHeight) {
      continue;
    }

    // Try finding matching format item to get exact or approximate filesize
    let matchingFmt: VideoFormat | undefined;
    for (const f of formats) {
      if (f.height === target.h) {
        if (!matchingFmt || (f.filesize || 0) > (matchingFmt.filesize || 0)) {
          matchingFmt = f;
        }
      }
    }

    let calculatedBytes = 0;
    if (matchingFmt) {
      const vSize = matchingFmt.filesize || matchingFmt.filesize_approx || 0;
      calculatedBytes = matchingFmt.is_video_only ? (vSize + bestAudioSize) : vSize;
    }

    // Fallback bitrate estimate if yt-dlp did not report direct filesize
    if (calculatedBytes === 0 && duration > 0) {
      let approxBitrateKbps = 1000;
      if (target.h >= 2160) approxBitrateKbps = 18000;
      else if (target.h >= 1440) approxBitrateKbps = 9000;
      else if (target.h >= 1080) approxBitrateKbps = 4500;
      else if (target.h >= 720) approxBitrateKbps = 2500;
      else if (target.h >= 480) approxBitrateKbps = 1200;
      else approxBitrateKbps = 700;

      calculatedBytes = Math.floor((approxBitrateKbps * 1024 / 8) * duration);
    }

    videoOptions.push({
      id: `v-${target.h}`,
      type: 'video',
      label: target.label,
      subLabel: `${target.h}p`,
      height: target.h,
      container: 'mp4',
      formatCode: `bestvideo[height<=${target.h}]+bestaudio/best[height<=${target.h}]/best`,
      sizeStr: calculatedBytes > 0 ? formatFileSize(calculatedBytes) : undefined,
      rawBytes: calculatedBytes,
      isAudioOnly: false,
    });
  }

  // Audio options
  const audioList = [
    { format: 'mp3', label: 'MP3 Audio', subLabel: '320 kbps (High)' },
    { format: 'm4a', label: 'M4A Audio', subLabel: 'AAC Original' },
    { format: 'wav', label: 'WAV Audio', subLabel: 'Lossless Uncompressed' },
    { format: 'opus', label: 'OPUS Audio', subLabel: 'High Efficiency' },
  ];

  const audioOptions: FormattedQualityOption[] = [];
  for (const a of audioList) {
    let aBytes = bestAudioSize;
    if (a.format === 'wav') {
      aBytes = Math.floor(duration * 1411 * 1024 / 8); // 1411 kbps for CD quality
    }
    audioOptions.push({
      id: `a-${a.format}`,
      type: 'audio',
      label: a.label,
      subLabel: a.subLabel,
      container: a.format,
      formatCode: 'bestaudio/best',
      sizeStr: aBytes > 0 ? formatFileSize(aBytes) : undefined,
      rawBytes: aBytes,
      isAudioOnly: true,
    });
  }

  return { videoOptions, audioOptions };
}

const ARABIC_LANG_NAMES: Record<string, string> = {
  ar: 'العربية',
  en: 'الإنجليزية',
  fr: 'الفرنسية',
  es: 'الإسبانية',
  de: 'الألمانية',
  ru: 'الروسية',
  zh: 'الصينية',
  ja: 'اليابانية',
  ko: 'الكورية',
  it: 'الإيطالية',
  pt: 'البرتغالية',
  tr: 'التركية',
  hi: 'الهندية',
  fa: 'الفارسية',
  ur: 'الأردية',
  nl: 'الهولندية',
  pl: 'البولندية',
  sv: 'السويدية',
  id: 'الإندونيسية',
  uk: 'الأوكرانية',
  ro: 'الرومانية',
  el: 'اليونانية',
  he: 'العبرية',
  th: 'التايلاندية',
  vi: 'الفيتنامية',
  cs: 'التشيكية',
  hu: 'المجرية',
  da: 'الدانماركية',
  fi: 'الفنلندية',
  no: 'النرويجية',
  ms: 'الملايو',
  bn: 'البنغالية',
};

const ENGLISH_LANG_NAMES: Record<string, string> = {
  ar: 'Arabic',
  en: 'English',
  fr: 'French',
  es: 'Spanish',
  de: 'German',
  ru: 'Russian',
  zh: 'Chinese',
  ja: 'Japanese',
  ko: 'Korean',
  it: 'Italian',
  pt: 'Portuguese',
  tr: 'Turkish',
  hi: 'Hindi',
  fa: 'Persian',
  ur: 'Urdu',
  nl: 'Dutch',
  pl: 'Polish',
  sv: 'Swedish',
  id: 'Indonesian',
  uk: 'Ukrainian',
  ro: 'Romanian',
  el: 'Greek',
  he: 'Hebrew',
  th: 'Thai',
  vi: 'Vietnamese',
  cs: 'Czech',
  hu: 'Hungarian',
  da: 'Danish',
  fi: 'Finnish',
  no: 'Norwegian',
  ms: 'Malay',
  bn: 'Bengali',
};

export function getLanguageName(code: string, isAr: boolean = true): string {
  if (!code) return '';
  const baseCode = code.split('-')[0].toLowerCase();
  if (isAr) {
    return ARABIC_LANG_NAMES[baseCode] || ENGLISH_LANG_NAMES[baseCode] || baseCode.toUpperCase();
  }
  return ENGLISH_LANG_NAMES[baseCode] || baseCode.toUpperCase();
}

export interface ProcessedSubtitleTrack {
  lang: string;
  label: string;
  track: SubtitleTrack;
  isOriginal: boolean;
  isAuto: boolean;
  group: 'manual' | 'auto';
}

export function sortAndPrioritizeSubtitles(
  subtitles: SubtitleTrack[] = [],
  primaryLang: string = 'ar',
  secondaryLang: string = 'en',
  videoLang?: string,
  isAr: boolean = true
): {
  sortedList: ProcessedSubtitleTrack[];
  recommendedTrack?: ProcessedSubtitleTrack;
} {
  if (!subtitles || subtitles.length === 0) {
    return { sortedList: [], recommendedTrack: undefined };
  }

  // Filter out chat streams
  const filtered = subtitles.filter(s => {
    const l = (s.lang || '').toLowerCase();
    return !l.includes('live_chat') && !l.includes('chat');
  });

  if (filtered.length === 0) {
    return { sortedList: [], recommendedTrack: undefined };
  }

  const pCode = (primaryLang || 'ar').split('-')[0].toLowerCase();
  const sCode = (secondaryLang || 'en').split('-')[0].toLowerCase();
  const vCode = videoLang ? videoLang.split('-')[0].toLowerCase() : undefined;

  function isOriginal(track: SubtitleTrack): boolean {
    if (track.is_original) return true;
    const l = track.lang.toLowerCase();
    if (l.includes('-orig') || l.includes('-original')) return true;
    if (vCode && l.split('-')[0] === vCode) return true;
    return false;
  }

  function getScore(track: SubtitleTrack, orig: boolean): number {
    const base = track.lang.split('-')[0].toLowerCase();
    if (!track.is_auto) {
      if (base === pCode) return 100;
      if (base === sCode) return 90;
      return 70; // Other manual subtitles
    } else {
      if (orig) return 80; // Original automatic speech subtitle!
      if (base === pCode) return 60;
      if (base === sCode) return 50;
      return 10;
    }
  }

  const processedList: ProcessedSubtitleTrack[] = filtered.map(track => {
    const orig = isOriginal(track);
    const langName = getLanguageName(track.lang, isAr);
    let label = '';
    if (isAr) {
      if (track.is_auto) {
        label = orig ? `🌐 ${langName} (تلقائية - أصلية)` : `🌐 ${langName} (تلقائية)`;
      } else {
        label = orig ? `🌐 ${langName} (يدوية - أصلية)` : `🌐 ${langName} (يدوية)`;
      }
    } else {
      if (track.is_auto) {
        label = orig ? `🌐 ${langName} (original - auto)` : `🌐 ${langName} (auto)`;
      } else {
        label = orig ? `🌐 ${langName} (original - manual)` : `🌐 ${langName} (manual)`;
      }
    }

    return {
      lang: track.lang,
      label,
      track,
      isOriginal: orig,
      isAuto: track.is_auto,
      group: track.is_auto ? 'auto' : 'manual'
    };
  });

  processedList.sort((a, b) => {
    const scoreA = getScore(a.track, a.isOriginal);
    const scoreB = getScore(b.track, b.isOriginal);
    if (scoreA !== scoreB) {
      return scoreB - scoreA; // descending
    }
    return a.label.localeCompare(b.label);
  });

  return {
    sortedList: processedList,
    recommendedTrack: processedList.length > 0 ? processedList[0] : undefined
  };
}

