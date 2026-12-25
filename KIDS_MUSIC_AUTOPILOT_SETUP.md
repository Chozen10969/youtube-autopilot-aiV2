# Musik Anak AutoPilot — GitHub Actions

This workflow is review-only. It creates original Indonesian kids-song lyrics and storyboard packages, then stores private MP3/MP4 preview assets in Supabase Storage. It does not publish to YouTube.

## Required GitHub Actions secrets
- SUPABASE_URL
- SUPABASE_SERVICE_ROLE_KEY
- CLAUDE_API_KEY (DataByte AI Gateway key; preferred)
- GEMINI_API_KEY (optional fallback)
- OPENROUTER_API_KEY (optional fallback)

DataByte is called through its OpenAI-compatible endpoint at https://ai.databyte.co.id/gateway/v1/chat/completions with model ID anthropic/claude-sonnet-5.5. Do not use the OmniRoute localhost URL in GitHub Actions; hosted runners cannot reach the Android phone's localhost.

## Schedule
Five slots daily: 08:00, 11:00, 14:00, 17:00 and 20:00 WIB. GitHub cron may start later under platform load. Manual dispatch is also available.

## Current media limitations
The current free Edge TTS voice reads lyrics; it does not sing. The existing animasi.py renderer creates moving original 2D cartoon characters, not cinematic 3D. Jobs are marked needs_review and assets stay private. No YouTube upload occurs. A true sung vocal and consistent cinematic 3D scenes need separate music/audio generation and 3D video generation services; verify availability, price and licensing before enabling them.
