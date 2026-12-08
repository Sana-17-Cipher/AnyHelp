import { createClient, type SupabaseClient } from "@supabase/supabase-js";

import { config } from "./config";

let client: SupabaseClient | null = null;

/**
 * Lazily creates the browser Supabase client. Safe to call from client
 * components; it is only instantiated in the browser.
 */
export function getSupabase(): SupabaseClient {
  if (client) {
    return client;
  }
  if (!config.supabaseUrl || !config.supabaseAnonKey) {
    throw new Error(
      "Supabase is not configured. Set NEXT_PUBLIC_SUPABASE_URL and " +
        "NEXT_PUBLIC_SUPABASE_ANON_KEY in web/.env.local.",
    );
  }
  client = createClient(config.supabaseUrl, config.supabaseAnonKey, {
    auth: {
      persistSession: true,
      autoRefreshToken: true,
      detectSessionInUrl: true,
      flowType: "pkce",
    },
  });
  return client;
}
