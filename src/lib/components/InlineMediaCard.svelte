<script lang="ts">
  import { appState } from '$lib/stores/appState.svelte';
  import type { MediaInspection } from '$lib/types';
  import { 
    extractQualityOptions, 
    formatViews, 
    getRelativeTime, 
    sortAndPrioritizeSubtitles,
    type FormattedQualityOption 
  } from '$lib/utils';
  import { 
    Video, 
    Music, 
    Download, 
    X, 
    FolderOpen, 
    Subtitles, 
    Clock, 
    Eye, 
    Calendar, 
    User, 
    HardDrive,
    Sparkles,
    Check
  } from '@lucide/svelte';
  import { open } from '@tauri-apps/plugin-dialog';

  interface Props {
    inspection: MediaInspection;
    oncancel: () => void;
  }

  let { inspection, oncancel }: Props = $props();

  let isAudioOnly = $state(false);
  let customSaveDir = $state('');
  let selectedSub = $state('');
  let rememberChoice = $state(appState.settings.remember_quality_choice);

  // Extract real available formats and estimated sizes
  let { videoOptions, audioOptions } = $derived(extractQualityOptions(inspection));

  // Prioritized and sorted subtitles
  let processedSubs = $derived(
    sortAndPrioritizeSubtitles(
      inspection.subtitles,
      appState.settings.primary_sub_lang || 'ar',
      appState.settings.secondary_sub_lang || 'en',
      inspection.language,
      appState.isRtl
    )
  );

  // Currently selected option
  let selectedVideoOption = $state<FormattedQualityOption | null>(null);
  let selectedAudioOption = $state<FormattedQualityOption | null>(null);
  let hasSetInitialSub = $state(false);

  $effect(() => {
    if (appState.settings.last_save_dir) {
      customSaveDir = appState.settings.last_save_dir;
    }
    if (!hasSetInitialSub && processedSubs.sortedList.length > 0) {
      if (appState.settings.embed_subtitles && processedSubs.recommendedTrack) {
        selectedSub = processedSubs.recommendedTrack.lang;
      }
      hasSetInitialSub = true;
    }
    // Restore the last selected quality only when the user opted in.
    if (videoOptions.length > 0 && !selectedVideoOption) {
      const rememberedVideo = rememberChoice
        ? videoOptions.find(o => o.height === appState.settings.preferred_video_height)
        : undefined;
      const p1080 = videoOptions.find(o => o.height === 1080);
      selectedVideoOption = rememberedVideo || p1080 || videoOptions[0];
    }
    if (audioOptions.length > 0 && !selectedAudioOption) {
      const preferredContainer = rememberChoice
        ? appState.settings.preferred_audio_container
        : appState.settings.audio_container;
      const preferredAudio = audioOptions.find(o => o.container === preferredContainer);
      selectedAudioOption = preferredAudio || audioOptions.find(o => o.container === 'mp3') || audioOptions[0];
    }
  });

  let activeOption = $derived(isAudioOnly ? selectedAudioOption : selectedVideoOption);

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

  async function handleDownload() {
    if (!activeOption) return;

    const settings = appState.settings;
    const preferenceChanged = settings.remember_quality_choice !== rememberChoice;
    const preferenceValuesChanged = rememberChoice && (
      settings.preferred_video_height !== (selectedVideoOption?.height || settings.preferred_video_height) ||
      settings.preferred_audio_container !== (selectedAudioOption?.container || settings.preferred_audio_container)
    );
    if (preferenceChanged || preferenceValuesChanged) {
      const saved = await appState.updateSettings({
        ...settings,
        remember_quality_choice: rememberChoice,
        preferred_video_height: rememberChoice
          ? (selectedVideoOption?.height || settings.preferred_video_height)
          : settings.preferred_video_height,
        preferred_audio_container: rememberChoice
          ? (selectedAudioOption?.container || settings.preferred_audio_container)
          : settings.preferred_audio_container,
      });
      if (!saved) {
        // Do not leave the checkbox visually enabled when its preference
        // could not be persisted. The current download can still proceed.
        rememberChoice = settings.remember_quality_choice;
      }
    }

    const payload = {
      id: `${Date.now()}-${Math.random().toString(36).substring(2, 7)}`,
      url: inspection.url,
      title: inspection.title,
      thumbnail: inspection.thumbnail,
      format_code: activeOption.formatCode,
      is_audio_only: isAudioOnly,
      container: isAudioOnly ? activeOption.container : appState.settings.video_container,
      save_path: customSaveDir || 'Downloads',
      sub_lang: !isAudioOnly && selectedSub ? selectedSub : undefined,
      embed_subtitles: !isAudioOnly && !!selectedSub,
      speed_limit: appState.settings.speed_limit_type === 'custom' ? appState.settings.speed_limit_value : undefined,
      duration: inspection.duration_string || undefined,
    };

    appState.startDownload(payload);
    appState.currentTab = 'downloads';
  }

  let formattedViewsStr = $derived(formatViews(inspection.view_count, appState.isRtl));
  let formattedDateStr = $derived(getRelativeTime(inspection.upload_date, appState.isRtl));
</script>

<div class="w-full max-w-3xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-3xl p-6 shadow-2xl transition-all duration-300 animate-in fade-in slide-in-from-bottom-4">
  <!-- Top: Video Meta Header -->
  <div class="flex flex-col sm:flex-row gap-5 pb-6 border-b border-slate-100 dark:border-slate-800/80">
    <!-- Thumbnail with Duration -->
    <div class="relative w-full sm:w-56 aspect-video rounded-2xl overflow-hidden bg-slate-100 dark:bg-slate-950 shrink-0 shadow-md">
      {#if inspection.thumbnail}
        <img 
          src={inspection.thumbnail} 
          alt={inspection.title} 
          class="w-full h-full object-cover transition-transform hover:scale-105 duration-300" 
        />
      {/if}
      {#if inspection.duration_string}
        <div class="absolute bottom-2 right-2 bg-black/85 text-white text-[11px] font-mono font-bold px-2 py-0.5 rounded-lg shadow flex items-center gap-1 backdrop-blur-sm">
          <Clock class="w-3 h-3 text-orange-400" />
          <span>{inspection.duration_string}</span>
        </div>
      {/if}
    </div>

    <!-- Details -->
    <div class="flex-1 min-w-0 flex flex-col justify-between py-1">
      <div>
        <h3 class="text-base sm:text-lg font-bold text-slate-900 dark:text-white leading-snug line-clamp-2" title={inspection.title}>
          {inspection.title}
        </h3>

        <!-- Meta tags: Channel, Views, Upload date -->
        <div class="flex flex-wrap items-center gap-3 mt-2 text-xs text-slate-500 dark:text-slate-400">
          {#if inspection.channel}
            <div class="flex items-center gap-1 font-medium text-slate-700 dark:text-slate-300">
              <User class="w-3.5 h-3.5 text-orange-500" />
              <span class="truncate max-w-[200px]">{inspection.channel}</span>
            </div>
          {/if}

          {#if formattedViewsStr}
            <div class="flex items-center gap-1">
              <Eye class="w-3.5 h-3.5 text-slate-400" />
              <span>{formattedViewsStr}</span>
            </div>
          {/if}

          {#if formattedDateStr}
            <div class="flex items-center gap-1">
              <Calendar class="w-3.5 h-3.5 text-slate-400" />
              <span>{formattedDateStr}</span>
            </div>
          {/if}
        </div>
      </div>

      <!-- Quick info badge: Best Quality / Est. Size -->
      {#if activeOption}
        <div class="mt-3 flex items-center gap-2">
          <span class="inline-flex items-center gap-1.5 px-3 py-1 rounded-xl bg-orange-500/10 dark:bg-orange-500/15 text-orange-600 dark:text-orange-400 text-xs font-semibold">
            <Sparkles class="w-3.5 h-3.5" />
            {appState.t.selected_quality_badge} {activeOption.id === 'v-best-available' ? appState.t.best_available_quality : activeOption.label} {activeOption.sizeStr ? `(~${activeOption.sizeStr})` : ''}
          </span>
        </div>
      {/if}
    </div>
  </div>

  <!-- Body: Format & Settings Selection -->
  <div class="py-6 space-y-6">
    <!-- Mode Switcher: Video vs Music -->
    <div class="grid grid-cols-2 gap-2 p-1.5 bg-slate-100 dark:bg-slate-950 rounded-2xl border border-slate-200 dark:border-slate-800">
      <button
        onclick={() => isAudioOnly = false}
        class="flex items-center justify-center gap-2 py-2.5 rounded-xl text-xs font-bold transition-all cursor-pointer {
          !isAudioOnly 
            ? 'bg-white dark:bg-slate-800 text-slate-900 dark:text-white shadow-md' 
            : 'text-slate-500 dark:text-slate-400 hover:text-slate-900 dark:hover:text-slate-200'
        }"
      >
        <Video class="w-4 h-4 text-orange-500" />
        <span>{appState.t.mode_video}</span>
      </button>

      <button
        onclick={() => isAudioOnly = true}
        class="flex items-center justify-center gap-2 py-2.5 rounded-xl text-xs font-bold transition-all cursor-pointer {
          isAudioOnly 
            ? 'bg-white dark:bg-slate-800 text-slate-900 dark:text-white shadow-md' 
            : 'text-slate-500 dark:text-slate-400 hover:text-slate-900 dark:hover:text-slate-200'
        }"
      >
        <Music class="w-4 h-4 text-emerald-500" />
        <span>{appState.t.mode_music}</span>
      </button>
    </div>

    <!-- Format Tiles Grid -->
    <div>
      <div class="flex items-center justify-between mb-2.5">
        <span class="text-xs font-bold text-slate-800 dark:text-slate-200 flex items-center gap-1.5">
          <HardDrive class="w-3.5 h-3.5 text-slate-400" />
          {isAudioOnly ? appState.t.choose_audio_quality : appState.t.choose_video_quality}
        </span>
      </div>

      {#if !isAudioOnly}
        <!-- Video Tiles -->
        <div class="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 gap-2.5">
          {#each videoOptions as opt}
            <button
              onclick={() => selectedVideoOption = opt}
              class="relative flex flex-col items-start p-3 rounded-2xl border text-start transition-all cursor-pointer {
                selectedVideoOption?.id === opt.id
                  ? 'border-orange-500 bg-orange-500/10 dark:bg-orange-500/15 shadow-sm'
                  : 'border-slate-200 dark:border-slate-800 bg-slate-50/60 dark:bg-slate-950/60 hover:border-slate-300 dark:hover:border-slate-700'
              }"
              style={selectedVideoOption?.id === opt.id ? `border-color: ${appState.accentColorHex};` : ''}
            >
              <div class="flex items-center justify-between w-full mb-1">
                <Video class="w-4 h-4 {selectedVideoOption?.id === opt.id ? 'text-orange-500' : 'text-slate-400'}" />
                {#if selectedVideoOption?.id === opt.id}
                  <span class="w-4 h-4 rounded-full bg-orange-500 text-white flex items-center justify-center text-[10px]">
                    <Check class="w-3 h-3" />
                  </span>
                {/if}
              </div>

              <span class="text-xs font-bold text-slate-900 dark:text-white">
                {opt.id === 'v-best-available' ? appState.t.best_available_quality : opt.label}
              </span>

              {#if opt.sizeStr}
                <span class="text-[10px] font-mono font-semibold text-slate-500 dark:text-slate-400 mt-0.5">
                  {appState.t.size_prefix} {opt.sizeStr}
                </span>
              {:else}
                <span class="text-[10px] text-slate-400 mt-0.5">
                  {appState.t.format_mp4}
                </span>
              {/if}
            </button>
          {/each}
        </div>
      {:else}
        <!-- Audio Tiles -->
        <div class="grid grid-cols-2 sm:grid-cols-4 gap-2.5">
          {#each audioOptions as opt}
            <button
              onclick={() => selectedAudioOption = opt}
              class="relative flex flex-col items-start p-3 rounded-2xl border text-start transition-all cursor-pointer {
                selectedAudioOption?.id === opt.id
                  ? 'border-emerald-500 bg-emerald-500/10 dark:bg-emerald-500/15 shadow-sm'
                  : 'border-slate-200 dark:border-slate-800 bg-slate-50/60 dark:bg-slate-950/60 hover:border-slate-300 dark:hover:border-slate-700'
              }"
            >
              <div class="flex items-center justify-between w-full mb-1">
                <Music class="w-4 h-4 {selectedAudioOption?.id === opt.id ? 'text-emerald-500' : 'text-slate-400'}" />
                {#if selectedAudioOption?.id === opt.id}
                  <span class="w-4 h-4 rounded-full bg-emerald-500 text-white flex items-center justify-center text-[10px]">
                    <Check class="w-3 h-3" />
                  </span>
                {/if}
              </div>

              <span class="text-xs font-bold text-slate-900 dark:text-white uppercase">
                {opt.label}
              </span>

              <span class="text-[10px] font-mono text-slate-500 dark:text-slate-400 mt-0.5">
                {opt.sizeStr ? `${appState.t.size_prefix} ${opt.sizeStr}` : opt.subLabel}
              </span>
            </button>
          {/each}
        </div>
      {/if}
    </div>

    <!-- Subtitles dropdown (if available & video mode) -->
    {#if !isAudioOnly && processedSubs.sortedList.length > 0}
      <div class="space-y-1.5">
        <div class="flex items-center justify-between">
          <label for="sub-select" class="text-xs font-bold text-slate-800 dark:text-slate-200 flex items-center gap-1.5">
            <Subtitles class="w-3.5 h-3.5 text-slate-400" />
            <span>{appState.t.sub_embed_label}</span>
          </label>
          {#if selectedSub}
            <span class="text-[10px] text-orange-500 dark:text-orange-400 font-semibold">
              {appState.t.sub_auto_badge}
            </span>
          {/if}
        </div>
        <select
          id="sub-select"
          bind:value={selectedSub}
          class="w-full bg-slate-50 dark:bg-slate-950 border border-slate-200 dark:border-slate-800 rounded-xl px-3.5 py-2.5 text-xs text-slate-800 dark:text-white focus:outline-none focus:border-orange-500 cursor-pointer"
        >
          <option value="">{appState.t.sub_none_option}</option>
          {#each processedSubs.sortedList as sub}
            <option value={sub.lang}>
              {sub.label}
            </option>
          {/each}
        </select>
      </div>
    {/if}

    <!-- Save Directory Selector -->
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
  </div>

  <!-- Footer Actions -->
  <div class="pt-5 border-t border-slate-100 dark:border-slate-800/80 flex flex-col sm:flex-row items-center justify-between gap-4">
    <!-- Remember Choice Option -->
    <label class="flex items-center gap-2 cursor-pointer text-xs text-slate-600 dark:text-slate-400 select-none">
      <input 
        type="checkbox" 
        bind:checked={rememberChoice} 
        class="w-4 h-4 rounded text-orange-500 focus:ring-0 border-slate-300 dark:border-slate-700" 
      />
      <span>{appState.t.remember_quality_choice}</span>
    </label>

    <!-- Buttons -->
    <div class="flex items-center gap-3 w-full sm:w-auto">
      <button
        onclick={oncancel}
        class="flex-1 sm:flex-none px-6 py-3 rounded-2xl text-xs font-bold text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors cursor-pointer flex items-center justify-center gap-1.5"
      >
        <X class="w-4 h-4" />
        <span>{appState.t.btn_cancel}</span>
      </button>

      <button
        onclick={handleDownload}
        disabled={!activeOption}
        class="flex-1 sm:flex-none px-8 py-3 rounded-2xl text-xs font-bold text-white shadow-xl transition-transform hover:scale-[1.02] active:scale-[0.98] cursor-pointer flex items-center justify-center gap-2"
        style="background: linear-gradient(135deg, {appState.accentColorHex}, #ef4444);"
      >
        <Download class="w-4 h-4" />
        <span>{appState.t.btn_download_now}</span>
      </button>
    </div>
  </div>
</div>
