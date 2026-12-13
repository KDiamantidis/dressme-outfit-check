# Night 2 plan: make it look great, finish the wardrobe logic, prepare deploy and video

Read docs/PROGRESS.md and README.md first. Finish any unfinished task from my last message first. Then work through this file from top to bottom WITHOUT waiting for me. I am asleep until about 10:00–12:00 Oslo time. Log everything in docs/PROGRESS.md.

Submission closes Sunday 13 Dec, 16:00 Oslo time. When I wake up I must only: deploy, record the voice-over, and submit. Prepare everything so that this takes under 3 hours.

## Rules
- Same rules as before: low memory (1 server, 1 browser, max 2 subagents, never two that start servers/browsers), never commit secrets, all tests pass before each commit, nothing on BoxLite.
- No real Gemini calls before 09:00 Oslo. After 09:00: budget max 15 fast + 15 main calls in total.
- Google Places: max 40 real calls tonight in total. Pixabay: max 120 more requests, same rules (download once, credits, no mass downloading).
- **Scope: nothing more, nothing less.** Do not invent new features. Only the items below.
- **Feature freeze 08:00 Oslo.** After that: only bug fixes, real-run checks, recordings and video material.

## 1. Design research and polish (concept stays the same)
1. Research the websites closest to ours in concept and feel: luxury fashion e-commerce and editorial sites, AI stylist / outfit apps, and wardrobe apps. Look at layout, typography, product cards, how they show outfits, scores and choices, spacing, motion, mobile. Write a short `docs/DESIGN_RESEARCH.md`: what they do well and what fits dressme. Learn patterns only; never copy any brand's name, logo, text, images or exact layout.
2. Keep our concept and identity (ivory, near-black, Cormorant Garamond + Jost, editorial feel, the same flow). Decide yourself what to change so it looks clearly premium and polished, and what to leave. Use my design skills (Impeccable, taste-skill, Emil Kowalski animation skills) if available. Keep it simple: a real user must understand every screen in seconds.
3. Check every screen on phone (390) and desktop (1280) with Playwright. No clutter, no technical words, no API names in the user-facing UI.

## 2. Wardrobe: many more clothes, combinations with percentages
1. Sample wardrobes: at least 80 pieces per style (Menswear, Womenswear), with real variety so that similar pieces exist (several black dresses, several white shirts, several sneakers, several coats...). Label each photo yourself (no Gemini): name, type, colour, style, formality, warmth, and details (material, sleeves, length, fit). Every piece needs a photo.
2. Combinations: the result shows up to 3 complete looks, each with a fit % badge (number in a circle, ring red 0 → yellow 50 → green 100), and under each look "Other combinations" (up to 3 more) with their % so the user sees the range of options. Never show combinations below ~60%.
3. Similar pieces: when several pieces are close (e.g. 3 black dresses), the look says in one short plain line why this one was picked over the others (e.g. "Long sleeves: warmer for the walk home at −8°C", "Satin: dressier for this crowd") and shows the others as "Also works" with their own small %.
4. All of this stays within ONE reasoning call per check. Combinations and % for the extra options can be computed in code from the ranking (formality, warmth for the night and trip, colour with kept pieces, details, age/style if given), clearly consistent with the model's main looks.
5. If not done yet: the nearby-venues fallback (2–3 similar nearby venues when the venue's photos show fewer than 3 guests).

## 3. After 09:00: real checks and new recordings
1. Run real checks (budget above) to confirm the latest features work with the real model: Work-Work (menswear, walking), VOG CLUB (womenswear and menswear, taxi), one photo-based outfit, one outfit built from wardrobe pieces.
2. Fix prompt/validation problems found, re-run only what failed.
3. Re-record the demo replays with these real runs, so `/?demo=1` shows the final app with real agent output (no code-made estimates where real ones exist).

## 4. Prepare the deploy (no BoxLite actions)
1. Docker image builds, starts with only env vars, `TZ=UTC`, health check OK, one mocked check inside the container OK.
2. DEPLOY.md: a short numbered checklist I can follow in 20 minutes, with the exact env vars and values for production (MAX_REQUESTS_PER_IP_PER_DAY=10, model chains, etc.), what to click in BoxLite, and how to test the live URL. Open questions at the top.

## 5. Prepare the video (I record only the AI voice tomorrow)
1. Update `docs/submission/video_script.md` for a 2:30–3:00 video showing the full flow: choose city and venue → time and trip → about you → outfit (wardrobe pieces / photo) → live research steps → result with looks, %, reasons, "why this one", weather and trip → compare another place → closing. Simple English, short sentences for an AI voice, with exact timings per scene.
2. Record the screen for every scene with Playwright from `/?demo=1` at 1920×1080 (smooth, no mouse jumps, readable pace, realistic typing). Save scene clips in `docs/submission/video/` (MP4 if ffmpeg is available, else WebM), plus one full silent cut that follows the script timings.
3. Save the voice-over text as one plain file `docs/submission/video/voiceover.txt` with scene markers and timings, ready to paste into an AI voice tool.
4. Final slides, cover, description and README must match the final app exactly.

## Finish
- All tests pass, everything committed, working tree clean.
- docs/PROGRESS.md ends with a short morning checklist for me: deploy steps, voice-over, video assembly, submission form fields (with the text to paste), and what to check before pressing submit.
- Then stop.
