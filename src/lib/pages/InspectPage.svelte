<script lang="ts">
  import { invoke } from '@tauri-apps/api/core';
  import { appState } from '$lib/stores/appState.svelte';
  import type { MediaInspection } from '$lib/types';
  import InlineMediaCard from '$lib/components/InlineMediaCard.svelte';
  import InlinePlaylistCard from '$lib/components/InlinePlaylistCard.svelte';
  import BatchItemCard, { type BatchItemData } from '$lib/components/BatchItemCard.svelte';
  import { 
    extractDomain, 
    parseBatchUrls, 
    runDomainAwareBatchInspection 
  } from '$lib/batchScheduler';
  import { 
    extractQualityOptions, 
    sortAndPrioritizeSubtitles, 
    type FormattedQualityOption 
  } from '$lib/utils';
  import { 
    Link, 
    Clipboard, 
    Loader2, 
    Sparkles, 
    Layers, 
    Download,
    X,
    Trash2,
    Video,
    Music,
    SlidersHorizontal,
    Check
  } from '@lucide/svelte';

  // Single mode states
  let isBatchMode = $state(false);
  let hasSingleResult = $derived(!!appState.inlineInspection);
  let isSingleLoading = $derived(appState.inspectLoading);

  // Batch mode states
  let batchUrlsText = $state('');
  let batchItems = $state<BatchItemData[]>([]);
  let isBatchFetching = $state(false);
  let batchDefaultIsAudio = $state(false);
  let batchGlobalQuality = $state<'individual' | '1080' | '720' | '480' | 'mp3'>('individual');

  let hasBatchItems = $derived(batchItems.length > 0);
  let isShiftedUp = $derived(
    (!isBatchMode && (hasSingleResult || isSingleLoading)) ||
    (isBatchMode && (hasBatchItems || isBatchFetching))
  );

  let readyBatchCount = $derived(
    batchItems.filter(i => i.status === 'ready').length
  );

  async function handlePasteSingle() {
    try {
      const text = await navigator.clipboard.readText();
      if (text) {
        appState.inspectInputUrl = text.trim();
      }
    } catch {
      // Fallback
    }
  }

  async function handlePasteBatch() {
    try {
      const text = await navigator.clipboard.readText();
      if (text) {
        batchUrlsText = batchUrlsText ? `${batchUrlsText}\n${text.trim()}` : text.trim();
      }
    } catch {
      // Fallback
    }
  }

  function handleInspectSingle() {
    const url = appState.inspectInputUrl.trim();
    if (!url) return;
    appState.requestInspect(url);
  }

  function handleCancelSingle() {
    appState.clearInspection();
  }

  // Batch Mode Handlers
  async function handleStartBatchFetch() {
    const urls = parseBatchUrls(batchUrlsText);
    if (urls.length === 0) return;

    // Create initial placeholder cards
    const initialItems: BatchItemData[] = urls.map(url => ({
      id: `${Date.now()}-${Math.random().toString(36).substring(2, 7)}`,
      url,
      domain: extractDomain(url),
      status: 'pending',
      isAudioOnly: batchDefaultIsAudio,
    }));

    batchItems = initialItems;
    isBatchFetching = true;
    batchUrlsText = '';

    await runDomainAwareBatchInspection(
      batchItems,
      batchDefaultIsAudio,
      (id) => {
        const item = batchItems.find(i => i.id === id);
        if (item) item.status = 'inspecting';
      },
      (id, inspection) => {
        const item = batchItems.find(i => i.id === id);
        if (item) {
          item.status = 'ready';
          item.inspection = inspection;
          const { videoOptions, audioOptions } = extractQualityOptions(inspection);
          if (item.isAudioOnly) {
            item.selectedOption = audioOptions.find(o => o.container === appState.settings.audio_container) || audioOptions.find(o => o.container === 'mp3') || audioOptions[0];
          } else {
            item.selectedOption = videoOptions.find(o => o.height === 1080) || videoOptions[0];
          }
        }
      },
      (id, err) => {
        const item = batchItems.find(i => i.id === id);
        if (item) {
          item.status = 'error';
          item.errorMsg = err;
        }
      }
    );

    isBatchFetching = false;
  }

  function handleRemoveBatchItem(id: string) {
    batchItems = batchItems.filter(i => i.id !== id);
  }

  async function handleRetryBatchItem(id: string) {
    const item = batchItems.find(i => i.id === id);
    if (!item) return;

    item.status = 'inspecting';
    item.errorMsg = undefined;

    try {
      const data = await invoke<MediaInspection>('inspect_media_url', { url: item.url });
      item.status = 'ready';
      item.inspection = data;
      const { videoOptions, audioOptions } = extractQualityOptions(data);
      item.selectedOption = item.isAudioOnly
        ? (audioOptions.find(o => o.container === appState.settings.audio_container) || audioOptions[0])
        : (videoOptions.find(o => o.height === 1080) || videoOptions[0]);
    } catch (e: any) {
      item.status = 'error';
      item.errorMsg = String(e);
    }
  }

  function getSubForBatchItem(item: BatchItemData): { embedSubs: boolean; subLang?: string } {
    if (item.isAudioOnly || !appState.settings.embed_subtitles || !item.inspection?.subtitles?.length) {
      return { embedSubs: false, subLang: undefined };
    }
    const { recommendedTrack } = sortAndPrioritizeSubtitles(
      item.inspection.subtitles,
      appState.settings.primary_sub_lang || 'ar',
      appState.settings.secondary_sub_lang || 'en',
      item.inspection.language,
      appState.isRtl
    );
    if (recommendedTrack) {
      return { embedSubs: true, subLang: recommendedTrack.lang };
    }
    return { embedSubs: false, subLang: undefined };
  }

  function handleDownloadSingleBatchItem(id: string) {
    const item = batchItems.find(i => i.id === id);
    if (!item || !item.inspection || !item.selectedOption) return;

    const { embedSubs, subLang } = getSubForBatchItem(item);

    const payload = {
      id: `${Date.now()}-${item.id}`,
      url: item.url,
      title: item.inspection.title,
      thumbnail: item.inspection.thumbnail,
      format_code: item.selectedOption.formatCode,
      is_audio_only: item.isAudioOnly,
      container: item.isAudioOnly ? item.selectedOption.container : appState.settings.video_container,
      save_path: appState.settings.last_save_dir || 'Downloads',
      embed_subtitles: embedSubs,
      sub_lang: subLang,
      speed_limit: appState.settings.speed_limit_type === 'custom' ? appState.settings.speed_limit_value : undefined,
      duration: item.inspection.duration_string || undefined,
    };

    appState.startDownload(payload);
    item.status = 'downloading';
  }

  function handleChangeBatchItemQuality(id: string, option: FormattedQualityOption) {
    const item = batchItems.find(i => i.id === id);
    if (item) {
      item.selectedOption = option;
    }
  }

  function handleChangeBatchItemMode(id: string, isAudio: boolean) {
    const item = batchItems.find(i => i.id === id);
    if (item && item.inspection) {
      item.isAudioOnly = isAudio;
      const { videoOptions, audioOptions } = extractQualityOptions(item.inspection);
      item.selectedOption = isAudio
        ? (audioOptions.find(o => o.container === appState.settings.audio_container) || audioOptions[0])
        : (videoOptions.find(o => o.height === 1080) || videoOptions[0]);
    }
  }

  function handleApplyGlobalQuality(override: 'individual' | '1080' | '720' | '480' | 'mp3') {
    batchGlobalQuality = override;
    if (override === 'individual') return;

    for (const item of batchItems) {
      if (item.status === 'ready' && item.inspection) {
        const { videoOptions, audioOptions } = extractQualityOptions(item.inspection);
        if (override === 'mp3') {
          item.isAudioOnly = true;
          item.selectedOption = audioOptions.find(o => o.container === 'mp3') || audioOptions[0];
        } else {
          item.isAudioOnly = false;
          const h = parseInt(override);
          item.selectedOption = videoOptions.find(o => o.height === h) || videoOptions[0];
        }
      }
    }
  }

  function handleDownloadAllBatch() {
    const readyItems = batchItems.filter(i => i.status === 'ready' && i.inspection && i.selectedOption);
    if (readyItems.length === 0) return;

    for (const item of readyItems) {
      const { embedSubs, subLang } = getSubForBatchItem(item);

      const payload = {
        id: `${Date.now()}-${item.id}`,
        url: item.url,
        title: item.inspection!.title,
        thumbnail: item.inspection!.thumbnail,
        format_code: item.selectedOption!.formatCode,
        is_audio_only: item.isAudioOnly,
        container: item.isAudioOnly ? item.selectedOption!.container : appState.settings.video_container,
        save_path: appState.settings.last_save_dir || 'Downloads',
        embed_subtitles: embedSubs,
        sub_lang: subLang,
        speed_limit: appState.settings.speed_limit_type === 'custom' ? appState.settings.speed_limit_value : undefined,
        duration: item.inspection!.duration_string || undefined,
      };
      appState.startDownload(payload);
      item.status = 'downloading';
    }

    appState.currentTab = 'downloads';
  }

  function handleClearAllBatch() {
    batchItems = [];
    batchUrlsText = '';
  }
</script>

<div class="h-full overflow-y-auto px-4 sm:px-8 py-6 transition-all duration-500 ease-out flex flex-col items-center {
  isShiftedUp ? 'justify-start pt-4' : 'justify-center'
}">
  <div class="w-full max-w-3xl space-y-6 transition-all duration-500 ease-out">
    <!-- Header Hero -->
    <div class="text-center space-y-2 transition-all duration-500 {
      isShiftedUp ? 'opacity-90 scale-95' : 'scale-100'
    }">
      <div 
        class="w-12 h-12 rounded-2xl mx-auto flex items-center justify-center shadow-lg transition-transform duration-300 hover:scale-105"
        style="background: linear-gradient(135deg, {appState.accentColorHex}, #ef4444);"
      >
        <Link class="w-6 h-6 text-white" />
      </div>
      <h2 class="text-xl font-black text-slate-900 dark:text-white tracking-tight">{appState.t.nav_inspect}</h2>
      {#if !isShiftedUp}
        <p class="text-xs text-slate-500 dark:text-slate-400 max-w-md mx-auto transition-opacity duration-300">
          {appState.t.inspect_hero_desc}
        </p>
      {/if}
    </div>

    <!-- Toggle Mode: Single vs Batch -->
    {#if !hasSingleResult && !isSingleLoading && !hasBatchItems}
      <div class="flex items-center justify-center gap-3 text-xs animate-in fade-in duration-300">
        <button
          onclick={() => isBatchMode = false}
          class="px-4 py-2 rounded-xl font-bold transition-all cursor-pointer {
            !isBatchMode 
              ? 'bg-slate-200 dark:bg-slate-800 text-slate-900 dark:text-white shadow-sm' 
              : 'text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-slate-200'
          }"
        >
          {appState.t.mode_single_tab}
        </button>
        <button
          onclick={() => isBatchMode = true}
          class="px-4 py-2 rounded-xl font-bold transition-all cursor-pointer {
            isBatchMode 
              ? 'bg-slate-200 dark:bg-slate-800 text-slate-900 dark:text-white shadow-sm' 
              : 'text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-slate-200'
          }"
        >
          <Layers class="w-3.5 h-3.5 inline mr-1" />
          {appState.t.mode_batch_tab}
        </button>
      </div>
    {/if}

    <!-- ──────────────────────── SINGLE MODE ──────────────────────── -->
    {#if !isBatchMode}
      <div class="bg-white dark:bg-slate-900/90 border border-slate-200 dark:border-slate-800 rounded-3xl p-4 sm:p-5 shadow-xl space-y-4 transition-all duration-300">
        <div class="flex gap-2">
          <input
            type="text"
            bind:value={appState.inspectInputUrl}
            onkeydown={(e) => { 
              if (e.key === 'Enter') { 
                e.preventDefault(); 
                handleInspectSingle(); 
              } 
            }}
            placeholder={appState.t.url_placeholder}
            class="flex-1 bg-slate-50 dark:bg-slate-950 border border-slate-200 dark:border-slate-800 rounded-2xl px-4 py-3.5 text-xs text-slate-900 dark:text-white placeholder-slate-400 dark:placeholder-slate-500 focus:outline-none focus:border-orange-500 font-mono transition-colors"
            style="focus:border-color: {appState.accentColorHex};"
          />

          {#if appState.inspectInputUrl}
            <button
              onclick={() => appState.inspectInputUrl = ''}
              class="px-3 bg-slate-100 dark:bg-slate-800 hover:bg-slate-200 dark:hover:bg-slate-700 rounded-2xl text-xs text-slate-500 hover:text-slate-800 dark:hover:text-white flex items-center justify-center transition-colors cursor-pointer"
              title={appState.t.clear_field}
            >
              <X class="w-4 h-4" />
            </button>
          {/if}

          <button
            onclick={handlePasteSingle}
            class="px-4 py-3 bg-slate-100 dark:bg-slate-800 hover:bg-slate-200 dark:hover:bg-slate-700 rounded-2xl text-xs font-bold text-slate-700 dark:text-slate-300 flex items-center gap-1.5 transition-colors cursor-pointer shrink-0"
            title={appState.t.paste_tooltip}
          >
            <Clipboard class="w-4 h-4" />
            <span class="hidden sm:inline">{appState.t.paste_btn}</span>
          </button>
        </div>

        <button
          onclick={handleInspectSingle}
          disabled={isSingleLoading || !appState.inspectInputUrl.trim()}
          class="w-full py-3.5 rounded-2xl text-xs font-bold text-white shadow-lg flex items-center justify-center gap-2 transition-all hover:scale-[1.01] active:scale-[0.99] disabled:opacity-50 cursor-pointer"
          style="background: linear-gradient(135deg, {appState.accentColorHex}, #ef4444);"
        >
          {#if isSingleLoading}
            <Loader2 class="w-4 h-4 animate-spin" />
            <span>{appState.t.inspecting_status}</span>
          {:else}
            <Sparkles class="w-4 h-4" />
            <span>{appState.t.btn_inspect} {appState.t.inspect_press_enter}</span>
          {/if}
        </button>
      </div>

      <!-- Single Mode Loading Skeleton -->
      {#if isSingleLoading}
        <div class="w-full max-w-3xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-3xl p-6 shadow-xl space-y-4 animate-pulse">
          <div class="flex items-center gap-3">
            <Loader2 class="w-5 h-5 text-orange-500 animate-spin" />
            <span class="text-xs font-bold text-slate-700 dark:text-slate-300">
              {appState.t.inspecting_connecting}
            </span>
          </div>
          <div class="flex gap-4">
            <div class="w-36 h-24 bg-slate-200 dark:bg-slate-800 rounded-2xl shrink-0"></div>
            <div class="flex-1 space-y-3 py-2">
              <div class="h-4 bg-slate-200 dark:bg-slate-800 rounded-lg w-3/4"></div>
              <div class="h-3 bg-slate-200 dark:bg-slate-800 rounded-lg w-1/2"></div>
              <div class="h-3 bg-slate-200 dark:bg-slate-800 rounded-lg w-1/4"></div>
            </div>
          </div>
        </div>
      {/if}

      <!-- Single Result Presentation -->
      {#if appState.inlineInspection && !isSingleLoading}
        {#if appState.inlineInspection.is_playlist}
          <InlinePlaylistCard inspection={appState.inlineInspection} oncancel={handleCancelSingle} />
        {:else}
          <InlineMediaCard inspection={appState.inlineInspection} oncancel={handleCancelSingle} />
        {/if}
      {/if}

    <!-- ──────────────────────── BATCH MODE ──────────────────────── -->
    {:else}
      <!-- Multi-link Textarea Box (Shown if not yet fetched or can add more) -->
      {#if !hasBatchItems}
        <div class="bg-white dark:bg-slate-900/90 border border-slate-200 dark:border-slate-800 rounded-3xl p-5 shadow-xl space-y-4 transition-colors">
          <div class="flex items-center justify-between">
            <span class="text-xs font-bold text-slate-800 dark:text-slate-200 flex items-center gap-1.5">
              <Layers class="w-4 h-4 text-orange-500" />
              <span>{appState.t.batch_input_label}</span>
            </span>

            <button
              onclick={handlePasteBatch}
              class="px-3 py-1.5 bg-slate-100 dark:bg-slate-800 hover:bg-slate-200 dark:hover:bg-slate-700 rounded-xl text-xs font-bold text-slate-700 dark:text-slate-300 flex items-center gap-1 transition-colors cursor-pointer"
            >
              <Clipboard class="w-3.5 h-3.5" />
              <span>{appState.t.paste_tooltip}</span>
            </button>
          </div>

          <textarea
            bind:value={batchUrlsText}
            rows={5}
            placeholder={appState.t.batch_paste_placeholder}
            class="w-full bg-slate-50 dark:bg-slate-950 border border-slate-200 dark:border-slate-800 rounded-2xl p-4 text-xs text-slate-900 dark:text-white placeholder-slate-400 dark:placeholder-slate-500 focus:outline-none focus:border-orange-500 font-mono resize-none leading-relaxed"
          ></textarea>

          <!-- Pre-fetch settings: Video vs Audio default -->
          <div class="flex items-center justify-between pt-1">
            <div class="flex items-center gap-2">
              <span class="text-xs font-semibold text-slate-500 dark:text-slate-400">
                {appState.t.batch_default_mode}
              </span>
              <div class="flex bg-slate-100 dark:bg-slate-950 p-1 rounded-xl border border-slate-200 dark:border-slate-800 text-xs font-bold">
                <button
                  onclick={() => batchDefaultIsAudio = false}
                  class="px-3 py-1 rounded-lg transition-all cursor-pointer {
                    !batchDefaultIsAudio 
                      ? 'bg-white dark:bg-slate-800 text-slate-900 dark:text-white shadow-xs' 
                      : 'text-slate-500 hover:text-slate-800 dark:hover:text-slate-200'
                  }"
                >
                  <Video class="w-3.5 h-3.5 inline mr-1 text-orange-500" />
                  {appState.t.mode_video} (MP4)
                </button>
                <button
                  onclick={() => batchDefaultIsAudio = true}
                  class="px-3 py-1 rounded-lg transition-all cursor-pointer {
                    batchDefaultIsAudio 
                      ? 'bg-white dark:bg-slate-800 text-slate-900 dark:text-white shadow-xs' 
                      : 'text-slate-500 hover:text-slate-800 dark:hover:text-slate-200'
                  }"
                >
                  <Music class="w-3.5 h-3.5 inline mr-1 text-emerald-500" />
                  {appState.t.mode_music} (MP3)
                </button>
              </div>
            </div>

            <button
              onclick={handleStartBatchFetch}
              disabled={!batchUrlsText.trim()}
              class="px-6 py-2.5 rounded-xl text-xs font-bold text-white shadow-md flex items-center gap-2 transition-transform hover:scale-105 disabled:opacity-50 cursor-pointer"
              style="background: linear-gradient(135deg, {appState.accentColorHex}, #ef4444);"
            >
              <Sparkles class="w-4 h-4" />
              <span>{appState.t.batch_fetch_btn}</span>
            </button>
          </div>
        </div>
      {/if}

      <!-- Batch Items List (Cards Grid like ReClip) -->
      {#if hasBatchItems}
        <!-- Top Toolbar for Batch Results -->
        <div class="w-full flex flex-col sm:flex-row items-start sm:items-center justify-between gap-3 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-4 shadow-md">
          <div class="flex items-center gap-2.5">
            <span class="w-3 h-3 rounded-full bg-emerald-500 animate-pulse"></span>
            <span class="text-xs font-bold text-slate-900 dark:text-white">
              {appState.t.ready_to_download} {readyBatchCount} {appState.t.of_total} {batchItems.length} {appState.t.videos_unit}
            </span>
            {#if isBatchFetching}
              <span class="text-[11px] text-orange-500 font-semibold flex items-center gap-1">
                <Loader2 class="w-3 h-3 animate-spin" />
                {appState.t.batch_parallel_note}
              </span>
            {/if}
          </div>

          <!-- Global quality preset & actions -->
          <div class="flex flex-wrap items-center gap-2 w-full sm:w-auto justify-end">
            <!-- Global Quality Override -->
            <div class="flex items-center gap-1.5 text-xs">
              <span class="text-slate-500 dark:text-slate-400">{appState.t.batch_global_quality}</span>
              <select
                value={batchGlobalQuality}
                onchange={(e) => handleApplyGlobalQuality((e.target as HTMLSelectElement).value as any)}
                class="bg-slate-50 dark:bg-slate-950 border border-slate-200 dark:border-slate-800 rounded-xl px-2.5 py-1.5 text-xs text-slate-800 dark:text-white font-medium focus:outline-none cursor-pointer"
              >
                <option value="individual">{appState.t.batch_quality_individual}</option>
                <option value="1080">1080p FHD {appState.t.for_all}</option>
                <option value="720">720p HD {appState.t.for_all}</option>
                <option value="480">480p SD {appState.t.for_all}</option>
                <option value="mp3">{appState.t.mode_music} MP3 {appState.t.for_all}</option>
              </select>
            </div>

            <button
              onclick={handleClearAllBatch}
              class="px-3 py-1.5 bg-slate-100 dark:bg-slate-800 hover:bg-slate-200 dark:hover:bg-slate-700 text-slate-600 dark:text-slate-300 rounded-xl text-xs font-bold flex items-center gap-1 transition-colors cursor-pointer"
              title={appState.t.batch_clear_all}
            >
              <Trash2 class="w-3.5 h-3.5" />
              <span>{appState.t.batch_clear_all}</span>
            </button>
          </div>
        </div>

        <!-- Cards List -->
        <div class="w-full space-y-3 pb-24">
          {#each batchItems as item (item.id)}
            <BatchItemCard
              {item}
              onremove={handleRemoveBatchItem}
              onretry={handleRetryBatchItem}
              ondownload={handleDownloadSingleBatchItem}
              onchangequality={handleChangeBatchItemQuality}
              onchangemode={handleChangeBatchItemMode}
            />
          {/each}
        </div>

        <!-- Sticky Bottom Floating Action Bar: Download All -->
        <div class="fixed bottom-6 left-1/2 -translate-x-1/2 z-40 w-full max-w-xl px-4 animate-in fade-in slide-in-from-bottom-5">
          <div class="bg-white/95 dark:bg-slate-900/95 backdrop-blur-md border border-slate-200 dark:border-slate-800 rounded-2xl p-3 shadow-2xl flex items-center justify-between gap-4">
            <div class="flex items-center gap-2 pr-2">
              <span class="w-2.5 h-2.5 rounded-full bg-orange-500"></span>
              <span class="text-xs font-bold text-slate-800 dark:text-slate-200">
                {readyBatchCount} {appState.t.videos_ready}
              </span>
            </div>

            <button
              onclick={handleDownloadAllBatch}
              disabled={readyBatchCount === 0}
              class="px-6 py-2.5 rounded-xl text-xs font-bold text-white shadow-lg flex items-center gap-2 transition-transform hover:scale-105 active:scale-95 disabled:opacity-50 cursor-pointer"
              style="background: linear-gradient(135deg, {appState.accentColorHex}, #ef4444);"
            >
              <Download class="w-4 h-4" />
              <span>{appState.t.batch_download_all} ({readyBatchCount})</span>
            </button>
          </div>
        </div>
      {/if}
    {/if}
  </div>
</div>
