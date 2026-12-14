<script lang="ts">
  import { appState } from '$lib/stores/appState.svelte';
  import { open } from '@tauri-apps/plugin-dialog';
  import { 
    Sparkles, 
    Palette, 
    HardDrive, 
    Sliders, 
    ArrowLeft, 
    Check, 
    FolderOpen 
  } from '@lucide/svelte';

  let currentStep = $state(0);
  let s = $derived(appState.settings);

  const accents: Array<'orange' | 'blue' | 'emerald' | 'purple' | 'rose'> = ['orange', 'blue', 'emerald', 'purple', 'rose'];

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

  async function finishOnboarding() {
    const saved = await appState.updateSettings({ ...s, first_launch: false });
    if (saved) {
      appState.showOnboarding = false;
    }
  }
</script>

{#if appState.showOnboarding}
  <div class="fixed inset-0 z-50 bg-black/85 backdrop-blur-lg flex items-center justify-center p-4 select-none">
    <div class="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-3xl max-w-lg w-full overflow-hidden shadow-2xl flex flex-col p-8 space-y-6 transition-colors">
      
      <!-- Slide 0: Welcome & Language -->
      {#if currentStep === 0}
        <div class="space-y-6 text-center">
          <div 
            class="w-16 h-16 rounded-2xl mx-auto flex items-center justify-center shadow-lg"
            style="background: linear-gradient(135deg, {appState.accentColorHex}, #ef4444);"
          >
            <Sparkles class="w-8 h-8 text-white" />
          </div>

          <div class="space-y-2">
            <h2 class="text-xl font-bold text-slate-900 dark:text-white">
              {s.language === 'ar' ? 'مرحباً بك في AHS-MediaDL' : 'Welcome to AHS-MediaDL'}
            </h2>
            <p class="text-xs text-slate-500 dark:text-slate-400">
              {s.language === 'ar' ? 'منصتك الحديثة لتحميل وإدارة الوسائط. دعنا نحدد بعض الإعدادات الأساسية للبدء.' : 'Your modern media downloader & manager. Let’s configure a few essentials to get started.'}
            </p>
          </div>

          <div class="space-y-2 pt-2">
            <span class="text-xs font-semibold text-slate-700 dark:text-slate-300 block">
              {s.language === 'ar' ? 'اختر لغة الواجهة' : 'Choose Interface Language'}
            </span>
            <div class="grid grid-cols-2 gap-3">
              <button
                onclick={() => appState.updateSettings({ ...s, language: 'ar' })}
                class="py-3 rounded-xl border text-xs font-bold transition-all cursor-pointer {
                  s.language === 'ar'
                    ? 'border-orange-500 bg-orange-500/15 text-orange-600 dark:text-white'
                    : 'border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-950 text-slate-600 dark:text-slate-400'
                }"
              >
                العربية
              </button>
              <button
                onclick={() => appState.updateSettings({ ...s, language: 'en' })}
                class="py-3 rounded-xl border text-xs font-bold transition-all cursor-pointer {
                  s.language === 'en'
                    ? 'border-orange-500 bg-orange-500/15 text-orange-600 dark:text-white'
                    : 'border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-950 text-slate-600 dark:text-slate-400'
                }"
              >
                English
              </button>
            </div>
          </div>
        </div>

      <!-- Slide 1: Theme & Accent Color -->
      {:else if currentStep === 1}
        <div class="space-y-6">
          <div class="text-center space-y-1">
            <h2 class="text-lg font-bold text-slate-900 dark:text-white flex items-center justify-center gap-2">
              <Palette class="w-5 h-5 text-orange-400" />
              {s.language === 'ar' ? 'المظهر والألوان' : 'Appearance & Colors'}
            </h2>
            <p class="text-xs text-slate-500 dark:text-slate-400">
              {s.language === 'ar' ? 'اختر السمة واللون المميز المناسب لذوقك' : 'Choose your theme and accent color'}
            </p>
          </div>

          <div class="space-y-2">
            <span class="text-xs font-semibold text-slate-700 dark:text-slate-300 block">
              {s.language === 'ar' ? 'السمة الأساسية' : 'Theme'}
            </span>
            <div class="grid grid-cols-2 gap-3">
              <button
                onclick={() => appState.updateSettings({ ...s, theme: 'dark' })}
                class="py-3 rounded-xl border text-xs font-bold transition-all cursor-pointer {
                  s.theme === 'dark'
                    ? 'border-orange-500 bg-orange-500/15 text-orange-600 dark:text-white'
                    : 'border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-950 text-slate-600 dark:text-slate-400'
                }"
              >
                {s.language === 'ar' ? '🌙 النمط الداكن' : '🌙 Dark Mode'}
              </button>
              <button
                onclick={() => appState.updateSettings({ ...s, theme: 'light' })}
                class="py-3 rounded-xl border text-xs font-bold transition-all cursor-pointer {
                  s.theme === 'light'
                    ? 'border-orange-500 bg-orange-500/15 text-orange-600 dark:text-white'
                    : 'border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-950 text-slate-600 dark:text-slate-400'
                }"
              >
                {s.language === 'ar' ? '☀️ النمط الفاتح' : '☀️ Light Mode'}
              </button>
            </div>
          </div>

          <div class="space-y-2">
            <span class="text-xs font-semibold text-slate-700 dark:text-slate-300 block">
              {s.language === 'ar' ? 'اللون المميز' : 'Accent Color'}
            </span>
            <div class="flex items-center justify-center gap-4 py-2">
              {#each accents as acc}
                {@const colorHex = 
                  acc === 'blue' ? '#3b82f6' : 
                  acc === 'emerald' ? '#10b981' : 
                  acc === 'purple' ? '#a855f7' : 
                  acc === 'rose' ? '#f43f5e' : '#f97316'}
                <button
                  onclick={() => appState.updateSettings({ ...s, accent_theme: acc })}
                  class="w-9 h-9 rounded-full flex items-center justify-center transition-transform hover:scale-110 shadow cursor-pointer"
                  style="background-color: {colorHex};"
                  title={acc}
                >
                  {#if s.accent_theme === acc}
                    <Check class="w-5 h-5 text-white stroke-[3]" />
                  {/if}
                </button>
              {/each}
            </div>
          </div>
        </div>

      <!-- Slide 2: Default Save Directory -->
      {:else if currentStep === 2}
        <div class="space-y-6">
          <div class="text-center space-y-1">
            <h2 class="text-lg font-bold text-slate-900 dark:text-white flex items-center justify-center gap-2">
              <HardDrive class="w-5 h-5 text-emerald-400" />
              {s.language === 'ar' ? 'أين تريد حفظ التنزيلات؟' : 'Where would you like to save downloads?'}
            </h2>
            <p class="text-xs text-slate-500 dark:text-slate-400">
              {s.language === 'ar' ? 'ستُحفظ جميع الفيديوهات وقوائم التشغيل هنا بشكل افتراضي' : 'All videos and playlists will be saved here by default'}
            </p>
          </div>

          <div class="space-y-3 pt-2">
            <div class="flex gap-2">
              <input
                type="text"
                readonly
                value={s.last_save_dir}
                class="flex-1 bg-slate-50 dark:bg-slate-950 border border-slate-200 dark:border-slate-800 rounded-xl px-4 py-3 text-xs text-slate-800 dark:text-slate-300 font-mono truncate"
              />
              <button
                onclick={pickDirectory}
                class="px-4 py-3 bg-slate-100 dark:bg-slate-800 hover:bg-slate-200 dark:hover:bg-slate-700 rounded-xl text-xs font-medium text-slate-800 dark:text-white flex items-center gap-1.5 transition-colors cursor-pointer"
              >
                <FolderOpen class="w-4 h-4" />
                {appState.t.btn_change_folder}
              </button>
            </div>
            <p class="text-[11px] text-slate-500 text-center">
              {s.language === 'ar' ? 'يمكنك دائماً تغيير هذا المسار أو تحديده لكل تحميل لاحقاً.' : 'You can always change this path or specify it per download later.'}
            </p>
          </div>
        </div>

      <!-- Slide 3: Smart Features -->
      {:else if currentStep === 3}
        <div class="space-y-6">
          <div class="text-center space-y-1">
            <h2 class="text-lg font-bold text-slate-900 dark:text-white flex items-center justify-center gap-2">
              <Sliders class="w-5 h-5 text-purple-400" />
              {s.language === 'ar' ? 'ضبط ميزات التطبيق الذكية' : 'Smart Application Features'}
            </h2>
            <p class="text-xs text-slate-500 dark:text-slate-400">
              {s.language === 'ar' ? 'تخصيص سلوك التكامل مع نظام التشغيل' : 'Customize operating system integration'}
            </p>
          </div>

          <div class="space-y-4 pt-2">
            <label class="flex items-start justify-between gap-3 p-3 rounded-2xl bg-slate-50 dark:bg-slate-950 border border-slate-200 dark:border-slate-800 cursor-pointer">
              <div>
                <span class="text-xs font-bold text-slate-900 dark:text-white block">{appState.t.clipboard_monitor_lbl}</span>
                <span class="text-[11px] text-slate-500 dark:text-slate-400 block mt-0.5">{appState.t.clipboard_monitor_sub}</span>
              </div>
              <input
                type="checkbox"
                checked={s.clipboard_monitor}
                onchange={(e) => appState.updateSettings({ ...s, clipboard_monitor: e.currentTarget.checked })}
                class="w-5 h-5 accent-orange-500 rounded mt-1"
              />
            </label>

            <label class="flex items-start justify-between gap-3 p-3 rounded-2xl bg-slate-50 dark:bg-slate-950 border border-slate-200 dark:border-slate-800 cursor-pointer">
              <div>
                <span class="text-xs font-bold text-slate-900 dark:text-white block">{appState.t.run_in_bg_lbl}</span>
                <span class="text-[11px] text-slate-500 dark:text-slate-400 block mt-0.5">{appState.t.run_in_bg_sub}</span>
              </div>
              <input
                type="checkbox"
                checked={s.run_in_background}
                onchange={(e) => appState.updateSettings({ ...s, run_in_background: e.currentTarget.checked })}
                class="w-5 h-5 accent-orange-500 rounded mt-1"
              />
            </label>
          </div>
        </div>
      {/if}

      <!-- Bottom Navigation Buttons -->
      <div class="flex items-center justify-between pt-4 border-t border-slate-200 dark:border-slate-800">
        <!-- Step Indicators -->
        <div class="flex items-center gap-2">
          {#each [0, 1, 2, 3] as step}
            <div 
              class="w-2.5 h-2.5 rounded-full transition-all {
                currentStep === step ? 'w-6 bg-orange-500' : 'bg-slate-300 dark:bg-slate-700'
              }"
              style={currentStep === step ? `background-color: ${appState.accentColorHex};` : ''}
            ></div>
          {/each}
        </div>

        <div class="flex items-center gap-2">
          {#if currentStep > 0}
            <button
              onclick={() => currentStep--}
              class="px-4 py-2 rounded-xl text-xs font-semibold text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white transition-colors cursor-pointer"
            >
              {s.language === 'ar' ? 'السابق' : 'Previous'}
            </button>
          {/if}

          {#if currentStep < 3}
            <button
              onclick={() => currentStep++}
              class="px-6 py-2.5 rounded-xl text-xs font-bold text-white shadow-md flex items-center gap-1.5 transition-transform hover:scale-105 cursor-pointer"
              style="background-color: {appState.accentColorHex};"
            >
              <span>{s.language === 'ar' ? 'التالي' : 'Next'}</span>
              <ArrowLeft class="w-3.5 h-3.5 {s.language === 'en' ? 'rotate-180' : ''}" />
            </button>
          {:else}
            <button
              onclick={finishOnboarding}
              class="px-6 py-2.5 rounded-xl text-xs font-bold text-white shadow-md flex items-center gap-1.5 transition-transform hover:scale-105 cursor-pointer"
              style="background-color: {appState.accentColorHex};"
            >
              <span>{s.language === 'ar' ? 'ابدأ الآن' : 'Get Started'}</span>
              <Check class="w-4 h-4 stroke-[3]" />
            </button>
          {/if}
        </div>
      </div>
    </div>
  </div>
{/if}
