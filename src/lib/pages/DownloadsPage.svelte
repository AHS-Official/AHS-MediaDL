<script lang="ts">
  import { appState } from '$lib/stores/appState.svelte';
  import DownloadCard from '$lib/components/DownloadCard.svelte';
  import NetworkSpeedChart from '$lib/components/NetworkSpeedChart.svelte';
  import { 
    Trash2, 
    DownloadCloud, 
    Sparkles, 
    Pause, 
    Play, 
    XCircle 
  } from '@lucide/svelte';

  let tasks = $derived(appState.activeTasks);
  let downloadingCount = $derived(tasks.filter(t => t.status === 'downloading').length);
  let waitingCount = $derived(tasks.filter(t => t.status === 'waiting').length);
  let pausedCount = $derived(tasks.filter(t => t.status === 'paused').length);
</script>

<div class="h-full flex flex-col p-8 overflow-y-auto space-y-6">
  <!-- Top Bar: Speed chart & Quick controls -->
  <div class="flex flex-col md:flex-row items-stretch md:items-center justify-between gap-4">
    <div class="space-y-1">
      <h2 class="text-xl font-bold text-slate-900 dark:text-white flex items-center gap-2">
        <DownloadCloud class="w-5 h-5 text-orange-400" />
        {appState.t.downloads_title}
      </h2>
      <div class="text-xs text-slate-500 dark:text-slate-400 flex items-center gap-3">
        <span>{appState.t.dl_status_active} <strong class="text-orange-500">{downloadingCount}</strong></span>
        {#if waitingCount > 0}
          <span>{appState.t.dl_status_queued} <strong class="text-amber-500">{waitingCount}</strong></span>
        {/if}
        {#if pausedCount > 0}
          <span>{appState.t.dl_status_paused} <strong class="text-yellow-500">{pausedCount}</strong></span>
        {/if}
        <span>{appState.t.dl_status_total} <strong class="text-slate-900 dark:text-white">{tasks.length}</strong></span>
      </div>
    </div>

    <!-- Live Speed Chart Component -->
    <NetworkSpeedChart />
  </div>

  <!-- Bulk Actions Bar -->
  {#if tasks.length > 0}
    <div class="flex flex-wrap items-center justify-between gap-3 p-3 bg-white dark:bg-slate-900/60 border border-slate-200 dark:border-slate-800 rounded-2xl shadow-sm transition-colors">
      <div class="flex items-center gap-2">
        {#if downloadingCount > 0}
          <button
            onclick={() => appState.pauseAll()}
            class="px-3 py-1.5 rounded-xl bg-slate-100 dark:bg-slate-800 hover:bg-slate-200 dark:hover:bg-slate-700 text-xs font-semibold text-slate-700 dark:text-slate-300 flex items-center gap-1.5 transition-colors cursor-pointer"
          >
            <Pause class="w-3.5 h-3.5 text-yellow-500" />
            <span>{appState.t.btn_pause_all}</span>
          </button>
        {/if}

        {#if pausedCount > 0}
          <button
            onclick={() => appState.resumeAll()}
            class="px-3 py-1.5 rounded-xl bg-slate-100 dark:bg-slate-800 hover:bg-slate-200 dark:hover:bg-slate-700 text-xs font-semibold text-slate-700 dark:text-slate-300 flex items-center gap-1.5 transition-colors cursor-pointer"
          >
            <Play class="w-3.5 h-3.5 text-emerald-500" />
            <span>{appState.t.btn_resume_all}</span>
          </button>
        {/if}

        <button
          onclick={() => {
            if (confirm(appState.isRtl ? 'هل أنت متأكد من إلغاء كافة التحميلات؟' : 'Are you sure you want to cancel all downloads?')) {
              appState.cancelAll();
            }
          }}
          class="px-3 py-1.5 rounded-xl bg-slate-100 dark:bg-slate-800 hover:bg-rose-500/20 text-xs font-semibold text-slate-600 dark:text-slate-400 hover:text-rose-500 flex items-center gap-1.5 transition-colors cursor-pointer"
        >
          <XCircle class="w-3.5 h-3.5" />
          <span>{appState.t.btn_cancel_all}</span>
        </button>
      </div>

      {#if tasks.some(t => t.status === 'completed' || t.status === 'error')}
        <button
          onclick={() => appState.clearCompletedDownloads()}
          class="px-3.5 py-1.5 rounded-xl bg-slate-100 dark:bg-slate-800 hover:bg-slate-200 dark:hover:bg-slate-700 text-xs font-semibold text-slate-700 dark:text-slate-300 flex items-center gap-1.5 transition-colors cursor-pointer"
        >
          <Trash2 class="w-3.5 h-3.5" />
          <span>{appState.t.btn_clear_completed}</span>
        </button>
      {/if}
    </div>
  {/if}

  <!-- Downloads List -->
  {#if tasks.length > 0}
    <div class="space-y-3 pb-8">
      {#each tasks as task (task.id)}
        <DownloadCard {task} />
      {/each}
    </div>
  {:else}
    <!-- Empty State -->
    <div class="flex-1 flex flex-col items-center justify-center py-20 text-center space-y-4">
      <div 
        class="w-16 h-16 rounded-3xl flex items-center justify-center bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 text-slate-400 dark:text-slate-600 shadow-sm"
      >
        <DownloadCloud class="w-8 h-8" />
      </div>
      <div class="space-y-1">
        <h3 class="text-sm font-bold text-slate-900 dark:text-white">{appState.t.downloads_empty}</h3>
        <p class="text-xs text-slate-500 max-w-sm">{appState.t.downloads_empty_sub}</p>
      </div>

      <button
        onclick={() => appState.currentTab = 'search'}
        class="px-5 py-2.5 rounded-xl text-xs font-bold text-white shadow-md flex items-center gap-1.5 transition-transform hover:scale-105 cursor-pointer"
        style="background-color: {appState.accentColorHex};"
      >
        <Sparkles class="w-3.5 h-3.5" />
        <span>{appState.t.btn_search_to_download}</span>
      </button>
    </div>
  {/if}
</div>
