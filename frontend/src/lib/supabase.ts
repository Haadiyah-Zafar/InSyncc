import { createClient, type SupabaseClient } from "@supabase/supabase-js";

// Public browser settings only (the anon key). The service-role key never reaches the client.
// Null when the build has no Supabase settings; the auth screens then say sign-in is not configured.
const url: string | undefined = import.meta.env.VITE_SUPABASE_URL;
const anonKey: string | undefined = import.meta.env.VITE_SUPABASE_ANON_KEY;

export const supabase: SupabaseClient | null =
  url && anonKey ? createClient(url, anonKey) : null;

// The access token for FastAPI requests (#21 verifies it). Empty when nobody is signed in.
export async function authorizationHeader(
  client: SupabaseClient | null = supabase,
): Promise<Record<string, string>> {
  if (!client) return {};
  const { data } = await client.auth.getSession();
  const token = data.session?.access_token;
  return token ? { Authorization: `Bearer ${token}` } : {};
}
