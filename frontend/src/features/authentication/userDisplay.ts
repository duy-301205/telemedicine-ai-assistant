export function getInitials(displayName: string | undefined, email?: string): string {
  const source = (displayName ?? '').trim();
  if (source) {
    const parts = source.split(/\s+/).filter(Boolean);
    if (parts.length >= 2) {
      return `${parts[0][0] ?? ''}${parts[parts.length - 1][0] ?? ''}`.toUpperCase();
    }
    return source.slice(0, 2).toUpperCase();
  }
  return (email?.slice(0, 2) ?? 'U').toUpperCase();
}
