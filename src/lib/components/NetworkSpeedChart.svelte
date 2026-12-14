<script lang="ts">
  import { appState } from '$lib/stores/appState.svelte';
  import { Activity } from '@lucide/svelte';

  let history = $derived(appState.speedHistory);
  let maxVal = $derived(Math.max(...history, 1024 * 100)); // Minimum scale 100 KB/s
  let currentSpeed = $derived(history[history.length - 1] || 0);

  function formatBytes(bytes: number): string {
    if (bytes < 1024) return `${bytes.toFixed(0)} B/s`;
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB/s`;
    return `${(bytes / (1024 * 1024)).toFixed(2)} MB/s`;
  }

  let points = $derived.by(() => {
    const w = 320;
    const h = 50;
    const n = history.length;
    if (n === 0) return '';
    return history.map((val, i) => {
      const x = (i / (n - 1)) * w;
      const y = h - (val / maxVal) * (h - 4);
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    }).join(' ');
  });
</script>

<div class="bg-white dark:bg-slate-900/80 border border-slate-200 dark:border-slate-800 rounded-xl p-3 flex items-center justify-between gap-4 shadow-sm transition-colors">
  <div class="flex items-center gap-2.5">
    <div 
      class="p-2 rounded-lg"
      style="color: {appState.accentColorHex}; background-color: {appState.accentColorHex}15;"
    >
      <Activity class="w-4 h-4 animate-pulse" />
    </div>
    <div>
      <div class="text-[11px] text-slate-500 dark:text-slate-400 font-medium">{appState.t.speed_chart_title}</div>
      <div class="text-sm font-bold text-slate-900 dark:text-white font-mono">{formatBytes(currentSpeed)}</div>
    </div>
  </div>

  <!-- SVG Live Graph -->
  <div class="w-56 h-12 relative overflow-hidden rounded bg-slate-50 dark:bg-slate-950/40 border border-slate-200 dark:border-slate-800/40">
    <svg viewBox="0 0 320 50" class="w-full h-full" preserveAspectRatio="none">
      <defs>
        <linearGradient id="speedGrad" x1="0%" y1="0%" x2="0%" y2="100%">
          <stop offset="0%" stop-color={appState.accentColorHex} stop-opacity="0.4" />
          <stop offset="100%" stop-color={appState.accentColorHex} stop-opacity="0.0" />
        </linearGradient>
      </defs>

      {#if points}
        <!-- Fill Area -->
        <polygon 
          points={`0,50 ${points} 320,50`} 
          fill="url(#speedGrad)" 
        />
        <!-- Line -->
        <polyline 
          points={points} 
          fill="none" 
          stroke={appState.accentColorHex} 
          stroke-width="2" 
          stroke-linecap="round"
          stroke-linejoin="round"
        />
      {/if}
    </svg>
  </div>
</div>
