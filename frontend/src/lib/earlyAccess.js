// Early access ("Coming Soon") mode. Resolved at build time so the full app is not bundled when enabled.
export const EARLY_ACCESS_MODE = import.meta.env.VITE_EARLY_ACCESS_MODE === 'true'

const SUPABASE_URL = (import.meta.env.VITE_SUPABASE_URL || '').replace(/\/+$/, '')
const SUPABASE_KEY = import.meta.env.VITE_SUPABASE_PUBLISHABLE_KEY || ''

export const USER_TYPES = ['user', 'lawyer']

/** Signs a visitor up for early access through the insert-only `join_early_access` RPC. */
export async function joinEarlyAccess({ name, email, userType }) {
  if (!SUPABASE_URL || !SUPABASE_KEY) throw new Error('Early access sign-up is not available yet. Please try again later.')
  let res
  try {
    res = await fetch(`${SUPABASE_URL}/rest/v1/rpc/join_early_access`, {
      method: 'POST',
      headers: { apikey: SUPABASE_KEY, 'Content-Type': 'application/json' },
      body: JSON.stringify({ p_name: name.trim(), p_email: email.trim().toLowerCase(), p_user_type: userType }),
    })
  } catch {
    throw new Error('Could not reach the server. Check your connection and try again.')
  }
  if (res.ok) return
  const data = await res.json().catch(() => null)
  // Validation errors raised by the function (SQLSTATE 22023) are safe to show as-is.
  if (data?.code === '22023' && data.message) throw new Error(data.message)
  throw new Error('Something went wrong. Please try again in a moment.')
}
