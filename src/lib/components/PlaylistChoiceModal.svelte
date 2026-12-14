<script lang="ts">
  import { appState } from '$lib/stores/appState.svelte';
  import { Video, Layers, X, Sparkles } from '@lucide/svelte';

  let rawUrl = $derived(appState.dualUrlModalUrl);

  function chooseSingleVideo() {
    if (!rawUrl) return;
    const url = rawUrl;
    appState.dualUrlModalUrl = null;
    appState.requestInspect(url, 'video');
  }

  function choosePlaylist() {
    if (!rawUrl) return;
    const url = rawUrl;
    appState.dualUrlModalUrl = null;
    appState.requestInspect(url, 'playlist');
  }

  function handleCancel() {
    appState.dualUrlModalUrl = null;
  }
</script>

{#if rawUrl}
  <div class="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/60 backdrop-blur-sm animate-in fade-in duration-200">
    <div 
      class="w-full max-w-lg bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-3xl p-6 shadow-2xl space-y-6 text-slate-900 dark:text-white transition-all scale-100"
      dir={appState.isRtl ? 'rtl' : 'ltr'}
    >
      <!-- Header -->
      <div class="flex items-start justify-between gap-4">
        <div class="flex items-center gap-3">
          <div 
            class="w-11 h-11 rounded-2xl flex items-center justify-center shrink-0 shadow-md"
            style="background: linear-gradient(135deg, {appState.accentColorHex}, #ef4444);"
          >
            <Sparkles class="w-5 h-5 text-white" />
          </div>
          <div>
            <h3 class="text-base font-bold leading-tight">
              {appState.t.modal_dual_title}
            </h3>
            <p class="text-xs text-slate-500 dark:text-slate-400 mt-1">
              {appState.t.modal_dual_desc}
            </p>
          </div>
        </div>

        <button 
          onclick={handleCancel}
          class="p-2 text-slate-400 hover:text-slate-600 dark:hover:text-slate-200 rounded-xl hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors cursor-pointer"
        >
          <X class="w-4 h-4" />
        </button>
      </div>

      <!-- URL Preview Box -->
      <div class="p-3 bg-slate-50 dark:bg-slate-950/80 rounded-2xl border border-slate-200/80 dark:border-slate-800/80 font-mono text-[11px] text-slate-500 dark:text-slate-400 truncate dir-ltr text-left">
        {rawUrl}
      </div>

      <!-- Choice Cards -->
      <div class="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
        <!-- Option 1: Single Video Only -->
        <button
          onclick={chooseSingleVideo}
          class="flex flex-col items-start p-4 rounded-2xl border border-orange-500/30 bg-orange-500/5 hover:bg-orange-500/10 dark:bg-orange-500/10 dark:hover:bg-orange-500/15 text-start transition-all cursor-pointer group hover:scale-[1.02]"
        >
          <div class="w-9 h-9 rounded-xl bg-orange-500/20 text-orange-500 flex items-center justify-center mb-3">
            <Video class="w-5 h-5" />
          </div>
          <span class="text-xs font-bold text-slate-900 dark:text-white">
            {appState.t.modal_dual_video_title}
          </span>
          <span class="text-[11px] text-slate-500 dark:text-slate-400 mt-1 leading-relaxed">
            {appState.t.modal_dual_video_desc}
          </span>
        </button>

        <!-- Option 2: Full Playlist / Mix -->
        <button
          onclick={choosePlaylist}
          class="flex flex-col items-start p-4 rounded-2xl border border-emerald-500/30 bg-emerald-500/5 hover:bg-emerald-500/10 dark:bg-emerald-500/10 dark:hover:bg-emerald-500/15 text-start transition-all cursor-pointer group hover:scale-[1.02]"
        >
          <div class="w-9 h-9 rounded-xl bg-emerald-500/20 text-emerald-500 flex items-center justify-center mb-3">
            <Layers class="w-5 h-5" />
          </div>
          <span class="text-xs font-bold text-slate-900 dark:text-white">
            {appState.t.modal_dual_playlist_title}
          </span>
          <span class="text-[11px] text-slate-500 dark:text-slate-400 mt-1 leading-relaxed">
            {appState.t.modal_dual_playlist_desc}
          </span>
        </button>
      </div>

      <!-- Footer Cancel -->
      <div class="pt-2 flex justify-end">
        <button
          onclick={handleCancel}
          class="px-5 py-2.5 rounded-xl text-xs font-semibold text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors cursor-pointer"
        >
          {appState.t.btn_cancel}
        </button>
      </div>
    </div>
  </div>
{/if}
