<script lang="ts">
  import { appState } from '$lib/stores/appState.svelte';
  import { invoke } from '@tauri-apps/api/core';
  import type { SearchResultItem } from '$lib/types';
  import { 
    Search, 
    Loader2, 
    SlidersHorizontal, 
    Sparkles, 
    Clock, 
    Trash2, 
    Flame,
    Music,
    Radio,
    Code,
    GraduationCap,
    Gamepad2
  } from '@lucide/svelte';

  let searchQuery = $state('');
  let isSearching = $state(false);
  let results = $state<SearchResultItem[]>([]);
  let hasSearched = $state(false);
  let recentSearches = $state<string[]>([]);

  $effect(() => {
    try {
      const saved = localStorage.getItem('ahs_recent_searches');
      if (saved) {
        recentSearches = JSON.parse(saved);
      }
    } catch {
      // Ignore
    }
  });

  let categories = $derived([
    { label: appState.isRtl ? 'موسيقى وأغاني' : 'Music & Songs', query: appState.isRtl ? 'أجمل أغاني 2026' : 'Top Songs 2026', icon: Music },
    { label: appState.isRtl ? 'بودكاست' : 'Podcasts', query: appState.isRtl ? 'بودكاست عربي مميز' : 'Popular Podcasts', icon: Radio },
    { label: appState.isRtl ? 'برمجة وتقنية' : 'Coding & Tech', query: appState.isRtl ? 'تعلم البرمجة والذكاء الاصطناعي' : 'Coding & AI Tutorials', icon: Code },
    { label: appState.isRtl ? 'شروحات وتعليم' : 'Education', query: appState.isRtl ? 'دروس تعليمية' : 'Educational lessons', icon: GraduationCap },
    { label: appState.isRtl ? 'ألعاب وجيمينج' : 'Gaming', query: 'Gaming highlights', icon: Gamepad2 },
  ]);

  function addRecentSearch(query: string) {
    const q = query.trim();
    if (!q) return;
    const next = [q, ...recentSearches.filter(s => s !== q)].slice(0, 8);
    recentSearches = next;
    try {
      localStorage.setItem('ahs_recent_searches', JSON.stringify(next));
    } catch {
      // Ignore
    }
  }

  function clearRecentSearches() {
    recentSearches = [];
    localStorage.removeItem('ahs_recent_searches');
  }

  async function handleSearch(queryToSearch?: string) {
    const q = (queryToSearch || searchQuery).trim();
    if (!q) return;

    // Check if the input is a media URL:
    const isUrl = q.startsWith('http://') || q.startsWith('https://') || q.includes('youtu.be') || q.includes('youtube.com') || q.includes('tiktok.com') || q.includes('instagram.com') || q.includes('fb.watch') || q.includes('facebook.com');
    if (isUrl) {
      appState.requestInspect(q);
      return;
    }

    searchQuery = q;
    isSearching = true;
    hasSearched = true;
    addRecentSearch(q);

    try {
      const items = await invoke<SearchResultItem[]>('search_youtube_media', { 
        query: q,
        limit: 24 
      });
      results = items;
    } catch (e: any) {
      alert(`${appState.isRtl ? 'خطأ في البحث:' : 'Search error:'} ${e}`);
    } finally {
      isSearching = false;
    }
  }

  function handleInspect(item: SearchResultItem) {
    appState.requestInspect(item.url);
  }
</script>

<div class="h-full flex flex-col p-8 overflow-y-auto space-y-6">
  <!-- Search Bar Header -->
  <div class="max-w-3xl mx-auto w-full space-y-3">
    <div class="text-center space-y-1 mb-6">
      <h2 class="text-2xl font-black text-slate-900 dark:text-white flex items-center justify-center gap-2">
        <Sparkles class="w-6 h-6 text-orange-400" />
        {appState.t.app_title}
      </h2>
      <p class="text-xs text-slate-500 dark:text-slate-400">{appState.t.app_subtitle}</p>
    </div>

    <!-- Search Input Box -->
    <form onsubmit={(e) => { e.preventDefault(); handleSearch(); }} class="relative flex items-center">
      <input
        type="text"
        bind:value={searchQuery}
        placeholder={appState.t.search_placeholder}
        class="w-full bg-white dark:bg-slate-900 border border-slate-300 dark:border-slate-700/80 rounded-2xl py-3.5 ps-5 pe-24 text-sm text-slate-900 dark:text-white placeholder-slate-400 dark:placeholder-slate-500 focus:outline-none shadow-lg transition-all"
        style="focus:border-color: {appState.accentColorHex};"
      />
      <button
        type="submit"
        disabled={isSearching}
        class="absolute end-2 px-5 py-2 rounded-xl text-xs font-bold text-white shadow-md flex items-center gap-1.5 transition-transform hover:scale-105 disabled:opacity-50 cursor-pointer"
        style="background-color: {appState.accentColorHex};"
      >
        {#if isSearching}
          <Loader2 class="w-3.5 h-3.5 animate-spin" />
        {:else}
          <Search class="w-3.5 h-3.5" />
        {/if}
        <span>{appState.t.btn_search}</span>
      </button>
    </form>
  </div>

  <!-- Search Results Grid -->
  {#if isSearching}
    <div class="flex-1 flex flex-col items-center justify-center py-16 space-y-3">
      <Loader2 class="w-10 h-10 animate-spin" style="color: {appState.accentColorHex};" />
      <p class="text-sm text-slate-500 dark:text-slate-400 font-medium">{appState.t.search_fetching}</p>
    </div>
  {:else if results.length > 0}
    <div class="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-4 pb-8">
      {#each results as item}
        <div class="bg-white dark:bg-slate-900/80 border border-slate-200 dark:border-slate-800 hover:border-slate-400 dark:hover:border-slate-700 rounded-2xl overflow-hidden shadow-md transition-all group flex flex-col">
          <!-- Thumbnail -->
          <div class="relative aspect-video bg-slate-100 dark:bg-slate-950 overflow-hidden">
            {#if item.thumbnail}
              <img 
                src={item.thumbnail} 
                alt={item.title} 
                class="w-full h-full object-cover group-hover:scale-105 transition-transform duration-300" 
              />
            {/if}
            {#if item.duration}
              <span class="absolute bottom-2 right-2 px-1.5 py-0.5 rounded text-[10px] font-mono font-bold bg-black/80 text-white">
                {item.duration}
              </span>
            {/if}
          </div>

          <!-- Video Details -->
          <div class="p-3.5 flex-1 flex flex-col justify-between gap-3">
            <div>
              <h4 class="text-xs font-bold text-slate-900 dark:text-white line-clamp-2 leading-relaxed" title={item.title}>
                {item.title}
              </h4>
              {#if item.channel}
                <p class="text-[11px] text-slate-500 dark:text-slate-400 mt-1 truncate">{item.channel}</p>
              {/if}
            </div>

            <!-- Download Button -->
            <button
              onclick={() => handleInspect(item)}
              class="w-full py-2 px-3 rounded-xl bg-slate-100 dark:bg-slate-800 hover:bg-slate-200 dark:hover:bg-slate-700 text-xs font-semibold text-slate-800 dark:text-white flex items-center justify-center gap-1.5 transition-colors cursor-pointer"
            >
              <SlidersHorizontal class="w-3.5 h-3.5 text-orange-400" />
              <span>{appState.t.search_download_options}</span>
            </button>
          </div>
        </div>
      {/each}
    </div>
  {:else if hasSearched}
    <div class="text-center py-16 text-slate-500 text-sm">
      {appState.t.search_no_results}
    </div>
  {:else}
    <!-- Modern Empty State (Replaces old generic cards with useful quick categories & recent history) -->
    <div class="max-w-2xl mx-auto py-8 space-y-6">
      
      <!-- Quick Categories -->
      <div class="space-y-3">
        <div class="flex items-center gap-2 text-xs font-bold text-slate-700 dark:text-slate-300">
          <Flame class="w-4 h-4 text-orange-500" />
          <span>{appState.t.search_suggestions}</span>
        </div>

        <div class="flex flex-wrap gap-2">
          {#each categories as cat}
            {@const Icon = cat.icon}
            <button
              onclick={() => handleSearch(cat.query)}
              class="flex items-center gap-2 px-3.5 py-2 rounded-xl text-xs font-semibold bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 hover:border-orange-500 dark:hover:border-orange-500 text-slate-700 dark:text-slate-300 shadow-sm transition-all hover:scale-105 cursor-pointer"
            >
              <Icon class="w-3.5 h-3.5 text-orange-500" />
              <span>{cat.label}</span>
            </button>
          {/each}
        </div>
      </div>

      <!-- Recent Searches -->
      {#if recentSearches.length > 0}
        <div class="space-y-3 pt-2">
          <div class="flex items-center justify-between text-xs font-bold text-slate-700 dark:text-slate-300">
            <div class="flex items-center gap-2">
              <Clock class="w-4 h-4 text-slate-400" />
              <span>{appState.t.search_recent}</span>
            </div>
            <button 
              onclick={clearRecentSearches}
              class="text-[11px] text-slate-400 hover:text-rose-400 flex items-center gap-1 cursor-pointer"
            >
              <Trash2 class="w-3 h-3" />
              <span>{appState.t.search_clear_history}</span>
            </button>
          </div>

          <div class="flex flex-wrap gap-2">
            {#each recentSearches as searchItem}
              <button
                onclick={() => handleSearch(searchItem)}
                class="px-3 py-1.5 rounded-lg text-xs font-medium bg-slate-100 dark:bg-slate-900/80 border border-slate-200 dark:border-slate-800 text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white hover:border-slate-400 dark:hover:border-slate-600 transition-colors cursor-pointer"
              >
                {searchItem}
              </button>
            {/each}
          </div>
        </div>
      {/if}
    </div>
  {/if}
</div>
