# Early access (Coming Soon) mode

When `VITE_EARLY_ACCESS_MODE=true` at build time, the frontend ships **only**:

- the landing pages: `/`, `/for-clients`, `/for-lawyers`
- "Know your rights": `/guides` and `/guides/:slug` (static, no backend needed)
- the early access page: `/early-access`

Every other route (sign in, sign up, dashboards, directory, unknown paths) redirects to `/early-access`
(`?role=lawyer` is kept for lawyer routes; `/client/guides/...` and `/lawyer/guides/...` open the public guide).
The rest of the app is not in the bundle: `main.jsx` lazy-loads either `EarlyAccessApp` or `FullApp`,
and Vite drops the unused one.

Sign-ups (name, email, user type `user` / `lawyer`) are stored in Supabase.

## Guides

The early-access build reads the guides from `frontend/src/data/guides.json`, generated from the same
source the API seeds (`backend/app/modules/knowledge/content.py`, helplines from `india/catalog.py`).
Regenerate after editing them:

```sh
python3 scripts/export_guides.py
```

## Supabase

The Supabase project lives in `infra/supabase/` (run the CLI with `--workdir infra`).
Migration: `infra/supabase/migrations/20261231000000_early_access.sql`

- `public.early_access_signups`: RLS enabled, no policies, no grants for `anon` / `authenticated`
  (visitors can't read, list, update or delete rows).
- `public.join_early_access(p_name, p_email, p_user_type)`: the only entry point; validates input,
  lower-cases the email, and silently ignores duplicates (no email enumeration).

```sh
npx supabase login                                        # or export SUPABASE_ACCESS_TOKEN=...
npx supabase link --workdir infra --project-ref <ref>
npx supabase db push --workdir infra --remote
npx supabase projects api-keys --project-ref <ref>        # copy the publishable key
```

Production: project `Legal AI` (`wnluoucyclemiipqwfqa`), site https://legalai-in.vercel.app.

View sign-ups in the Supabase dashboard (Table editor → `early_access_signups`) or with the SQL editor.

## Vercel

The Vercel project is rooted at `frontend/` (`frontend/vercel.json` rewrites every path to
`index.html`, so deep links reach the client router).

```sh
cd frontend
npx vercel link
npx vercel env add VITE_EARLY_ACCESS_MODE production          # true
npx vercel env add VITE_SUPABASE_URL production               # https://<ref>.supabase.co
npx vercel env add VITE_SUPABASE_PUBLISHABLE_KEY production   # publishable / anon key
npx vercel deploy --prod
```

`VITE_*` values are baked in at build time, so redeploy after changing them. To launch the full
app later, set `VITE_EARLY_ACCESS_MODE=false` (and point `/api` at the backend).

Docker / local builds are unaffected: without the variable the full app is built as before.
