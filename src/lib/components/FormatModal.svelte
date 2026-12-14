<script lang="ts">
  import { appState } from '$lib/stores/appState.svelte';
  import { X, Download, Music, Video, Subtitles, FolderOpen } from '@lucide/svelte';
  import { open } from '@tauri-apps/plugin-dialog';

  let inspection = $derived(appState.inspectModal);

  let isAudioOnly = $state(false);
  let selectedQuality = $state('1080');
  let selectedContainer = $state('mp4');
  let selectedAudioFormat = $state('mp3');
  let selectedSub = $state<string>('');
  let customSaveDir = $state('');

  $effect(() => {
    if (appState.settings.last_save_dir) {
      customSaveDir = appState.settings.last_save_dir;
    }
    if (appState.settings.video_container) {
      selectedContainer = appState.settings.video_container;
    }
    if (appState.settings.audio_container) {
      selectedAudioFormat = appState.settings.audio_container;
    }
    if (appState.settings.primary_sub_lang) {
      selectedSub = appState.settings.primary_sub_lang;
    }
  });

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

  function handleStartDownload() {
    if (!inspection) return;

    let formatCode = '';
    let container = selectedContainer;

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

    const payload = {
      id: `${Date.now()}-${Math.random().toString(36).substring(2, 7)}`,
      url: inspection.url,
      title: inspection.title,
      thumbnail: inspection.thumbnail,
      format_code: formatCode,
      is_audio_only: isAudioOnly,
      container,
      save_path: customSaveDir || 'Downloads',
      sub_lang: selectedSub ? selectedSub : undefined,
      embed_subtitles: !isAudioOnly && !!selectedSub,
      speed_limit: appState.settings.speed_limit_type === 'custom' ? appState.settings.speed_limit_value : undefined,
      duration: inspection.duration_string || undefined,
    };

    appState.startDownload(payload);
    appState.inspectModal = null;
    appState.currentTab = 'downloads';
  }
</script>

{#if inspection}
  <div class="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-4">
    <div class="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-3xl max-w-xl w-full overflow-hidden shadow-2xl flex flex-col max-h-[90vh] transition-colors">
      <!-- Header -->
      <div class="px-6 py-4 border-b border-slate-200 dark:border-slate-800 flex items-center justify-between">
        <h2 class="text-base font-bold text-slate-900 dark:text-white flex items-center gap-2">
          <Download class="w-4 h-4 text-orange-400" />
          {appState.t.modal_format_title}
        </h2>
        <button
          onclick={() => appState.inspectModal = null}
          class="p-1.5 rounded-lg text-slate-400 hover:text-slate-800 dark:hover:text-white hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors cursor-pointer"
        >
          <X class="w-5 h-5" />
        </button>
      </div>

      <!-- Body -->
      <div class="p-6 overflow-y-auto space-y-5">
        <!-- Media Preview Card -->
        <div class="flex gap-4 p-3 rounded-2xl bg-slate-50 dark:bg-slate-950 border border-slate-200 dark:border-slate-800/80 items-center">
          <div class="w-24 h-16 rounded-xl overflow-hidden bg-slate-200 dark:bg-slate-900 shrink-0">
            {#if inspection.thumbnail}
              <img src={inspection.thumbnail} alt={inspection.title} class="w-full h-full object-cover" />
            {/if}
          </div>
          <div class="flex-1 min-w-0">
            <h4 class="text-sm font-semibold text-slate-900 dark:text-white truncate" title={inspection.title}>
              {inspection.title}
            </h4>
            <div class="text-xs text-slate-500 dark:text-slate-400 mt-1 flex items-center gap-3">
              {#if inspection.channel}<span>{inspection.channel}</span>{/if}
              {#if inspection.duration_string}<span>⏱️ {inspection.duration_string}</span>{/if}
            </div>
          </div>
        </div>

        <!-- Mode Toggle: Video vs Audio -->
        <div class="grid grid-cols-2 gap-2 p-1 bg-slate-100 dark:bg-slate-950 rounded-xl border border-slate-200 dark:border-slate-800">
          <button
            onclick={() => isAudioOnly = false}
            class="flex items-center justify-center gap-2 py-2.5 rounded-lg text-xs font-semibold transition-all cursor-pointer {
              !isAudioOnly 
                ? 'bg-white dark:bg-slate-800 text-slate-900 dark:text-white shadow-sm' 
                : 'text-slate-500 dark:text-slate-400 hover:text-slate-900 dark:hover:text-slate-200'
            }"
          >
            <Video class="w-4 h-4 text-orange-400" />
            {appState.t.mode_video}
          </button>
          <button
            onclick={() => isAudioOnly = true}
            class="flex items-center justify-center gap-2 py-2.5 rounded-lg text-xs font-semibold transition-all cursor-pointer {
              isAudioOnly 
                ? 'bg-white dark:bg-slate-800 text-slate-900 dark:text-white shadow-sm' 
                : 'text-slate-500 dark:text-slate-400 hover:text-slate-900 dark:hover:text-slate-200'
            }"
          >
            <Music class="w-4 h-4 text-emerald-400" />
            {appState.t.mode_music}
          </button>
        </div>

        <!-- Video Quality Options -->
        {#if !isAudioOnly}
          <div class="space-y-2">
            <span class="text-xs font-semibold text-slate-700 dark:text-slate-300 block">{appState.t.modal_quality}</span>
            <div class="grid grid-cols-4 gap-2">
              {#each ['2160', '1080', '720', '480'] as q}
                <button
                  onclick={() => selectedQuality = q}
                  class="py-2 px-3 rounded-xl border text-xs font-bold transition-all cursor-pointer {
                    selectedQuality === q
                      ? 'border-orange-500 bg-orange-500/15 text-orange-600 dark:text-white'
                      : 'border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-950/60 text-slate-600 dark:text-slate-400 hover:border-slate-300 dark:hover:border-slate-700'
                  }"
                >
                  {q === '2160' ? '4K Ultra' : `${q}p`}
                </button>
              {/each}
            </div>
          </div>
        {:else}
          <div class="space-y-2">
            <span class="text-xs font-semibold text-slate-700 dark:text-slate-300 block">{appState.t.audio_container_lbl}</span>
            <div class="grid grid-cols-3 gap-2">
              {#each ['mp3', 'm4a', 'wav'] as f}
                <button
                  onclick={() => selectedAudioFormat = f}
                  class="py-2 px-3 rounded-xl border text-xs font-bold uppercase transition-all cursor-pointer {
                    selectedAudioFormat === f
                      ? 'border-emerald-500 bg-emerald-500/15 text-emerald-600 dark:text-white'
                      : 'border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-950/60 text-slate-600 dark:text-slate-400 hover:border-slate-300 dark:hover:border-slate-700'
                  }"
                >
                  {f}
                </button>
              {/each}
            </div>
          </div>
        {/if}

        <!-- Subtitles selection -->
        {#if !isAudioOnly && inspection.subtitles.length > 0}
          <div class="space-y-1.5">
            <span class="text-xs font-semibold text-slate-700 dark:text-slate-300 flex items-center gap-1.5">
              <Subtitles class="w-3.5 h-3.5 text-slate-400" />
              {appState.t.modal_subtitles}
            </span>
            <select
              bind:value={selectedSub}
              class="w-full bg-slate-50 dark:bg-slate-950 border border-slate-200 dark:border-slate-800 rounded-xl px-3 py-2 text-xs text-slate-800 dark:text-white focus:outline-none focus:border-orange-500"
            >
              <option value="">{appState.t.sub_none_option}</option>
              {#each inspection.subtitles as sub}
                <option value={sub.lang}>
                  {sub.name || sub.lang} {sub.is_auto ? (appState.isRtl ? '(تلقائية)' : '(Auto)') : ''}
                </option>
              {/each}
            </select>
          </div>
        {/if}

        <!-- Save directory -->
        <div class="space-y-1.5">
          <span class="text-xs font-semibold text-slate-700 dark:text-slate-300 block">{appState.t.save_folder_label}</span>
          <div class="flex gap-2">
            <input
              type="text"
              readonly
              bind:value={customSaveDir}
              class="flex-1 bg-slate-50 dark:bg-slate-950 border border-slate-200 dark:border-slate-800 rounded-xl px-3 py-2 text-xs text-slate-800 dark:text-slate-300 font-mono truncate"
            />
            <button
              onclick={pickDirectory}
              class="px-3 py-2 bg-slate-100 dark:bg-slate-800 hover:bg-slate-200 dark:hover:bg-slate-700 rounded-xl text-xs font-medium text-slate-800 dark:text-white flex items-center gap-1.5 transition-colors cursor-pointer"
            >
              <FolderOpen class="w-3.5 h-3.5" />
              {appState.t.btn_change_folder}
            </button>
          </div>
        </div>
      </div>

      <!-- Footer Buttons -->
      <div class="p-6 border-t border-slate-200 dark:border-slate-800 flex items-center justify-end gap-3 bg-slate-50/50 dark:bg-slate-950/40">
        <button
          onclick={() => appState.inspectModal = null}
          class="px-5 py-2.5 rounded-xl text-xs font-semibold text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors cursor-pointer"
        >
          {appState.t.btn_cancel}
        </button>
        <button
          onclick={handleStartDownload}
          class="px-6 py-2.5 rounded-xl text-xs font-bold text-white shadow-lg transition-transform hover:scale-105 cursor-pointer"
          style="background-color: {appState.accentColorHex};"
        >
          {appState.t.btn_download_now}
        </button>
      </div>
    </div>
  </div>
{/if}
