<script lang="ts">
  import { appState } from '$lib/stores/appState.svelte';
  import packageJson from '../../../package.json';
  import { 
    Search, 
    Link2, 
    DownloadCloud, 
    History, 
    Settings, 
    Moon, 
    Sun, 
    Languages,
    Sparkles 
  } from '@lucide/svelte';

  const appVersion = packageJson.version;

  const navItems = [
    { id: 'search' as const, label: () => appState.t.nav_search, icon: Search },
    { id: 'inspect' as const, label: () => appState.t.nav_inspect, icon: Link2 },
    { id: 'downloads' as const, label: () => appState.t.nav_downloads, icon: DownloadCloud, badge: () => appState.activeTasks.filter(t => t.status === 'downloading').length },
    { id: 'history' as const, label: () => appState.t.nav_history, icon: History },
    { id: 'settings' as const, label: () => appState.t.nav_settings, icon: Settings },
  ];

  function toggleTheme() {
    const nextTheme = appState.settings.theme === 'dark' ? 'light' : 'dark';
    appState.updateSettings({ ...appState.settings, theme: nextTheme });
  }

  function toggleLang() {
    const nextLang = appState.settings.language === 'ar' ? 'en' : 'ar';
    appState.updateSettings({ ...appState.settings, language: nextLang });
  }
</script>

<aside class="w-64 h-screen bg-white dark:bg-slate-900 border-r border-slate-200 dark:border-slate-800 flex flex-col justify-between p-4 select-none transition-colors duration-200">
  <!-- Top: Logo & Title -->
  <div class="space-y-6">
    <div class="flex items-center gap-3 px-2 py-1">
      <div 
        class="w-10 h-10 rounded-xl flex items-center justify-center font-bold text-white shadow-lg transition-transform hover:scale-105"
        style="background: linear-gradient(135deg, {appState.accentColorHex}, #ef4444);"
      >
        <Sparkles class="w-5 h-5 text-white" />
      </div>
      <div>
        <h1 class="text-base font-bold text-slate-900 dark:text-white tracking-wide">AHS-MediaDL</h1>
        <p class="text-[11px] text-slate-500 dark:text-slate-400 font-medium font-mono tracking-wider">{appVersion}</p>
      </div>
    </div>

    <!-- Navigation List -->
    <nav class="space-y-1.5">
      {#each navItems as item}
        {@const Icon = item.icon}
        {@const isActive = appState.currentTab === item.id}
        {@const count = item.badge ? item.badge() : 0}

        <button
          onclick={() => appState.currentTab = item.id}
          class="w-full flex items-center justify-between px-3.5 py-2.5 rounded-xl font-medium text-sm transition-all duration-200 cursor-pointer {
            isActive 
              ? 'text-white shadow-md' 
              : 'text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800/60'
          }"
          style={isActive ? `background-color: ${appState.accentColorHex};` : ''}
        >
          <div class="flex items-center gap-3">
            <Icon class="w-4 h-4 shrink-0" />
            <span>{item.label()}</span>
          </div>

          {#if count > 0}
            <span class="px-2 py-0.5 text-xs font-bold rounded-full bg-white/20 text-white animate-pulse">
              {count}
            </span>
          {/if}
        </button>
      {/each}
    </nav>
  </div>

  <!-- Bottom: Quick Toggles (Removed yellow engine box cleanly) -->
  <div class="space-y-3 pt-4 border-t border-slate-200 dark:border-slate-800/80">
    <div class="flex items-center justify-between gap-2 px-1">
      <!-- Language Button -->
      <button
        onclick={toggleLang}
        class="flex-1 flex items-center justify-center gap-1.5 py-2 px-2.5 rounded-lg text-xs font-semibold bg-slate-100 dark:bg-slate-800/80 hover:bg-slate-200 dark:hover:bg-slate-700/80 text-slate-700 dark:text-slate-300 transition-colors cursor-pointer"
        title={appState.isRtl ? 'تغيير اللغة' : 'Change Language'}
      >
        <Languages class="w-3.5 h-3.5" />
        <span>{appState.lang === 'ar' ? 'English' : 'العربية'}</span>
      </button>

      <!-- Theme Button -->
      <button
        onclick={toggleTheme}
        class="flex items-center justify-center p-2 rounded-lg text-xs font-semibold bg-slate-100 dark:bg-slate-800/80 hover:bg-slate-200 dark:hover:bg-slate-700/80 text-slate-700 dark:text-slate-300 transition-colors cursor-pointer"
        title={appState.isRtl ? 'تغيير المظهر' : 'Toggle Theme'}
      >
        {#if appState.settings.theme === 'dark'}
          <Sun class="w-4 h-4 text-amber-400" />
        {:else}
          <Moon class="w-4 h-4 text-indigo-500" />
        {/if}
      </button>
    </div>
  </div>
</aside>
