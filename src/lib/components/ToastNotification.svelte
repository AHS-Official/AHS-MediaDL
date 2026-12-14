<script lang="ts">
  import { appState } from '$lib/stores/appState.svelte';
  import { Link, Download, X } from '@lucide/svelte';

  let url = $derived(appState.clipboardToastUrl);

  function handleDownload() {
    if (url) {
      const targetUrl = url;
      appState.clipboardToastUrl = null;
      appState.requestInspect(targetUrl);
    }
  }

  function handleDismiss() {
    appState.clipboardToastUrl = null;
  }
</script>

{#if url}
  <div class="fixed bottom-6 right-6 z-50 animate-bounce duration-500">
    <div class="bg-white dark:bg-slate-900/95 border border-orange-500/30 rounded-2xl p-4 shadow-2xl backdrop-blur-md max-w-md flex items-center gap-3 transition-colors">
      <div 
        class="p-2.5 rounded-xl bg-orange-500/20 text-orange-500 shrink-0"
        style="color: {appState.accentColorHex}; background-color: {appState.accentColorHex}20;"
      >
        <Link class="w-5 h-5" />
      </div>

      <div class="flex-1 min-w-0">
        <div class="text-xs font-bold text-slate-900 dark:text-white">{appState.t.toast_link_found}</div>
        <div class="text-[11px] text-slate-500 dark:text-slate-400 truncate mt-0.5 font-mono">{url}</div>
      </div>

      <div class="flex items-center gap-1.5 shrink-0">
        <button
          onclick={handleDownload}
          class="px-3 py-1.5 rounded-xl text-xs font-bold text-white flex items-center gap-1 shadow transition-transform hover:scale-105 cursor-pointer"
          style="background-color: {appState.accentColorHex};"
        >
          <Download class="w-3.5 h-3.5" />
          {appState.t.toast_download_now}
        </button>
        <button
          onclick={handleDismiss}
          class="p-1.5 rounded-xl text-slate-400 hover:text-slate-800 dark:hover:text-white hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors cursor-pointer"
        >
          <X class="w-4 h-4" />
        </button>
      </div>
    </div>
  </div>
{/if}
