import L from 'leaflet';

export const DEFAULT_MAP_TILE_URL =
  import.meta.env.VITE_MAP_TILE_URL || 'https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png';

export const DEFAULT_MAP_TILE_ATTRIBUTION =
  import.meta.env.VITE_MAP_TILE_ATTRIBUTION || '&copy; OpenStreetMap contributors';

/**
 * Adds a configurable OpenStreetMap / local tile layer with graceful offline fallback
 * so Leaflet polylines, markers, and district boundaries remain usable without internet.
 */
export function attachConfigurableTileLayer(
  map: L.Map,
  options?: {
    attribution?: string;
    maxZoom?: number;
  },
): L.TileLayer {
  const layer = L.tileLayer(DEFAULT_MAP_TILE_URL, {
    attribution: options?.attribution ?? DEFAULT_MAP_TILE_ATTRIBUTION,
    maxZoom: options?.maxZoom ?? 18,
  });

  // Render an unobtrusive offline grid tile when map tiles cannot be fetched locally.
  if (layer && typeof layer.on === 'function') {
    layer.on('tileerror', (evt: L.TileErrorEvent) => {
      const tile = evt.tile;
      if (tile && tile.dataset.offlineFallback !== '1') {
        tile.dataset.offlineFallback = '1';
        tile.style.background = '#0f172a';
        tile.style.border = '1px solid rgba(148, 163, 184, 0.14)';
      }
    });
  }

  layer.addTo(map);
  return layer;
}
