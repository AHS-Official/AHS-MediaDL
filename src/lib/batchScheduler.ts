import { invoke } from '@tauri-apps/api/core';
import type { MediaInspection } from '$lib/types';
import type { BatchItemData } from '$lib/components/BatchItemCard.svelte';
import { extractQualityOptions } from '$lib/utils';

export function extractDomain(rawUrl: string): string {
  try {
    const url = rawUrl.trim();
    const parsed = new URL(url.startsWith('http') ? url : `https://${url}`);
    const host = parsed.hostname.toLowerCase().replace(/^www\./, '');
    
    if (host.includes('youtube') || host.includes('youtu.be')) return 'youtube.com';
    if (host.includes('tiktok')) return 'tiktok.com';
    if (host.includes('instagram')) return 'instagram.com';
    if (host.includes('facebook') || host.includes('fb.watch')) return 'facebook.com';
    if (host.includes('twitter') || host.includes('x.com')) return 'twitter.com';
    if (host.includes('soundcloud')) return 'soundcloud.com';
    if (host.includes('reddit')) return 'reddit.com';
    if (host.includes('pinterest')) return 'pinterest.com';
    if (host.includes('vimeo')) return 'vimeo.com';
    if (host.includes('dailymotion')) return 'dailymotion.com';
    return host || 'other';
  } catch {
    return 'other';
  }
}

export function parseBatchUrls(text: string): string[] {
  if (!text) return [];

  // Split by newlines, spaces, or commas
  const tokens = text
    .split(/[\r\n, \t]+/)
    .map(t => t.trim())
    .filter(t => t.length > 0);

  const seen = new Set<string>();
  const validUrls: string[] = [];

  for (const token of tokens) {
    // Quick heuristic for URL
    if (
      token.startsWith('http://') || 
      token.startsWith('https://') || 
      token.includes('youtu.be') || 
      token.includes('youtube.com') ||
      token.includes('tiktok.com') ||
      token.includes('instagram.com') ||
      token.includes('facebook.com') ||
      token.includes('soundcloud.com')
    ) {
      if (!seen.has(token)) {
        seen.add(token);
        validUrls.push(token);
      }
    }
  }

  return validUrls;
}

export async function runDomainAwareBatchInspection(
  items: BatchItemData[],
  defaultIsAudio: boolean,
  onItemStart: (id: string) => void,
  onItemSuccess: (id: string, inspection: MediaInspection) => void,
  onItemError: (id: string, err: string) => void
): Promise<void> {
  // Group items by domain
  const domainGroups = new Map<string, BatchItemData[]>();

  for (const item of items) {
    if (!domainGroups.has(item.domain)) {
      domainGroups.set(item.domain, []);
    }
    domainGroups.get(item.domain)!.push(item);
  }

  // Run each domain group in its own sequential worker concurrently
  const domainWorkers = Array.from(domainGroups.entries()).map(async ([_domain, domainItems]) => {
    for (const it of domainItems) {
      onItemStart(it.id);

      try {
        const data = await invoke<MediaInspection>('inspect_media_url', { url: it.url });
        onItemSuccess(it.id, data);
      } catch (e: any) {
        onItemError(it.id, typeof e === 'string' ? e : e?.message || 'فشل فحص الرابط');
      }

      // Courtesy delay of 350ms between requests on the SAME domain to prevent rate limits
      await new Promise(resolve => setTimeout(resolve, 350));
    }
  });

  // Wait for all domain workers to complete
  await Promise.all(domainWorkers);
}
