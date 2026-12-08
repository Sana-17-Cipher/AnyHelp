function trimTrailingSlash(value: string): string {
  return value.replace(/\/+$/, "");
}

export const config = {
  supabaseUrl: trimTrailingSlash(process.env.NEXT_PUBLIC_SUPABASE_URL ?? ""),
  supabaseAnonKey: process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY ?? "",
  apiUrl: trimTrailingSlash(
    process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000",
  ),
  wsUrl: trimTrailingSlash(
    process.env.NEXT_PUBLIC_WS_URL ?? "ws://localhost:8000",
  ),
} as const;

export function isSupabaseConfigured(): boolean {
  return Boolean(config.supabaseUrl && config.supabaseAnonKey);
}
