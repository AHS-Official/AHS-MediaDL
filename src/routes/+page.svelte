<script lang="ts">
  import { onMount } from 'svelte';
  import { appState } from '$lib/stores/appState.svelte';
  import Sidebar from '$lib/components/Sidebar.svelte';
  import SearchPage from '$lib/pages/SearchPage.svelte';
  import InspectPage from '$lib/pages/InspectPage.svelte';
  import DownloadsPage from '$lib/pages/DownloadsPage.svelte';
  import HistoryPage from '$lib/pages/HistoryPage.svelte';
  import SettingsPage from '$lib/pages/SettingsPage.svelte';
  import FormatModal from '$lib/components/FormatModal.svelte';
  import PlaylistModal from '$lib/components/PlaylistModal.svelte';
  import OnboardingModal from '$lib/components/OnboardingModal.svelte';
  import ToastNotification from '$lib/components/ToastNotification.svelte';
  import PlaylistChoiceModal from '$lib/components/PlaylistChoiceModal.svelte';

  onMount(() => {
    appState.init();
  });
</script>

<div 
  class="flex h-screen w-screen overflow-hidden bg-slate-50 dark:bg-slate-950 text-slate-900 dark:text-slate-100 font-sans select-none transition-colors duration-200"
  dir={appState.isRtl ? 'rtl' : 'ltr'}
>
  <!-- Sidebar Navigation -->
  <Sidebar />

  <!-- Main View Area -->
  <main class="flex-1 h-screen overflow-hidden bg-slate-50 dark:bg-slate-950 relative transition-colors duration-200">
    {#if appState.currentTab === 'search'}
      <SearchPage />
    {:else if appState.currentTab === 'inspect'}
      <InspectPage />
    {:else if appState.currentTab === 'downloads'}
      <DownloadsPage />
    {:else if appState.currentTab === 'history'}
      <HistoryPage />
    {:else if appState.currentTab === 'settings'}
      <SettingsPage />
    {/if}
  </main>

  <!-- Modals & Toasts -->
  <FormatModal />
  <PlaylistModal />
  <OnboardingModal />
  <ToastNotification />
  <PlaylistChoiceModal />
</div>
