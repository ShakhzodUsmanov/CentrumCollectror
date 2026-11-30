// Transfer time helpers for connecting routes.

// Minutes -> the site's own display format ("14h:25m"). Prefers the string the
// site returned (displayStr) when available.
export function formatTransfer(minutes, displayStr) {
  if (displayStr) return displayStr;
  if (minutes == null) return '—';
  const m = Math.round(minutes);
  const h = Math.floor(m / 60);
  return `${String(h).padStart(2, '0')}h:${String(m % 60).padStart(2, '0')}m`;
}
