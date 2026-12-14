<script lang="ts">
  import { appState } from '$lib/stores/appState.svelte';
  import { 
    X, 
    ListVideo, 
    Check, 
    DownloadCloud, 
    FolderOpen, 
    Video, 
    Music 
  } from '@lucide/svelte';
  import { open } from '@tauri-apps/plugin-dialog';

  let playlist = $derived(appState.playlistModal);
  let entries = $derived(playlist?.playlist_entries || []);

  let selectedIds = $state<Set<string>>(new Set());
  let isAudioOnly = $state(false);
  let selectedQuality = $state('1080');
  let selectedAudioFormat = $state('mp3');
  let customSaveDir = $state('');

  $effect(() => {
    if (playlist && entries.length > 0 && selectedIds.size === 0) {
      selectedIds = new Set(entries.map(e => e.id));
    }
    if (appState.settings.last_save_dir) {
      customSaveDir = appState.settings.last_save_dir;
    }
    if (appState.settings.audio_container) {
      selectedAudioFormat = appState.settings.audio_container;
    }
  });

  function toggleItem(id: string) {
    const next = new Set(selectedIds);
    if (next.has(id)) {
      next.delete(id);
    } else {
      next.add(id);
    }
    selectedIds = next;
  }

  function selectAll() {
    selectedIds = new Set(entries.map(e => e.id));
  }

  function deselectAll() {
    selectedIds = new Set();
  }

  function invertSelection() {
    const next = new Set<string>();
    for (const e of entries) {
      if (!selectedIds.has(e.id)) {
        next.add(e.id);
      }
    }
    selectedIds = next;
  }

  async function pickDirectory() {
    const selected = await open({
      directory: true,
      multiple: false,
      defaultPath: customSaveDir || undefined,
    });
    if (selected && typeof selected === 'string') {
      customSaveDir = selected;
    }
  }

  function handleDownloadSelected() {
    if (!playlist || selectedIds.size === 0) return;

    let formatCode = '';
    let container = appState.settings.video_container || 'mp4';

    if (isAudioOnly) {
      container = selectedAudioFormat;
      formatCode = 'bestaudio/best';
    } else {
      const h = parseInt(selectedQuality);
      if (!isNaN(h)) {
        formatCode = `bestvideo[height<=${h}]+bestaudio/best[height<=${h}]/best`;
      } else {
        formatCode = 'bestvideo+bestaudio/best';
      }
    }

    const selectedEntries = entries.filter(e => selectedIds.has(e.id));

    for (const entry of selectedEntries) {
      const payload = {
        id: `${Date.now()}-${entry.id}-${Math.random().toString(36).substring(2, 5)}`,
        url: entry.url,
        title: entry.title,
        thumbnail: entry.thumbnail,
        format_code: formatCode,
        is_audio_only: isAudioOnly,
        container,
        save_path: customSaveDir || 'Downloads',
        embed_subtitles: false,
        speed_limit: appState.settings.speed_limit_type === 'custom' ? appState.settings.speed_limit_value : undefined,
        duration: entry.duration_string || undefined,
      };
      appState.startDownload(payload);
    }

    appState.playlistModal = null;
    appState.currentTab = 'downloads';
  }
</script>

{#if playlist}
  <div class="fixed inset-0 z-50 bg-black/80 backdrop-blur-md flex items-center justify-center p-4">
    <div class="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-3xl max-w-3xl w-full overflow-hidden shadow-2xl flex flex-col max-h-[92vh] transition-colors">
      <!-- Header -->
      <div class="px-6 py-4 border-b border-slate-200 dark:border-slate-800 flex items-center justify-between">
        <div class="flex items-center gap-3">
          <div 
            class="p-2.5 rounded-xl bg-orange-500/20 text-orange-500"
            style="color: {appState.accentColorHex}; background-color: {appState.accentColorHex}20;"
          >
            <ListVideo class="w-5 h-5" />
          </div>
          <div>
            <h2 class="text-base font-bold text-slate-900 dark:text-white flex items-center gap-2">
              {playlist.title}
            </h2>
            <p class="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
              {appState.t.playlist_badge}: <strong class="text-slate-900 dark:text-white">{entries.length}</strong> {appState.t.videos_unit} — {appState.t.selected_prefix} <strong class="text-orange-500">{selectedIds.size}</strong>
            </p>
          </div>
        </div>

        <button
          onclick={() => appState.playlistModal = null}
          class="p-1.5 rounded-lg text-slate-400 hover:text-slate-800 dark:hover:text-white hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors cursor-pointer"
        >
          <X class="w-5 h-5" />
        </button>
      </div>

      <!-- Selection Controls Bar -->
      <div class="px-6 py-3 bg-slate-50 dark:bg-slate-950/60 border-b border-slate-200 dark:border-slate-800/80 flex flex-wrap items-center justify-between gap-3 text-xs">
        <div class="flex items-center gap-2">
          <button
            onclick={selectAll}
            class="px-3 py-1.5 rounded-lg bg-slate-200 dark:bg-slate-800 hover:bg-slate-300 dark:hover:bg-slate-700 text-slate-800 dark:text-slate-300 font-semibold transition-colors cursor-pointer"
          >
            {appState.t.modal_select_all}
          </button>
          <button
            onclick={deselectAll}
            class="px-3 py-1.5 rounded-lg bg-slate-200 dark:bg-slate-800 hover:bg-slate-300 dark:hover:bg-slate-700 text-slate-800 dark:text-slate-300 font-semibold transition-colors cursor-pointer"
          >
            {appState.t.modal_select_none}
          </button>
          <button
            onclick={invertSelection}
            class="px-3 py-1.5 rounded-lg bg-slate-200 dark:bg-slate-800 hover:bg-slate-300 dark:hover:bg-slate-700 text-slate-800 dark:text-slate-300 font-semibold transition-colors cursor-pointer"
          >
            {appState.t.modal_invert_selection}
          </button>
        </div>

        <!-- Format & Audio toggle -->
        <div class="flex items-center gap-2">
          <button
            onclick={() => isAudioOnly = !isAudioOnly}
            class="px-3 py-1.5 rounded-lg border font-semibold transition-all cursor-pointer {
              isAudioOnly
                ? 'border-emerald-500 bg-emerald-500/15 text-emerald-600 dark:text-emerald-300'
                : 'border-slate-300 dark:border-slate-800 bg-white dark:bg-slate-900 text-slate-800 dark:text-slate-300'
            }"
          >
            {#if isAudioOnly}
              <Music class="w-3.5 h-3.5 inline mr-1" />
              {appState.t.mode_music} ({selectedAudioFormat.toUpperCase()})
            {:else}
              <Video class="w-3.5 h-3.5 inline mr-1" />
              {appState.t.mode_video} ({selectedQuality}p)
            {/if}
          </button>

          {#if !isAudioOnly}
            <select
              bind:value={selectedQuality}
              class="bg-white dark:bg-slate-900 border border-slate-300 dark:border-slate-800 rounded-lg px-2.5 py-1.5 text-xs text-slate-900 dark:text-white"
            >
              <option value="2160">4K (2160p)</option>
              <option value="1080">Full HD (1080p)</option>
              <option value="720">HD (720p)</option>
              <option value="480">SD (480p)</option>
            </select>
          {:else}
            <select
              bind:value={selectedAudioFormat}
              class="bg-white dark:bg-slate-900 border border-slate-300 dark:border-slate-800 rounded-lg px-2.5 py-1.5 text-xs text-slate-900 dark:text-white uppercase"
            >
              <option value="mp3">MP3</option>
              <option value="m4a">M4A</option>
              <option value="wav">WAV</option>
            </select>
          {/if}
        </div>
      </div>

      <!-- Playlist Entries List -->
      <div class="p-6 overflow-y-auto space-y-2 flex-1">
        {#each entries as entry, i}
          {@const isChecked = selectedIds.has(entry.id)}
          <button
            type="button"
            onclick={() => toggleItem(entry.id)}
            class="w-full flex items-center gap-3 p-2.5 rounded-xl border text-right transition-all cursor-pointer {
              isChecked 
                ? 'bg-orange-50/60 dark:bg-slate-800/70 border-orange-400 dark:border-orange-500/40 text-slate-900 dark:text-white' 
                : 'bg-white dark:bg-slate-950/40 border-slate-200 dark:border-slate-800/60 text-slate-700 dark:text-slate-400 hover:bg-slate-50 dark:hover:bg-slate-850'
            }"
          >
            <!-- Checkbox -->
            <div class="w-5 h-5 rounded flex items-center justify-center shrink-0 {
              isChecked ? 'bg-orange-500 text-white' : 'border border-slate-400 dark:border-slate-600'
            }">
              {#if isChecked}
                <Check class="w-3.5 h-3.5 stroke-[3]" />
              {/if}
            </div>

            <!-- Number index -->
            <span class="w-6 text-center text-xs font-mono font-bold text-slate-400 dark:text-slate-500 shrink-0">
              {i + 1}
            </span>

            <!-- Thumbnail -->
            <div class="w-16 h-10 rounded-lg overflow-hidden bg-slate-200 dark:bg-slate-900 shrink-0 border border-slate-200 dark:border-slate-800">
              {#if entry.thumbnail}
                <img src={entry.thumbnail} alt={entry.title} class="w-full h-full object-cover" />
              {/if}
            </div>

            <!-- Title & Duration -->
            <div class="flex-1 min-w-0">
              <div class="text-xs font-semibold truncate leading-snug">
                {entry.title}
              </div>
            </div>

            {#if entry.duration_string}
              <span class="text-[11px] font-mono text-slate-500 dark:text-slate-400 shrink-0">
                {entry.duration_string}
              </span>
            {/if}
          </button>
        {/each}
      </div>

      <!-- Footer Bar -->
      <div class="px-6 py-4 border-t border-slate-200 dark:border-slate-800 flex items-center justify-between gap-4 bg-slate-50/60 dark:bg-slate-950/60">
        <!-- Save directory -->
        <div class="flex items-center gap-2 max-w-sm truncate text-xs text-slate-500 dark:text-slate-400">
          <FolderOpen class="w-4 h-4 text-slate-400 shrink-0" />
          <span class="truncate font-mono">{customSaveDir || 'Downloads'}</span>
          <button onclick={pickDirectory} class="text-orange-500 hover:underline shrink-0 cursor-pointer">{appState.t.btn_change_folder}</button>
        </div>

        <div class="flex items-center gap-3">
          <button
            onclick={() => appState.playlistModal = null}
            class="px-5 py-2.5 rounded-xl text-xs font-semibold text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors cursor-pointer"
          >
            {appState.t.btn_cancel}
          </button>
          <button
            onclick={handleDownloadSelected}
            disabled={selectedIds.size === 0}
            class="px-6 py-2.5 rounded-xl text-xs font-bold text-white shadow-lg flex items-center gap-2 transition-transform hover:scale-105 disabled:opacity-50 cursor-pointer"
            style="background-color: {appState.accentColorHex};"
          >
            <DownloadCloud class="w-4 h-4" />
            <span>{appState.t.modal_download_selected} ({selectedIds.size})</span>
          </button>
        </div>
      </div>
    </div>
  </div>
{/if}
