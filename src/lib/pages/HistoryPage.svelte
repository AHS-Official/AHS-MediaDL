<script lang="ts">
  import { appState } from '$lib/stores/appState.svelte';
  import { History, Search, Trash2, FolderOpen, Play, Video, Music } from '@lucide/svelte';

  let searchFilter = $state('');

  let filteredHistory = $derived.by(() => {
    const q = searchFilter.trim().toLowerCase();
    if (!q) return appState.historyList;
    return appState.historyList.filter(item => 
      item.title.toLowerCase().includes(q) || item.url.toLowerCase().includes(q)
    );
  });

  function handleDelete(id?: number) {
    if (id !== undefined) {
      appState.deleteHistory(id);
    }
  }

  function handleClearAll() {
    if (confirm(appState.t.history_confirm_clear)) {
      appState.clearHistory();
    }
  }
</script>

<div class="h-full flex flex-col p-8 overflow-y-auto space-y-6">
  <!-- Top Bar -->
  <div class="flex flex-col md:flex-row items-stretch md:items-center justify-between gap-4">
    <div class="space-y-1">
      <h2 class="text-xl font-bold text-slate-900 dark:text-white flex items-center gap-2">
        <History class="w-5 h-5 text-orange-400" />
        {appState.t.history_title}
      </h2>
      <p class="text-xs text-slate-500 dark:text-slate-400">
        {appState.t.history_total_items} <strong class="text-slate-900 dark:text-white">{appState.historyList.length}</strong>
      </p>
    </div>

    <!-- Actions -->
    <div class="flex items-center gap-3">
      <!-- Search Input -->
      <div class="relative w-64">
        <input
          type="text"
          bind:value={searchFilter}
          placeholder={appState.t.history_search}
          class="w-full bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl py-2 px-3 pl-8 text-xs text-slate-900 dark:text-white placeholder-slate-400 dark:placeholder-slate-500 focus:outline-none focus:border-orange-500 shadow-sm"
        />
        <Search class="w-3.5 h-3.5 text-slate-400 absolute left-2.5 top-2.5" />
      </div>

      {#if appState.historyList.length > 0}
        <button
          onclick={handleClearAll}
          class="px-3.5 py-2 rounded-xl bg-slate-100 dark:bg-slate-800 hover:bg-rose-500/20 text-xs font-semibold text-slate-700 dark:text-slate-300 hover:text-rose-500 flex items-center gap-1.5 transition-colors cursor-pointer"
        >
          <Trash2 class="w-3.5 h-3.5" />
          <span>{appState.t.btn_clear_all}</span>
        </button>
      {/if}
    </div>
  </div>

  <!-- History Items List -->
  {#if filteredHistory.length > 0}
    <div class="space-y-3 pb-8">
      {#each filteredHistory as item (item.id)}
        <div class="bg-white dark:bg-slate-900/80 border border-slate-200 dark:border-slate-800 hover:border-slate-300 dark:hover:border-slate-700/80 rounded-2xl p-4 transition-all shadow-sm flex items-center justify-between gap-4">
          <!-- Thumbnail & Media Type -->
          <div class="relative w-24 h-16 rounded-xl overflow-hidden bg-slate-100 dark:bg-slate-950 shrink-0 border border-slate-200 dark:border-slate-800/80">
            {#if item.thumb_path}
              <img src={item.thumb_path} alt={item.title} class="w-full h-full object-cover" />
            {:else}
              <div class="w-full h-full flex items-center justify-center text-slate-400 dark:text-slate-600">
                {#if item.media_type === 'audio'}
                  <Music class="w-6 h-6 text-slate-400 dark:text-slate-500" />
                {:else}
                  <Video class="w-6 h-6 text-slate-400 dark:text-slate-500" />
                {/if}
              </div>
            {/if}
          </div>

          <!-- Title & Date -->
          <div class="flex-1 min-w-0">
            <h4 class="text-sm font-semibold text-slate-900 dark:text-white truncate" title={item.title}>
              {item.title}
            </h4>
            <div class="flex items-center gap-4 mt-1.5 text-xs text-slate-500 dark:text-slate-400 font-mono">
              <span>📅 {item.date}</span>
              {#if item.size}
                <span>📦 {item.size}</span>
              {/if}
              <span class="uppercase font-bold text-[10px] px-1.5 py-0.5 rounded bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300">
                {item.media_type}
              </span>
            </div>
          </div>

          <!-- Buttons -->
          <div class="flex items-center gap-1.5 shrink-0">
            {#if item.save_path}
              <button
                onclick={() => appState.openFile(item.save_path)}
                class="p-2.5 rounded-xl bg-slate-100 dark:bg-slate-800 hover:bg-slate-200 dark:hover:bg-slate-700 text-slate-700 dark:text-slate-300 hover:text-emerald-500 transition-colors cursor-pointer"
                title={appState.t.btn_open_file}
              >
                <Play class="w-4 h-4 text-emerald-500" />
              </button>
              <button
                onclick={() => appState.openFolder(item.save_path)}
                class="p-2.5 rounded-xl bg-slate-100 dark:bg-slate-800 hover:bg-slate-200 dark:hover:bg-slate-700 text-slate-700 dark:text-slate-300 hover:text-orange-500 transition-colors cursor-pointer"
                title={appState.t.btn_open_folder}
              >
                <FolderOpen class="w-4 h-4 text-orange-500" />
              </button>
            {/if}
            <button
              onclick={() => handleDelete(item.id)}
              class="p-2.5 rounded-xl bg-slate-100 dark:bg-slate-800 hover:bg-rose-500/20 text-slate-500 dark:text-slate-400 hover:text-rose-500 transition-colors cursor-pointer"
              title={appState.t.history_delete_item}
            >
              <Trash2 class="w-4 h-4" />
            </button>
          </div>
        </div>
      {/each}
    </div>
  {:else}
    <!-- Empty State -->
    <div class="flex-1 flex flex-col items-center justify-center py-20 text-center space-y-3">
      <div class="w-16 h-16 rounded-3xl flex items-center justify-center bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 text-slate-400 dark:text-slate-600 shadow-sm">
        <History class="w-8 h-8" />
      </div>
      <h3 class="text-sm font-bold text-slate-900 dark:text-white">{appState.t.history_empty}</h3>
      <p class="text-xs text-slate-500">{appState.t.history_empty_sub}</p>
    </div>
  {/if}
</div>
