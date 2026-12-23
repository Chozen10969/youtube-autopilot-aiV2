# Jurnal Serem — persistent content queue

The queue stores planned horror-story videos in Supabase. GitHub Actions then
generates the script, renders the video, and publishes the rendered job.

## Weekly publishing plan

The default plan seeds five posts per week, all at 19:00 WIB:

- Monday: 90-second Short — Penunggu Jembatan Tua.
- Wednesday: 90-second Short — Rumah Kontrakan Nomor 13.
- Friday: 90-second Short — Penumpang Terakhir Bus Malam.
- Saturday: 90-second Short — Suara dari Sumur Tua.
- Sunday: 10-minute long-form story — Desa yang Hilang dari Peta.

This is a starter schedule. The weekly plan is defined in autopilot_scheduler.py.

## One-time setup

1. Create or open the Supabase project.
2. Run supabase/autopilot_jobs.sql in the Supabase SQL Editor if the queue
   table has not already been created.
3. In GitHub repository Settings → Secrets and variables → Actions, keep
   these secrets configured:
   - SUPABASE_URL
   - SUPABASE_SERVICE_ROLE_KEY
   - CLAUDE_API_KEY (optional if Gemini or OpenRouter is configured)
   - GEMINI_API_KEY
   - OPENROUTER_API_KEY
   - GOOGLE_CLIENT_ID
   - GOOGLE_CLIENT_SECRET
4. Optional repository variables:
   - AUTOPILOT_CHANNEL (default: Jurnal Serem)
   - AUTOPILOT_TARGET_AGE (default: Remaja dan dewasa (13+))
   - AUTOPILOT_VISUAL_STYLE (default: Ilustrasi horor 2D sinematik)
   - CLAUDE_MODEL, GEMINI_MODEL, OPENROUTER_MODEL
5. Confirm the queue workflow runs each morning at approximately 07:55 WIB.
6. Confirm the AI worker, renderer, and publisher run for scheduled posts.

## Pipeline details

- The AI worker uses Claude (DataByte) → Gemini → OpenRouter.
- The worker generates original Indonesian horror scripts and 2D horror
  illustration prompts. Shorts target 60–120 seconds; long-form targets
  8–15 minutes.
- The renderer produces a vertical MP4 with Indonesian TTS, 2D horror
  illustrations, and subtle camera motion.
- The publisher uploads the rendered job to YouTube as Public.

## Important notes

- A GitHub Actions success status alone does not prove that YouTube upload
  succeeded. Confirm the publisher log contains a YouTube video URL.
- The renderer's camera movement is applied to illustrated scenes. It is
  not full character animation frame-by-frame.
- Review the first few videos for narration quality, scene consistency,
  audience settings, and content originality.
- Keep API keys and OAuth credentials in GitHub Secrets only. Never commit
  secrets to source files.
