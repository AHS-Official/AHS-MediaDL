<script lang="ts">
  import { appState } from '$lib/stores/appState.svelte';
  import type { MediaInspection } from '$lib/types';
  import { 
    ListVideo, 
    X, 
    Check, 
    Download, 
    FolderOpen, 
    Video, 
    Music, 
    Clock, 
    User, 
    Layers,
    Subtitles
  } from '@lucide/svelte';
  import { open } from '@tauri-apps/plugin-dialog';

  interface Props {
    inspection: MediaInspection;
    oncancel: () => void;
  }

  let { inspection, oncancel }: Props = $props();

  let entries = $derived(inspection.playlist_entries || []);
  let selectedIds = $state<Set<string>>(new Set());
  let isAudioOnly = $state(false);
  let selectedQuality = $state('1080');
  let selectedAudioFormat = $state(appState.settings.audio_container || 'mp3');
  let customSaveDir = $state('');
  let enableSubtitles = $state(false);

  $effect(() => {
    if (entries.length > 0 && selectedIds.size === 0) {
      selectedIds = new Set(entries.map(e => e.id));
    }
    if (appState.settings.last_save_dir) {
      customSaveDir = appState.settings.last_save_dir;
    }
    if (appState.settings.audio_container) {
      selectedAudioFormat = appState.settings.audio_container;
    }
    if (appState.settings.embed_subtitles) {
      enableSubtitles = true;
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

  async function pickDirectory() {
    try {
      const selected = await open({
        directory: true,
        multiple: false,
        defaultPath: customSaveDir || undefined,
      });
      if (selected && typeof selected === 'string') {
        customSaveDir = selected;
      }
    } catch (e) {
      console.error('Directory pick error:', e);
    }
  }

  function handleDownloadSelected() {
    if (selectedIds.size === 0) return;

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
        embed_subtitles: !isAudioOnly && enableSubtitles,
        sub_lang: !isAudioOnly && enableSubtitles ? 'best' : undefined,
        speed_limit: appState.settings.speed_limit_type === 'custom' ? appState.settings.speed_limit_value : undefined,
        duration: entry.duration_string || undefined,
      };
      appState.startDownload(payload);
    }

    appState.currentTab = 'downloads';
  }
</script>

<div class="w-full max-w-3xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-3xl p-6 shadow-2xl transition-all duration-300 animate-in fade-in slide-in-from-bottom-4 space-y-6">
  <!-- Playlist Meta Header -->
  <div class="flex flex-col sm:flex-row gap-5 pb-5 border-b border-slate-100 dark:border-slate-800/80">
    <div class="relative w-full sm:w-56 aspect-video rounded-2xl overflow-hidden bg-slate-100 dark:bg-slate-950 shrink-0 shadow-md">
      {#if inspection.thumbnail}
        <img src={inspection.thumbnail} alt={inspection.title} class="w-full h-full object-cover" />
      {/if}
      <div class="absolute inset-0 bg-black/40 flex items-center justify-center">
        <ListVideo class="w-10 h-10 text-white drop-shadow" />
      </div>
      <div class="absolute bottom-2 right-2 bg-orange-600 text-white text-[11px] font-bold px-2 py-0.5 rounded-lg shadow flex items-center gap-1">
        <Layers class="w-3 h-3" />
        <span>{appState.t.playlist_badge}</span>
      </div>
    </div>

    <div class="flex-1 min-w-0 flex flex-col justify-between py-1">
      <div>
        <h3 class="text-base sm:text-lg font-bold text-slate-900 dark:text-white leading-snug line-clamp-2" title={inspection.title}>
          {inspection.title}
        </h3>

        <div class="flex flex-wrap items-center gap-3 mt-2 text-xs text-slate-500 dark:text-slate-400">
          {#if inspection.channel}
            <div class="flex items-center gap-1 font-medium text-slate-700 dark:text-slate-300">
              <User class="w-3.5 h-3.5 text-orange-500" />
              <span>{inspection.channel}</span>
            </div>
          {/if}

          <div class="flex items-center gap-1">
            <Layers class="w-3.5 h-3.5 text-slate-400" />
            <span>{entries.length} {appState.t.videos_unit}</span>
          </div>
        </div>
      </div>

      <!-- Quick status -->
      <div class="mt-3 flex items-center gap-2">
        <span class="inline-flex items-center gap-1.5 px-3 py-1 rounded-xl bg-orange-500/10 dark:bg-orange-500/15 text-orange-600 dark:text-orange-400 text-xs font-semibold">
          {appState.t.selected_prefix} {selectedIds.size} {appState.t.of_total} {entries.length} {appState.t.videos_unit}
        </span>
      </div>
    </div>
  </div>

  <!-- Quality selection for the playlist -->
  <div class="grid grid-cols-1 sm:grid-cols-2 gap-4">
    <!-- Mode Switcher -->
    <div class="grid grid-cols-2 gap-1.5 p-1 bg-slate-100 dark:bg-slate-950 rounded-2xl border border-slate-200 dark:border-slate-800">
      <button
        onclick={() => isAudioOnly = false}
        class="flex items-center justify-center gap-1.5 py-2 rounded-xl text-xs font-bold transition-all cursor-pointer {
          !isAudioOnly 
            ? 'bg-white dark:bg-slate-800 text-slate-900 dark:text-white shadow-sm' 
            : 'text-slate-500 dark:text-slate-400'
        }"
      >
        <Video class="w-3.5 h-3.5 text-orange-500" />
        <span>{appState.t.mode_video}</span>
      </button>

      <button
        onclick={() => isAudioOnly = true}
        class="flex items-center justify-center gap-1.5 py-2 rounded-xl text-xs font-bold transition-all cursor-pointer {
          isAudioOnly 
            ? 'bg-white dark:bg-slate-800 text-slate-900 dark:text-white shadow-sm' 
            : 'text-slate-500 dark:text-slate-400'
        }"
      >
        <Music class="w-3.5 h-3.5 text-emerald-500" />
        <span>{appState.t.mode_music}</span>
      </button>
    </div>

    <!-- Quality or Format Pills -->
    <div>
      {#if !isAudioOnly}
        <div class="grid grid-cols-4 gap-1.5">
          {#each ['2160', '1080', '720', '480'] as q}
            <button
              onclick={() => selectedQuality = q}
              class="py-2 rounded-xl text-xs font-bold border transition-all cursor-pointer {
                selectedQuality === q
                  ? 'border-orange-500 bg-orange-500/15 text-orange-600 dark:text-white'
                  : 'border-slate-200 dark:border-slate-800 text-slate-600 dark:text-slate-400 hover:border-slate-300'
              }"
            >
              {q === '2160' ? '4K' : `${q}p`}
            </button>
          {/each}
        </div>
      {:else}
        <div class="grid grid-cols-3 gap-1.5">
          {#each ['mp3', 'm4a', 'wav'] as f}
            <button
              onclick={() => selectedAudioFormat = f}
              class="py-2 rounded-xl text-xs font-bold uppercase border transition-all cursor-pointer {
                selectedAudioFormat === f
                  ? 'border-emerald-500 bg-emerald-500/15 text-emerald-600 dark:text-white'
                  : 'border-slate-200 dark:border-slate-800 text-slate-600 dark:text-slate-400 hover:border-slate-300'
              }"
            >
              {f}
            </button>
          {/each}
        </div>
      {/if}
    </div>

    <!-- Subtitles Option for Playlist -->
    {#if !isAudioOnly}
      <div class="p-3 bg-slate-50 dark:bg-slate-950/60 rounded-2xl border border-slate-200 dark:border-slate-800 space-y-1.5">
        <label class="flex items-center gap-2 cursor-pointer text-xs font-bold text-slate-800 dark:text-slate-200 select-none">
          <input 
            type="checkbox" 
            bind:checked={enableSubtitles} 
            class="w-4 h-4 rounded text-orange-500 focus:ring-0 border-slate-300 dark:border-slate-700" 
          />
          <Subtitles class="w-4 h-4 text-orange-500" />
          <span>{appState.t.playlist_subs_option}</span>
        </label>

        {#if enableSubtitles}
          <p class="text-[11px] text-slate-500 dark:text-slate-400 pr-6 leading-relaxed">
            {appState.t.playlist_subs_note}
          </p>
        {/if}
      </div>
    {/if}
  </div>

  <!-- Select All / Deselect All Controls -->
  <div class="flex items-center justify-between pt-2">
    <span class="text-xs font-bold text-slate-800 dark:text-slate-200">
      {appState.t.playlist_videos_list}
    </span>
    <div class="flex items-center gap-2 text-xs">
      <button 
        onclick={selectAll}
        class="text-orange-500 hover:underline font-semibold cursor-pointer"
      >
        {appState.t.modal_select_all}
      </button>
      <span class="text-slate-300 dark:text-slate-700">|</span>
      <button 
        onclick={deselectAll}
        class="text-slate-500 hover:underline cursor-pointer"
      >
        {appState.t.modal_deselect_all}
      </button>
    </div>
  </div>

  <!-- Scrollable entries list -->
  <div class="max-h-72 overflow-y-auto space-y-2 pr-1 rounded-2xl border border-slate-100 dark:border-slate-800 p-2 bg-slate-50/50 dark:bg-slate-950/40">
    {#each entries as entry, i (entry.id)}
      <div 
        role="button"
        tabindex="0"
        onclick={() => toggleItem(entry.id)}
        onkeydown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); toggleItem(entry.id); } }}
        class="flex items-center gap-3 p-2.5 rounded-xl transition-all cursor-pointer {
          selectedIds.has(entry.id)
            ? 'bg-orange-500/10 dark:bg-orange-500/15 border border-orange-500/30'
            : 'bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 opacity-60 hover:opacity-100'
        }"
      >
        <!-- Checkbox Indicator -->
        <div class="w-5 h-5 rounded-lg border flex items-center justify-center shrink-0 {
          selectedIds.has(entry.id)
            ? 'bg-orange-500 border-orange-500 text-white'
            : 'border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800'
        }">
          {#if selectedIds.has(entry.id)}
            <Check class="w-3.5 h-3.5 stroke-[3]" />
          {/if}
        </div>

        <span class="text-xs font-mono text-slate-400 w-6 shrink-0">{i + 1}.</span>

        <!-- Mini thumbnail -->
        <div class="w-16 h-10 rounded-lg overflow-hidden bg-slate-200 dark:bg-slate-800 shrink-0">
          {#if entry.thumbnail}
            <img src={entry.thumbnail} alt={entry.title} class="w-full h-full object-cover" />
          {/if}
        </div>

        <!-- Title & duration -->
        <div class="flex-1 min-w-0">
          <p class="text-xs font-medium text-slate-800 dark:text-slate-200 truncate" title={entry.title}>
            {entry.title}
          </p>
          {#if entry.duration_string}
            <span class="text-[10px] text-slate-400 flex items-center gap-1 mt-0.5">
              <Clock class="w-2.5 h-2.5" />
              {entry.duration_string}
            </span>
          {/if}
        </div>
      </div>
    {/each}
  </div>

  <!-- Save Directory -->
  <div class="space-y-1.5">
    <span class="text-xs font-bold text-slate-800 dark:text-slate-200 block">
      {appState.t.save_folder_label}
    </span>
    <div class="flex gap-2">
      <input
        type="text"
        readonly
        bind:value={customSaveDir}
        class="flex-1 bg-slate-50 dark:bg-slate-950 border border-slate-200 dark:border-slate-800 rounded-xl px-3.5 py-2.5 text-xs text-slate-800 dark:text-slate-300 font-mono truncate"
      />
      <button
        onclick={pickDirectory}
        class="px-4 py-2.5 bg-slate-100 dark:bg-slate-800 hover:bg-slate-200 dark:hover:bg-slate-700 rounded-xl text-xs font-semibold text-slate-800 dark:text-white flex items-center gap-1.5 transition-colors cursor-pointer shrink-0"
      >
        <FolderOpen class="w-4 h-4" />
        <span>{appState.t.btn_change_folder}</span>
      </button>
    </div>
  </div>

  <!-- Footer Actions -->
  <div class="pt-4 border-t border-slate-100 dark:border-slate-800/80 flex items-center justify-between gap-3">
    <button
      onclick={oncancel}
      class="px-6 py-3 rounded-2xl text-xs font-bold text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors cursor-pointer flex items-center justify-center gap-1.5"
    >
      <X class="w-4 h-4" />
      <span>{appState.t.btn_cancel}</span>
    </button>

    <button
      onclick={handleDownloadSelected}
      disabled={selectedIds.size === 0}
      class="px-8 py-3 rounded-2xl text-xs font-bold text-white shadow-xl transition-transform hover:scale-[1.02] active:scale-[0.98] disabled:opacity-50 cursor-pointer flex items-center justify-center gap-2"
      style="background: linear-gradient(135deg, {appState.accentColorHex}, #ef4444);"
    >
      <Download class="w-4 h-4" />
      <span>{appState.t.modal_download_selected} ({selectedIds.size})</span>
    </button>
  </div>
</div>
