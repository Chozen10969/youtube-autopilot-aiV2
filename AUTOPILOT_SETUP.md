# AutoPilot V2 — persistent queue setup

This stage adds a durable queue and a scheduled GitHub Actions trigger to the
**same AutoPilot V2 repository**. It does not use the separate
`youtube-autopilot-cloud` repository.

## What this stage does

- Creates five idempotent daily queue entries at 08:00, 11:00, 14:00, 17:00,
  and 20:00 WIB.
- Stores them in Supabase Postgres, so queue records survive Streamlit restarts.
- Uses GitHub Actions as the scheduled runner. GitHub cron uses UTC and may
  start a little later than the requested minute.
- Does not yet generate, render, or upload videos. Those are subsequent stages.

## One-time setup

1. Create a Supabase project.
2. Open SQL Editor and run `supabase/autopilot_jobs.sql`.
3. In this GitHub repository, open Settings → Secrets and variables → Actions.
4. Add repository secrets:
   - `SUPABASE_URL`: Project URL from Supabase.
   - `SUPABASE_SERVICE_ROLE_KEY`: service-role key. Keep this private.
5. Optional repository variables:
   - `AUTOPILOT_CHANNEL` (default: Dunia Ceria Anak)
   - `AUTOPILOT_DURATION_SECONDS` (default: 60)
   - `AUTOPILOT_TARGET_AGE` (default: 4–6 tahun)
   - `AUTOPILOT_VISUAL_STYLE` (default: Kartun warna-warni)
6. Run the workflow manually once from Actions → AutoPilot V2 Daily Queue →
   Run workflow. Confirm five rows appear in `public.autopilot_jobs`.

## Safety

Do not paste API keys, Google OAuth client secrets, refresh tokens, or the
Supabase service-role key into source files or chat. YouTube publishing is
not enabled by this stage. The existing Streamlit OAuth flow remains unchanged.
