<script lang="ts">
  import { appState } from '$lib/stores/appState.svelte';
  import type { ActiveDownloadTask } from '$lib/types';
  import { 
    X, 
    FolderOpen, 
    Play, 
    CheckCircle2, 
    AlertCircle, 
    Music, 
    Video,
    Pause,
    RotateCcw,
    Clock,
    Subtitles
  } from '@lucide/svelte';
  import { getLanguageName } from '$lib/utils';

  let { task } = $props<{ task: ActiveDownloadTask }>();

  function getStatusDetail(): string | null {
    switch (task.statusCode) {
      case 'connecting': return appState.t.dl_stage_connecting;
      case 'merging': return appState.t.dl_stage_merging;
      case 'extracting_audio': return appState.t.dl_stage_extracting_audio;
      case 'retrying': return appState.t.dl_stage_retrying;
      case 'subtitle_fallback': return appState.t.dl_stage_subtitle_fallback;
      default: return null;
    }
  }

  function getErrorMessage(): string {
    switch (task.errorCode) {
      case 'missing_final_file': return appState.t.error_missing_final_file;
      case 'subtitle_fallback_failed': return `${appState.t.error_subtitle_fallback_failed} ${task.error || ''}`.trim();
      case 'queue_start_failed': return `${appState.t.error_queue_start_failed} ${task.error || ''}`.trim();
      case 'download_failed':
        return task.error && task.error !== 'فشل التحميل'
          ? `${appState.t.error_download_failed} ${task.error}`
          : appState.t.error_download_failed;
      default: return task.error || appState.t.error_download_failed;
    }
  }

  function formatBytes(bytes: number): string {
    if (!bytes || bytes === 0) return '0 MB';
    const mb = bytes / (1024 * 1024);
    if (mb < 1024) return `${mb.toFixed(1)} MB`;
    return `${(mb / 1024).toFixed(2)} GB`;
  }
</script>

<div class="bg-white dark:bg-slate-900/90 border border-slate-200 dark:border-slate-800 hover:border-slate-300 dark:hover:border-slate-700/80 rounded-2xl p-4 transition-all shadow-sm flex flex-col gap-3">
  <div class="flex items-start justify-between gap-3">
    <!-- Thumbnail & Media Type -->
    <div class="relative w-28 h-18 rounded-xl overflow-hidden bg-slate-100 dark:bg-slate-950 shrink-0 border border-slate-200 dark:border-slate-800/80">
      {#if task.thumbnail}
        <img src={task.thumbnail} alt={task.title} class="w-full h-full object-cover" />
      {:else}
        <div class="w-full h-full flex items-center justify-center text-slate-400 dark:text-slate-600">
          {#if task.isAudio}
            <Music class="w-8 h-8 text-slate-400 dark:text-slate-500" />
          {:else}
            <Video class="w-8 h-8 text-slate-400 dark:text-slate-500" />
          {/if}
        </div>
      {/if}

      <div class="absolute bottom-1 right-1 px-1.5 py-0.5 rounded text-[10px] font-bold bg-black/80 text-white">
        {task.isAudio ? appState.t.mode_music : appState.t.mode_video}
      </div>
    </div>

    <!-- Title and Metadata -->
    <div class="flex-1 min-w-0">
      <h3 class="text-sm font-semibold text-slate-900 dark:text-white truncate" title={task.title}>
        {task.title}
      </h3>
      
      <!-- Status Badge -->
      <div class="flex items-center gap-2 mt-1">
        {#if task.status === 'downloading'}
          <span class="inline-flex items-center gap-1 text-xs text-orange-500 font-medium">
            <span class="w-1.5 h-1.5 rounded-full bg-orange-500 animate-ping"></span>
            {appState.t.dl_status_downloading} ({task.percent.toFixed(1)}%)
          </span>
        {:else if task.status === 'waiting'}
          <span class="inline-flex items-center gap-1 text-xs text-amber-500 font-medium">
            <Clock class="w-3.5 h-3.5" />
            {appState.t.dl_status_waiting}
          </span>
        {:else if task.status === 'paused'}
          <span class="inline-flex items-center gap-1 text-xs text-yellow-500 font-medium">
            <Pause class="w-3.5 h-3.5" />
            {appState.t.dl_status_paused_badge}
          </span>
        {:else if task.status === 'processing'}
          <span class="inline-flex items-center gap-1 text-xs text-blue-500 font-medium">
            <span class="w-1.5 h-1.5 rounded-full bg-blue-500 animate-pulse"></span>
            {appState.t.dl_status_processing}
          </span>
        {:else if task.status === 'completed'}
          <div class="flex flex-wrap items-center gap-2">
            <span class="inline-flex items-center gap-1 text-xs text-emerald-500 font-medium">
              <CheckCircle2 class="w-3.5 h-3.5" />
              <span>{appState.t.dl_status_completed}</span>
            </span>

            {#if task.subStatus === 'downloaded' && task.subLang}
              <span class="inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-[11px] font-semibold bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 border border-emerald-500/20">
                <Subtitles class="w-3 h-3" />
                <span>{appState.t.sub_status_label} {getLanguageName(task.subLang, appState.isRtl)}</span>
              </span>
            {:else if task.subStatus === 'failed'}
              <span class="inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-[11px] font-semibold bg-amber-500/10 text-amber-600 dark:text-amber-400 border border-amber-500/20">
                <span>{appState.t.sub_status_failed}</span>
              </span>
            {/if}
          </div>
        {:else if task.status === 'error'}
          <span class="inline-flex items-center gap-1 text-xs text-rose-500 font-medium">
            <AlertCircle class="w-3.5 h-3.5" />
            {appState.t.dl_status_failed}
          </span>
        {/if}
      </div>
      {#if getStatusDetail()}
        <p class="mt-1 text-[11px] text-slate-500 dark:text-slate-400">{getStatusDetail()}</p>
      {/if}

      <!-- Info Row -->
      <div class="flex items-center gap-4 mt-2 text-xs text-slate-500 dark:text-slate-400 font-mono">
        {#if task.speed && task.status === 'downloading'}
          <span>{appState.t.speed_label_prefix} <strong class="text-slate-800 dark:text-slate-300">{task.speed}</strong></span>
        {/if}
        {#if task.eta && task.status === 'downloading'}
          <span>{appState.t.eta_label_prefix} <strong class="text-slate-800 dark:text-slate-300">{task.eta}</strong></span>
        {/if}
        {#if task.totalBytes > 0}
          <span>{formatBytes(task.downloadedBytes)} / {formatBytes(task.totalBytes)}</span>
        {/if}
      </div>
    </div>

    <!-- Action Buttons -->
    <div class="flex items-center gap-1.5 shrink-0">
      {#if task.status === 'downloading'}
        <button
          onclick={() => appState.pauseDownload(task.id)}
          class="p-2 rounded-xl bg-slate-100 dark:bg-slate-800 hover:bg-yellow-500/20 text-slate-700 dark:text-slate-300 hover:text-yellow-500 transition-colors cursor-pointer"
          title={appState.t.btn_pause}
        >
          <Pause class="w-4 h-4" />
        </button>
      {:else if task.status === 'paused'}
        <button
          onclick={() => appState.resumeDownload(task.id)}
          class="p-2 rounded-xl bg-slate-100 dark:bg-slate-800 hover:bg-emerald-500/20 text-slate-700 dark:text-slate-300 hover:text-emerald-500 transition-colors cursor-pointer"
          title={appState.t.btn_resume}
        >
          <Play class="w-4 h-4" />
        </button>
      {:else if task.status === 'error'}
        <button
          onclick={() => appState.retryDownload(task)}
          class="p-2 rounded-xl bg-slate-100 dark:bg-slate-800 hover:bg-orange-500/20 text-slate-700 dark:text-slate-300 hover:text-orange-500 transition-colors cursor-pointer"
          title={appState.t.btn_retry}
        >
          <RotateCcw class="w-4 h-4" />
        </button>
      {/if}

      {#if task.status === 'downloading' || task.status === 'processing' || task.status === 'waiting' || task.status === 'paused'}
        <button
          onclick={() => appState.cancelDownload(task.id)}
          class="p-2 rounded-xl bg-slate-100 dark:bg-slate-800 hover:bg-rose-500/20 text-slate-500 dark:text-slate-400 hover:text-rose-500 transition-colors cursor-pointer"
          title={appState.t.btn_cancel}
        >
          <X class="w-4 h-4" />
        </button>
      {:else if task.status === 'completed'}
        <button
          onclick={() => appState.openFile(task.savePath)}
          class="p-2 rounded-xl bg-slate-100 dark:bg-slate-800 hover:bg-slate-200 dark:hover:bg-slate-700 text-slate-700 dark:text-slate-300 hover:text-emerald-500 transition-colors cursor-pointer"
          title={appState.t.btn_open_file}
        >
          <Play class="w-4 h-4 text-emerald-500" />
        </button>
        <button
          onclick={() => appState.openFolder(task.savePath)}
          class="p-2 rounded-xl bg-slate-100 dark:bg-slate-800 hover:bg-slate-200 dark:hover:bg-slate-700 text-slate-700 dark:text-slate-300 transition-colors cursor-pointer"
          title={appState.t.btn_open_folder}
        >
          <FolderOpen class="w-4 h-4" />
        </button>
      {/if}
    </div>
  </div>

  <!-- Progress Bar -->
  {#if task.status === 'downloading' || task.status === 'processing' || task.status === 'paused'}
    <div class="w-full bg-slate-200 dark:bg-slate-950 rounded-full h-2 overflow-hidden border border-slate-200 dark:border-slate-800/80">
      <div 
        class="h-full rounded-full transition-all duration-300 ease-out"
        style="width: {Math.max(task.percent, 3)}%; background-color: {task.status === 'paused' ? '#eab308' : appState.accentColorHex};"
      ></div>
    </div>
  {/if}

  <!-- Error display -->
  {#if task.status === 'error' && (task.error || task.errorCode)}
    <div class="p-2.5 rounded-xl bg-rose-500/10 border border-rose-500/20 text-xs text-rose-600 dark:text-rose-300 font-mono line-clamp-2">
      {getErrorMessage()}
    </div>
  {/if}
</div>
