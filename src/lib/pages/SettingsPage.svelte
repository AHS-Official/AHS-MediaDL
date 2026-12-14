<script lang="ts">
  import { appState } from '$lib/stores/appState.svelte';
  import { invoke } from '@tauri-apps/api/core';
  import { open } from '@tauri-apps/plugin-dialog';
  import { 
    Settings, 
    Palette, 
    HardDrive, 
    Cpu, 
    RefreshCw, 
    FolderOpen, 
    Check, 
    Sliders, 
    Cookie,
    ListVideo
  } from '@lucide/svelte';

  let s = $derived(appState.settings);
  let isUpdatingYtdlp = $state(false);
  let updateStatusMessage = $state<string | null>(null);

  async function pickDirectory() {
    const selected = await open({
      directory: true,
      multiple: false,
      defaultPath: s.last_save_dir || undefined,
    });
    if (selected && typeof selected === 'string') {
      appState.updateSettings({ ...s, last_save_dir: selected });
    }
  }

  async function pickCookiesFile() {
    const selected = await open({
      multiple: false,
      directory: false,
      defaultPath: s.custom_cookies_path || undefined,
      filters: [{ name: appState.t.cookies_file_filter, extensions: ['txt'] }],
    });
    if (selected && typeof selected === 'string') {
      await appState.updateSettings({ ...s, cookies_type: 'none', custom_cookies_path: selected });
    }
  }

  async function handleUpdateYtdlp() {
    isUpdatingYtdlp = true;
    updateStatusMessage = null;
    try {
      const msg = await invoke<string>('update_ytdlp_tool');
      updateStatusMessage = msg;
      appState.toolStatus = await invoke('check_tools_status');
    } catch (e: any) {
      updateStatusMessage = `${appState.t.error_prefix} ${e}`;
    } finally {
      isUpdatingYtdlp = false;
    }
  }

  let isUpdatingFfmpeg = $state(false);
  let ffmpegStatusMessage = $state<string | null>(null);

  async function handleUpdateFfmpeg() {
    isUpdatingFfmpeg = true;
    ffmpegStatusMessage = null;
    try {
      const msg = await invoke<string>('update_ffmpeg_tool');
      ffmpegStatusMessage = msg;
      appState.toolStatus = await invoke('check_tools_status');
    } catch (e: any) {
      ffmpegStatusMessage = `${appState.t.error_prefix} ${e}`;
    } finally {
      isUpdatingFfmpeg = false;
    }
  }

  const accents: Array<'orange' | 'blue' | 'emerald' | 'purple' | 'rose'> = ['orange', 'blue', 'emerald', 'purple', 'rose'];
</script>

<div class="h-full flex flex-col p-8 overflow-y-auto space-y-6">
  <!-- Top Bar -->
  <div class="space-y-1">
    <h2 class="text-xl font-bold text-slate-900 dark:text-white flex items-center gap-2">
      <Settings class="w-5 h-5 text-orange-400" />
      {appState.t.settings_title}
    </h2>
    <p class="text-xs text-slate-500 dark:text-slate-400">{appState.t.settings_desc}</p>
  </div>

  <div class="grid grid-cols-1 md:grid-cols-2 gap-6 pb-12">
    <!-- General & Appearance Card -->
    <div class="bg-white dark:bg-slate-900/80 border border-slate-200 dark:border-slate-800 rounded-2xl p-5 space-y-4 shadow-sm transition-colors">
      <div class="flex items-center gap-2 text-sm font-bold text-slate-900 dark:text-white border-b border-slate-200 dark:border-slate-800 pb-3">
        <Palette class="w-4 h-4 text-orange-400" />
        <span>{appState.t.settings_general}</span>
      </div>

      <!-- Theme Selection -->
      <div class="space-y-1.5">
        <span class="text-xs font-semibold text-slate-700 dark:text-slate-300 block">{appState.t.theme_lbl}</span>
        <div class="grid grid-cols-3 gap-2">
          {#each [
            { id: 'dark', label: appState.t.theme_dark },
            { id: 'light', label: appState.t.theme_light },
            { id: 'auto', label: appState.t.theme_auto }
          ] as opt}
            <button
              onclick={() => appState.updateSettings({ ...s, theme: opt.id as any })}
              class="py-2 rounded-xl text-xs font-semibold border transition-all cursor-pointer {
                s.theme === opt.id
                  ? 'border-orange-500 bg-orange-500/15 text-orange-600 dark:text-white font-bold'
                  : 'border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-950/60 text-slate-600 dark:text-slate-400 hover:border-slate-300 dark:hover:border-slate-700'
              }"
            >
              {opt.label}
            </button>
          {/each}
        </div>
      </div>

      <!-- Accent Color Selection -->
      <div class="space-y-1.5">
        <span class="text-xs font-semibold text-slate-700 dark:text-slate-300 block">{appState.t.accent_lbl}</span>
        <div class="flex items-center gap-3">
          {#each accents as acc}
            {@const colorHex = 
              acc === 'blue' ? '#3b82f6' : 
              acc === 'emerald' ? '#10b981' : 
              acc === 'purple' ? '#a855f7' : 
              acc === 'rose' ? '#f43f5e' : '#f97316'}
            <button
              onclick={() => appState.updateSettings({ ...s, accent_theme: acc })}
              class="w-7 h-7 rounded-full flex items-center justify-center transition-transform hover:scale-110 cursor-pointer shadow-sm"
              style="background-color: {colorHex};"
              title={acc}
            >
              {#if s.accent_theme === acc}
                <Check class="w-4 h-4 text-white stroke-[3]" />
              {/if}
            </button>
          {/each}
        </div>
      </div>

      <!-- Language Selection -->
      <div class="space-y-1.5">
        <span class="text-xs font-semibold text-slate-700 dark:text-slate-300 block">{appState.t.language_lbl}</span>
        <div class="grid grid-cols-2 gap-2">
          <button
            onclick={() => appState.updateSettings({ ...s, language: 'ar' })}
            class="py-2 rounded-xl text-xs font-semibold border transition-all cursor-pointer {
              s.language === 'ar'
                ? 'border-orange-500 bg-orange-500/15 text-orange-600 dark:text-white font-bold'
                : 'border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-950/60 text-slate-600 dark:text-slate-400 hover:border-slate-300 dark:hover:border-slate-700'
            }"
          >
            العربية
          </button>
          <button
            onclick={() => appState.updateSettings({ ...s, language: 'en' })}
            class="py-2 rounded-xl text-xs font-semibold border transition-all cursor-pointer {
              s.language === 'en'
                ? 'border-orange-500 bg-orange-500/15 text-orange-600 dark:text-white font-bold'
                : 'border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-950/60 text-slate-600 dark:text-slate-400 hover:border-slate-300 dark:hover:border-slate-700'
            }"
          >
            English
          </button>
        </div>
      </div>
    </div>

    <!-- Downloads Directory & Storage Card -->
    <div class="bg-white dark:bg-slate-900/80 border border-slate-200 dark:border-slate-800 rounded-2xl p-5 space-y-4 shadow-sm transition-colors">
      <div class="flex items-center gap-2 text-sm font-bold text-slate-900 dark:text-white border-b border-slate-200 dark:border-slate-800 pb-3">
        <HardDrive class="w-4 h-4 text-emerald-400" />
        <span>{appState.t.settings_network}</span>
      </div>

      <!-- Save Directory -->
      <div class="space-y-1.5">
        <span class="text-xs font-semibold text-slate-700 dark:text-slate-300 block">{appState.t.save_dir_lbl}</span>
        <div class="flex gap-2">
          <input
            type="text"
            readonly
            value={s.last_save_dir}
            class="flex-1 bg-slate-50 dark:bg-slate-950 border border-slate-200 dark:border-slate-800 rounded-xl px-3 py-2 text-xs text-slate-800 dark:text-slate-300 font-mono truncate"
          />
          <button
            onclick={pickDirectory}
            class="px-3.5 py-2 bg-slate-100 dark:bg-slate-800 hover:bg-slate-200 dark:hover:bg-slate-700 rounded-xl text-xs font-medium text-slate-800 dark:text-white flex items-center gap-1.5 transition-colors cursor-pointer"
          >
            <FolderOpen class="w-3.5 h-3.5" />
            <span>{appState.t.btn_browse}</span>
          </button>
        </div>
      </div>

      <!-- Concurrency Slider -->
      <div class="space-y-1.5">
        <div class="flex justify-between text-xs font-semibold text-slate-700 dark:text-slate-300">
          <span>{appState.t.concurrency_lbl}</span>
          <span class="text-orange-500 font-mono font-bold">{s.concurrent_downloads}</span>
        </div>
        <input
          type="range"
          min="1"
          max="10"
          value={s.concurrent_downloads}
          onchange={(e) => appState.updateSettings({ ...s, concurrent_downloads: parseInt(e.currentTarget.value) })}
          class="w-full accent-orange-500 cursor-pointer"
        />
      </div>

      <!-- Download Speed Limit -->
      <div class="space-y-2 pt-2 border-t border-slate-100 dark:border-slate-800/80">
        <span class="text-xs font-semibold text-slate-700 dark:text-slate-300 block">{appState.t.speed_limit_type_lbl}</span>
        <select
          value={s.speed_limit_type}
          onchange={(e) => appState.updateSettings({ ...s, speed_limit_type: e.currentTarget.value as 'unlimited' | 'custom' })}
          class="w-full bg-slate-50 dark:bg-slate-950 border border-slate-200 dark:border-slate-800 rounded-xl px-3 py-2 text-xs text-slate-800 dark:text-white focus:outline-none focus:border-orange-500 cursor-pointer"
        >
          <option value="unlimited">{appState.t.speed_limit_unlimited}</option>
          <option value="custom">{appState.t.speed_limit_custom}</option>
        </select>
        {#if s.speed_limit_type === 'custom'}
          <div class="space-y-1">
            <label class="text-xs text-slate-600 dark:text-slate-400" for="speed-limit-value">{appState.t.speed_limit_value_lbl}</label>
            <div class="flex items-center gap-2">
              <input
                id="speed-limit-value"
                type="number"
                min="1"
                max="1000000"
                step="1"
                value={s.speed_limit_value}
                onchange={(e) => {
                  const value = Number.parseInt(e.currentTarget.value, 10);
                  if (Number.isInteger(value) && value > 0 && value <= 1000000) {
                    appState.updateSettings({ ...s, speed_limit_value: value });
                  }
                }}
                class="flex-1 bg-slate-50 dark:bg-slate-950 border border-slate-200 dark:border-slate-800 rounded-xl px-3 py-2 text-xs text-slate-800 dark:text-white font-mono"
              />
              <span class="text-xs text-slate-500">{appState.t.speed_limit_unit}</span>
            </div>
          </div>
        {:else}
          <p class="text-[11px] text-slate-500 dark:text-slate-400">{appState.t.speed_limit_help}</p>
        {/if}
      </div>

      <!-- Default Containers -->
      <div class="grid grid-cols-2 gap-3 pt-1">
        <div class="space-y-1">
          <span class="text-xs font-semibold text-slate-700 dark:text-slate-300 block">{appState.t.video_container_lbl}</span>
          <select
            value={s.video_container}
            onchange={(e) => appState.updateSettings({ ...s, video_container: e.currentTarget.value })}
            class="w-full bg-slate-50 dark:bg-slate-950 border border-slate-200 dark:border-slate-800 rounded-xl px-3 py-2 text-xs text-slate-800 dark:text-white focus:outline-none focus:border-orange-500 cursor-pointer"
          >
            <option value="mp4">{appState.t.opt_mp4_recommended}</option>
            <option value="mkv">MKV</option>
            <option value="webm">WebM</option>
          </select>
        </div>

        <div class="space-y-1">
          <span class="text-xs font-semibold text-slate-700 dark:text-slate-300 block">{appState.t.audio_container_lbl}</span>
          <select
            value={s.audio_container}
            onchange={(e) => appState.updateSettings({ ...s, audio_container: e.currentTarget.value })}
            class="w-full bg-slate-50 dark:bg-slate-950 border border-slate-200 dark:border-slate-800 rounded-xl px-3 py-2 text-xs text-slate-800 dark:text-white focus:outline-none focus:border-orange-500 cursor-pointer"
          >
            <option value="mp3">{appState.t.opt_mp3_compatible}</option>
            <option value="m4a">{appState.t.opt_m4a_pure}</option>
            <option value="wav">{appState.t.opt_wav_lossless}</option>
          </select>
        </div>
      </div>

      <!-- Subtitle Language Preferences -->
      <div class="space-y-2 pt-2 border-t border-slate-100 dark:border-slate-800/80">
        <span class="text-xs font-semibold text-slate-700 dark:text-slate-300 block">{appState.t.settings_media}</span>
        <div class="grid grid-cols-2 gap-3">
          <div class="space-y-1">
            <label for="primary-sub-language" class="text-[11px] text-slate-600 dark:text-slate-400">{appState.t.primary_sub_lang_lbl}</label>
            <input
              id="primary-sub-language"
              type="text"
              maxlength="16"
              spellcheck="false"
              value={s.primary_sub_lang}
              placeholder="ar"
              onchange={(e) => {
                const value = e.currentTarget.value.trim().toLowerCase().replace(/[^a-z0-9-]/g, '').slice(0, 16);
                if (value) appState.updateSettings({ ...s, primary_sub_lang: value });
                else e.currentTarget.value = s.primary_sub_lang;
              }}
              class="w-full bg-slate-50 dark:bg-slate-950 border border-slate-200 dark:border-slate-800 rounded-xl px-3 py-2 text-xs text-slate-800 dark:text-white font-mono"
            />
          </div>
          <div class="space-y-1">
            <label for="secondary-sub-language" class="text-[11px] text-slate-600 dark:text-slate-400">{appState.t.secondary_sub_lang_lbl}</label>
            <input
              id="secondary-sub-language"
              type="text"
              maxlength="16"
              spellcheck="false"
              value={s.secondary_sub_lang}
              placeholder="en"
              onchange={(e) => {
                const value = e.currentTarget.value.trim().toLowerCase().replace(/[^a-z0-9-]/g, '').slice(0, 16);
                if (value) appState.updateSettings({ ...s, secondary_sub_lang: value });
                else e.currentTarget.value = s.secondary_sub_lang;
              }}
              class="w-full bg-slate-50 dark:bg-slate-950 border border-slate-200 dark:border-slate-800 rounded-xl px-3 py-2 text-xs text-slate-800 dark:text-white font-mono"
            />
          </div>
        </div>
        <p class="text-[11px] text-slate-500 dark:text-slate-400">{appState.t.subtitle_lang_help}</p>
      </div>

      <!-- Mix Playlist Fetch Limit -->
      <div class="space-y-2 pt-2 border-t border-slate-100 dark:border-slate-800/80">
        <div class="flex items-center justify-between">
          <span class="text-xs font-semibold text-slate-700 dark:text-slate-300 flex items-center gap-1.5">
            <ListVideo class="w-3.5 h-3.5 text-orange-500" />
            {appState.t.mix_limit_title}
          </span>
          <span class="text-xs font-mono font-bold text-orange-500">
            {s.mix_playlist_limit_type === 'custom' ? `${s.mix_playlist_limit_value} ${appState.t.videos_unit}` : `${s.mix_playlist_limit_type} ${appState.t.videos_unit}`}
          </span>
        </div>
        <p class="text-[11px] text-slate-500 dark:text-slate-400">
          {appState.t.mix_limit_desc}
        </p>
        <div class="grid grid-cols-6 gap-1.5">
          {#each ['25', '50', '100', '200', '400', 'custom'] as opt}
            <button
              onclick={() => appState.updateSettings({ ...s, mix_playlist_limit_type: opt as any })}
              class="py-1.5 rounded-xl text-xs font-semibold border transition-all cursor-pointer {
                s.mix_playlist_limit_type === opt
                  ? 'border-orange-500 bg-orange-500/15 text-orange-600 dark:text-white font-bold'
                  : 'border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-950/60 text-slate-600 dark:text-slate-400 hover:border-slate-300 dark:hover:border-slate-700'
              }"
            >
              {opt === 'custom' ? appState.t.opt_custom : opt}
            </button>
          {/each}
        </div>
        {#if s.mix_playlist_limit_type === 'custom'}
          <div class="flex items-center gap-2 pt-1">
            <input
              type="number"
              min="1"
              max="5000"
              value={s.mix_playlist_limit_value}
              onchange={(e) => {
                const val = parseInt(e.currentTarget.value, 10);
                if (!isNaN(val) && val > 0) {
                  appState.updateSettings({ ...s, mix_playlist_limit_value: val });
                }
              }}
              placeholder={appState.t.mix_custom_placeholder}
              class="flex-1 bg-slate-50 dark:bg-slate-950 border border-slate-200 dark:border-slate-800 rounded-xl px-3 py-1.5 text-xs text-slate-800 dark:text-white focus:outline-none focus:border-orange-500 font-mono"
            />
            <span class="text-xs text-slate-500">{appState.t.videos_unit}</span>
          </div>
        {/if}
      </div>
    </div>

    <!-- OS Integration & Background Card -->
    <div class="bg-white dark:bg-slate-900/80 border border-slate-200 dark:border-slate-800 rounded-2xl p-5 space-y-4 shadow-sm transition-colors">
      <div class="flex items-center gap-2 text-sm font-bold text-slate-900 dark:text-white border-b border-slate-200 dark:border-slate-800 pb-3">
        <Sliders class="w-4 h-4 text-purple-400" />
        <span>{appState.t.system_integration_title}</span>
      </div>

      <!-- Download Notifications Toggle -->
      <label class="flex items-start justify-between gap-3 cursor-pointer">
        <div>
          <span class="text-xs font-bold text-slate-900 dark:text-white block">{appState.t.notifications_lbl}</span>
          <span class="text-[11px] text-slate-500 dark:text-slate-400 block mt-0.5">{appState.t.notifications_sub}</span>
        </div>
        <input
          type="checkbox"
          checked={s.notifications}
          onchange={(e) => appState.updateSettings({ ...s, notifications: e.currentTarget.checked })}
          class="w-5 h-5 accent-orange-500 rounded cursor-pointer shrink-0 mt-1"
        />
      </label>

      <!-- Clipboard Monitor Toggle -->
      <label class="flex items-start justify-between gap-3 cursor-pointer">
        <div>
          <span class="text-xs font-bold text-slate-900 dark:text-white block">{appState.t.clipboard_monitor_lbl}</span>
          <span class="text-[11px] text-slate-500 dark:text-slate-400 block mt-0.5">{appState.t.clipboard_monitor_sub}</span>
        </div>
        <input
          type="checkbox"
          checked={s.clipboard_monitor}
          onchange={(e) => appState.updateSettings({ ...s, clipboard_monitor: e.currentTarget.checked })}
          class="w-5 h-5 accent-orange-500 rounded cursor-pointer shrink-0 mt-1"
        />
      </label>

      <!-- Run In Background Toggle -->
      <label class="flex items-start justify-between gap-3 pt-2 border-t border-slate-100 dark:border-slate-800/80 cursor-pointer">
        <div>
          <span class="text-xs font-bold text-slate-900 dark:text-white block">{appState.t.run_in_bg_lbl}</span>
          <span class="text-[11px] text-slate-500 dark:text-slate-400 block mt-0.5">{appState.t.run_in_bg_sub}</span>
        </div>
        <input
          type="checkbox"
          checked={s.run_in_background}
          onchange={(e) => appState.updateSettings({ ...s, run_in_background: e.currentTarget.checked })}
          class="w-5 h-5 accent-orange-500 rounded cursor-pointer shrink-0 mt-1"
        />
      </label>

      <!-- Browser Cookies Import -->
      <div class="space-y-1.5 pt-2 border-t border-slate-100 dark:border-slate-800/80">
        <span class="text-xs font-semibold text-slate-700 dark:text-slate-300 flex items-center gap-1.5">
          <Cookie class="w-3.5 h-3.5 text-amber-500" />
          {appState.t.cookies_import_lbl}
        </span>
        <select
          value={s.cookies_type}
          onchange={(e) => {
            const cookiesType = e.currentTarget.value;
            appState.updateSettings({
              ...s,
              cookies_type: cookiesType,
              custom_cookies_path: '',
            });
          }}
          class="w-full bg-slate-50 dark:bg-slate-950 border border-slate-200 dark:border-slate-800 rounded-xl px-3 py-2 text-xs text-slate-800 dark:text-white focus:outline-none focus:border-orange-500"
        >
          <option value="none">{appState.t.cookies_none_default}</option>
          <option value="chrome">Google Chrome</option>
          <option value="edge">Microsoft Edge</option>
          <option value="firefox">Mozilla Firefox</option>
          <option value="brave">Brave</option>
        </select>
        <div class="space-y-1.5 pt-2">
          <span class="text-xs font-semibold text-slate-700 dark:text-slate-300 block">{appState.t.cookies_custom_file_lbl}</span>
          <div class="flex gap-2 items-center">
            <input
              type="text"
              readonly
              value={s.custom_cookies_path || ''}
              placeholder={appState.t.cookies_file_placeholder}
              class="flex-1 min-w-0 bg-slate-50 dark:bg-slate-950 border border-slate-200 dark:border-slate-800 rounded-xl px-3 py-2 text-[11px] text-slate-700 dark:text-slate-300 font-mono truncate"
            />
            <button
              onclick={pickCookiesFile}
              class="px-3 py-2 bg-slate-100 dark:bg-slate-800 hover:bg-slate-200 dark:hover:bg-slate-700 rounded-xl text-xs font-medium text-slate-800 dark:text-white flex items-center gap-1.5 transition-colors cursor-pointer shrink-0"
            >
              <FolderOpen class="w-3.5 h-3.5" />
              {appState.t.btn_browse}
            </button>
          </div>
          {#if s.custom_cookies_path}
            <button
              onclick={() => appState.updateSettings({ ...s, cookies_type: 'none', custom_cookies_path: '' })}
              class="text-[11px] text-rose-500 hover:text-rose-600 cursor-pointer"
            >
              {appState.t.cookies_file_clear}
            </button>
          {/if}
        </div>
      </div>
    </div>

    <!-- Engine & Tools Card -->
    <div class="bg-white dark:bg-slate-900/80 border border-slate-200 dark:border-slate-800 rounded-2xl p-5 space-y-4 shadow-sm transition-colors">
      <div class="flex items-center gap-2 text-sm font-bold text-slate-900 dark:text-white border-b border-slate-200 dark:border-slate-800 pb-3">
        <Cpu class="w-4 h-4 text-blue-400" />
        <span>{appState.t.settings_tools}</span>
      </div>

      <!-- yt-dlp Status & Update -->
      <div class="space-y-2">
        <div class="flex items-center justify-between">
          <span class="text-xs text-slate-500 dark:text-slate-400">{appState.t.ytdlp_status_lbl}</span>
          <span class="text-xs font-mono font-bold text-emerald-600 dark:text-emerald-400 bg-emerald-50 dark:bg-emerald-500/10 px-2.5 py-1 rounded-lg border border-emerald-200 dark:border-emerald-500/20">
            {appState.toolStatus.ytdlp_version || 'Active'}
          </span>
        </div>

        <button
          onclick={handleUpdateYtdlp}
          disabled={isUpdatingYtdlp}
          class="w-full py-2.5 rounded-xl bg-slate-100 dark:bg-slate-800 hover:bg-slate-200 dark:hover:bg-slate-700 text-xs font-bold text-slate-800 dark:text-white flex items-center justify-center gap-2 transition-colors disabled:opacity-50 cursor-pointer"
        >
          <RefreshCw class="w-3.5 h-3.5 {isUpdatingYtdlp ? 'animate-spin' : ''}" />
          <span>{isUpdatingYtdlp ? (appState.isRtl ? 'جارٍ فحص وتحميل التحديث...' : 'Checking & updating...') : appState.t.btn_update_ytdlp}</span>
        </button>

        {#if updateStatusMessage}
          <div class="p-2.5 rounded-xl bg-slate-50 dark:bg-slate-950 border border-slate-200 dark:border-slate-800 text-xs text-slate-700 dark:text-slate-300 font-mono">
            {updateStatusMessage}
          </div>
        {/if}
      </div>

      <!-- FFmpeg Status & Update -->
      <div class="pt-2 border-t border-slate-100 dark:border-slate-800/80 space-y-2">
        <div class="flex items-center justify-between">
          <span class="text-xs text-slate-500 dark:text-slate-400">{appState.t.ffmpeg_status_lbl}</span>
          <span class="text-xs font-mono font-bold {appState.toolStatus.ffmpeg_installed ? 'text-emerald-600 dark:text-emerald-400 bg-emerald-50 dark:bg-emerald-500/10 border-emerald-200 dark:border-emerald-500/20' : 'text-amber-500 bg-amber-50 dark:bg-amber-500/10 border-amber-200 dark:border-amber-500/20'} px-2.5 py-1 rounded-lg border">
            {appState.toolStatus.ffmpeg_installed ? (appState.toolStatus.ffmpeg_version || appState.t.ffmpeg_ready) : appState.t.ffmpeg_missing}
          </span>
        </div>
        <p class="text-[11px] text-slate-500">
          {appState.t.ffmpeg_desc}
        </p>

        <button
          onclick={handleUpdateFfmpeg}
          disabled={isUpdatingFfmpeg}
          class="w-full py-2.5 rounded-xl bg-slate-100 dark:bg-slate-800 hover:bg-slate-200 dark:hover:bg-slate-700 text-xs font-bold text-slate-800 dark:text-white flex items-center justify-center gap-2 transition-colors disabled:opacity-50 cursor-pointer"
        >
          <RefreshCw class="w-3.5 h-3.5 {isUpdatingFfmpeg ? 'animate-spin' : ''}" />
          <span>{isUpdatingFfmpeg ? (appState.isRtl ? 'جارٍ تحميل وتثبيت FFmpeg...' : 'Downloading & installing FFmpeg...') : (appState.toolStatus.ffmpeg_installed ? appState.t.btn_update_ffmpeg : appState.t.btn_install_ffmpeg)}</span>
        </button>

        {#if ffmpegStatusMessage}
          <div class="p-2.5 rounded-xl bg-slate-50 dark:bg-slate-950 border border-slate-200 dark:border-slate-800 text-xs text-slate-700 dark:text-slate-300 font-mono">
            {ffmpegStatusMessage}
          </div>
        {/if}
      </div>
    </div>
  </div>
</div>
