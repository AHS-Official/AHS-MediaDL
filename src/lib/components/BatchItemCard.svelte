<script lang="ts">
  import { appState } from '$lib/stores/appState.svelte';
  import type { MediaInspection } from '$lib/types';
  import { 
    extractQualityOptions, 
    type FormattedQualityOption 
  } from '$lib/utils';
  import { 
    Video, 
    Music, 
    Download, 
    X, 
    Loader2, 
    AlertCircle, 
    Check, 
    Clock, 
    RotateCcw,
    Layers
  } from '@lucide/svelte';

  export interface BatchItemData {
    id: string;
    url: string;
    domain: string;
    status: 'pending' | 'inspecting' | 'ready' | 'error' | 'downloading';
    errorMsg?: string;
    inspection?: MediaInspection;
    isAudioOnly: boolean;
    selectedOption?: FormattedQualityOption;
  }

  interface Props {
    item: BatchItemData;
    onremove: (id: string) => void;
    onretry: (id: string) => void;
    ondownload: (id: string) => void;
    onchangequality: (id: string, option: FormattedQualityOption) => void;
    onchangemode: (id: string, isAudio: boolean) => void;
  }

  let { 
    item, 
    onremove, 
    onretry, 
    ondownload, 
    onchangequality,
    onchangemode 
  }: Props = $props();

  let options = $derived(
    item.inspection 
      ? extractQualityOptions(item.inspection) 
      : { videoOptions: [], audioOptions: [] }
  );

  let currentOptions = $derived(
    item.isAudioOnly ? options.audioOptions : options.videoOptions
  );

  function getDomainBadgeColor(domain: string): string {
    if (domain.includes('youtube')) return 'bg-red-500/15 text-red-600 dark:text-red-400 border-red-500/30';
    if (domain.includes('tiktok')) return 'bg-pink-500/15 text-pink-600 dark:text-pink-400 border-pink-500/30';
    if (domain.includes('instagram')) return 'bg-purple-500/15 text-purple-600 dark:text-purple-400 border-purple-500/30';
    if (domain.includes('facebook')) return 'bg-blue-500/15 text-blue-600 dark:text-blue-400 border-blue-500/30';
    if (domain.includes('soundcloud')) return 'bg-orange-500/15 text-orange-600 dark:text-orange-400 border-orange-500/30';
    return 'bg-slate-500/15 text-slate-600 dark:text-slate-400 border-slate-500/30';
  }
</script>

<div class="w-full bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-4 shadow-md transition-all duration-300 hover:shadow-lg">
  {#if item.status === 'pending' || item.status === 'inspecting'}
    <!-- Loading / Inspecting Skeleton Card -->
    <div class="flex items-center gap-4">
      <div class="w-28 h-20 rounded-xl bg-slate-100 dark:bg-slate-800/80 shrink-0 flex items-center justify-center animate-pulse">
        {#if item.status === 'inspecting'}
          <Loader2 class="w-6 h-6 text-orange-500 animate-spin" />
        {:else}
          <Clock class="w-6 h-6 text-slate-400" />
        {/if}
      </div>

      <div class="flex-1 min-w-0 space-y-2">
        <div class="flex items-center gap-2">
          <span class="text-[10px] font-mono px-2 py-0.5 rounded-md border {getDomainBadgeColor(item.domain)}">
            {item.domain}
          </span>
          <span class="text-xs font-semibold text-slate-600 dark:text-slate-300">
            {item.status === 'inspecting' ? appState.t.batch_inspecting : appState.t.batch_queued}
          </span>
        </div>
        <p class="text-xs font-mono text-slate-400 truncate dir-ltr text-left" title={item.url}>
          {item.url}
        </p>
      </div>

      <button
        onclick={() => onremove(item.id)}
        class="p-2 text-slate-400 hover:text-red-500 hover:bg-slate-100 dark:hover:bg-slate-800 rounded-xl transition-colors cursor-pointer"
        title={appState.t.batch_remove_item}
      >
        <X class="w-4 h-4" />
      </button>
    </div>

  {:else if item.status === 'error'}
    <!-- Error Card with Retry -->
    <div class="flex items-center justify-between gap-4 p-2 bg-red-50/50 dark:bg-red-950/20 rounded-xl">
      <div class="flex items-center gap-3 min-w-0">
        <div class="w-10 h-10 rounded-xl bg-red-500/10 text-red-500 flex items-center justify-center shrink-0">
          <AlertCircle class="w-5 h-5" />
        </div>
        <div class="min-w-0">
          <p class="text-xs font-bold text-red-600 dark:text-red-400">{appState.t.batch_inspect_failed}</p>
          <p class="text-[11px] text-slate-500 dark:text-slate-400 truncate dir-ltr text-left" title={item.url}>
            {item.url}
          </p>
          {#if item.errorMsg}
            <p class="text-[10px] text-red-500/90 truncate max-w-md">{item.errorMsg}</p>
          {/if}
        </div>
      </div>

      <div class="flex items-center gap-1.5 shrink-0">
        <button
          onclick={() => onretry(item.id)}
          class="px-3 py-1.5 bg-red-500/10 hover:bg-red-500/20 text-red-600 dark:text-red-400 rounded-xl text-xs font-bold flex items-center gap-1 transition-colors cursor-pointer"
        >
          <RotateCcw class="w-3.5 h-3.5" />
          <span>{appState.t.btn_retry}</span>
        </button>
        <button
          onclick={() => onremove(item.id)}
          class="p-2 text-slate-400 hover:text-red-500 rounded-xl transition-colors cursor-pointer"
          title={appState.t.batch_remove_item}
        >
          <X class="w-4 h-4" />
        </button>
      </div>
    </div>

  {:else if item.status === 'ready' && item.inspection}
    <!-- Ready Video Card (ReClip Style) -->
    <div class="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4">
      <!-- Media info -->
      <div class="flex items-center gap-3.5 min-w-0 flex-1">
        <!-- Thumbnail with Duration -->
        <div class="relative w-28 sm:w-32 aspect-video rounded-xl overflow-hidden bg-slate-100 dark:bg-slate-950 shrink-0 shadow-sm">
          {#if item.inspection.thumbnail}
            <img src={item.inspection.thumbnail} alt={item.inspection.title} class="w-full h-full object-cover" />
          {/if}
          {#if item.inspection.duration_string}
            <span class="absolute bottom-1 right-1 bg-black/85 text-white text-[10px] font-mono px-1.5 py-0.2 rounded font-bold">
              {item.inspection.duration_string}
            </span>
          {/if}
        </div>

        <!-- Title, Channel, and Domain Badge -->
        <div class="min-w-0 flex-1 space-y-1">
          <div class="flex items-center gap-2">
            <span class="text-[10px] font-mono px-2 py-0.5 rounded-md border {getDomainBadgeColor(item.domain)}">
              {item.domain}
            </span>
            {#if item.inspection.channel}
              <span class="text-xs text-slate-500 dark:text-slate-400 truncate max-w-[150px]">
                {item.inspection.channel}
              </span>
            {/if}
          </div>

          <h4 class="text-xs sm:text-sm font-bold text-slate-900 dark:text-white line-clamp-2 leading-tight" title={item.inspection.title}>
            {item.inspection.title}
          </h4>
        </div>
      </div>

      <!-- Controls: Mode toggle + Quality Selector + Action -->
      <div class="flex flex-wrap items-center gap-2 w-full sm:w-auto justify-end pt-2 sm:pt-0 border-t sm:border-t-0 border-slate-100 dark:border-slate-800">
        <!-- Video / Audio Toggle -->
        <div class="flex bg-slate-100 dark:bg-slate-950 p-1 rounded-xl border border-slate-200 dark:border-slate-800 text-[11px] font-bold">
          <button
            onclick={() => {
              onchangemode(item.id, false);
              if (options.videoOptions.length > 0) {
                onchangequality(item.id, options.videoOptions[0]);
              }
            }}
            class="px-2.5 py-1 rounded-lg transition-all cursor-pointer {
              !item.isAudioOnly 
                ? 'bg-white dark:bg-slate-800 text-slate-900 dark:text-white shadow-xs' 
                : 'text-slate-500 hover:text-slate-800 dark:hover:text-slate-200'
            }"
          >
            {appState.t.mode_video}
          </button>
          <button
            onclick={() => {
              onchangemode(item.id, true);
              if (options.audioOptions.length > 0) {
                onchangequality(item.id, options.audioOptions[0]);
              }
            }}
            class="px-2.5 py-1 rounded-lg transition-all cursor-pointer {
              item.isAudioOnly 
                ? 'bg-white dark:bg-slate-800 text-slate-900 dark:text-white shadow-xs' 
                : 'text-slate-500 hover:text-slate-800 dark:hover:text-slate-200'
            }"
          >
            {appState.t.mode_music}
          </button>
        </div>

        <!-- Quality Select Dropdown -->
        <select
          value={item.selectedOption?.id}
          onchange={(e) => {
            const targetId = (e.target as HTMLSelectElement).value;
            const chosen = currentOptions.find(o => o.id === targetId);
            if (chosen) onchangequality(item.id, chosen);
          }}
          class="bg-slate-50 dark:bg-slate-950 border border-slate-200 dark:border-slate-800 rounded-xl px-2.5 py-1.5 text-xs text-slate-800 dark:text-white font-medium focus:outline-none cursor-pointer"
        >
          {#each currentOptions as opt}
            <option value={opt.id}>
              {opt.id === 'v-best-available' ? appState.t.best_available_quality : opt.label} {opt.sizeStr ? `(${opt.sizeStr})` : ''}
            </option>
          {/each}
        </select>

        <!-- Download this item button -->
        <button
          onclick={() => ondownload(item.id)}
          class="px-4 py-2 rounded-xl text-xs font-bold text-white shadow-sm flex items-center gap-1.5 transition-transform hover:scale-105 cursor-pointer shrink-0"
          style="background: linear-gradient(135deg, {appState.accentColorHex}, #ef4444);"
          title={appState.t.batch_download_single}
        >
          <Download class="w-3.5 h-3.5" />
          <span>{appState.t.batch_download_single}</span>
        </button>

        <!-- Remove button -->
        <button
          onclick={() => onremove(item.id)}
          class="p-2 text-slate-400 hover:text-red-500 hover:bg-slate-100 dark:hover:bg-slate-800 rounded-xl transition-colors cursor-pointer"
          title={appState.t.btn_cancel}
        >
          <X class="w-4 h-4" />
        </button>
      </div>
    </div>

  {:else if item.status === 'downloading'}
    <!-- Already queued for download -->
    <div class="flex items-center justify-between gap-4 p-2 bg-emerald-50/50 dark:bg-emerald-950/20 rounded-xl">
      <div class="flex items-center gap-3 min-w-0">
        <div class="w-9 h-9 rounded-xl bg-emerald-500/10 text-emerald-500 flex items-center justify-center shrink-0">
          <Check class="w-5 h-5 stroke-[2.5]" />
        </div>
        <div class="min-w-0">
          <p class="text-xs font-bold text-emerald-600 dark:text-emerald-400 truncate">
            {item.inspection?.title || item.url}
          </p>
          <span class="text-[11px] text-slate-500 dark:text-slate-400">
            {appState.t.batch_added_success}
          </span>
        </div>
      </div>

      <button
        onclick={() => onremove(item.id)}
        class="p-2 text-slate-400 hover:text-slate-600 rounded-xl transition-colors cursor-pointer"
      >
        <X class="w-4 h-4" />
      </button>
    </div>
  {/if}
</div>
