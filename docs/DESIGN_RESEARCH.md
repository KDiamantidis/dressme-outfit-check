# Design research note: dressme Outfit Check

Scope: patterns only. We keep our identity (ivory #F3EEE6, near-black text, Cormorant Garamond + Jost, thin rules, white space) and our flow.

How reliable is this? Several big retail and magazine sites blocked automated reads (403 or refused), and the others returned text, not CSS. So only a few facts below are read from pages. The rest are common conventions for this kind of site. They are marked "(convention)". Check them by eye before you rely on them.

## 1. What the best ones do well

Product cards (luxury retail)
- Portrait photos, not squares. One large retailer serves product images at 2:3 on white, padded and anchored to the bottom, so every garment sits on the same baseline (read from image URLs). Others use 3:4 or 4:5 (convention).
- The photo does the work. The caption is small and quiet: brand or label in small caps or uppercase, product name in regular weight, price below. Three lines at most (convention).
- Grid: 2 columns on a phone with about 8-12 px gutters, 3-4 columns on desktop, with generous row gaps of about 24-40 px (convention).
- No borders or shadows on cards. The photo edge is the card edge.

Editorial magazines
- Hierarchy is made with a few steps: a small uppercase category tag, a large serif headline, then a one-line standfirst in a lighter sans. Kinfolk-style pages group content into named modules, each with a "View all" link (read from page structure).
- Thin 1 px rules separate sections instead of boxes. Sections are named, not decorated.
- Serif for headings and sans for body is the standard pairing. Scale jumps are big (about 2.5-3x between body and headline).

AI stylist and outfit-rating apps (App Store listings, vendor claims only)
- One headline score (0-100), then a short breakdown (fit, colour, style, occasion, cohesion) and one line on what to change.
- After the score, they show about three alternative looks. Closet-first apps only suggest pieces you own.
- Weak spot: many do not say how the score is built. Showing short reasons per piece is how we can look more honest.

Digital wardrobe apps (from one comparison article)
- Closet is a category grid of cut-out items on clean backgrounds. Clean cut-outs decide how good collages look.
- Outfits are collages or a canvas. A shuffle control mixes pieces. Selecting one item opens "outfits that include it".
- The better-reviewed apps feel calm and elegant. The worse ones are cluttered by ads and mixed layouts.

Looks and "complete the look"
- A look is shown as a row of pieces on one shared neutral ground, often with a number or name. Studio-photo carousels show a slide counter such as "2 / 6" (read from a page).
- Swipe rows on a phone show a partly cut next card (peek about 10-15%) so people know they can scroll (convention).

Scores and choices
- Colour carries meaning once. Ring or bar, a number in the centre, and a plain word next to it.
- Choices are shown as chips or small cards with one selected state. Selected = dark fill or a 1-2 px dark outline.

Motion and mobile (convention)
- Motion is short: 150-250 ms for taps, 300-500 ms for entrance, ease-out. Rings and bars fill once on first view.
- Sticky bottom action bar for the main button on phones. Bottom sheets for secondary choices (detents: medium and large, a small grabber, dismiss by swipe down or tap outside).
- Respect "reduce motion". Tap targets at least 44 px.

## 2. What fits dressme and what does not

Fits
- Uniform portrait product tiles on a warm off-white ground, with quiet captions.
- Uppercase micro-labels, thin rules, named sections: this is already our editorial voice.
- Score = one number + one colour ring + one plain sentence.
- Look = number + one intention line + a row of pieces + reasons.
- Peeking swipe row for looks and wardrobe on a phone.
- Sticky primary button on a phone.

Does not fit (skip)
- Dense retail filters, mega menus, price sorting, promo banners, badges like "new" or "sale".
- Social feeds, moodboards, planners, stats pages: too much for a 48-hour build and off our flow.
- Heavy parallax, autoplay carousels, large hover effects (touch first).
- Opaque scores with many sub-scores. We keep one score plus reasons.
- Drag-and-drop canvas. Our tap-to-pick wardrobe is faster to understand.

We do not copy any brand's name, logo, text, images or exact layout. Nothing above is a quote.

## 3. Prioritised changes (low risk, CSS and small markup)

1. Product photos in one uniform 4:5 frame, `object-fit: contain`, on a slightly warmer tile (for example #EDE6DA or white at 60%), no border, 2-4 px radius or none. Why: mixed photo shapes look messy; a shared frame makes any wardrobe look like one collection.
2. Captions: uppercase micro-label 11-12 px, 0.12em tracking, Jost 500, for the piece type; name in Jost 14-15 px regular below; max two lines with ellipsis. Why: quiet, scannable, same as the editorial sites.
3. One accent system only for the score: red-yellow-green lives on the ring and fit % badges only. Everything else stays ivory, near-black and grey. Why: colour then means "how good", nothing else.
4. Score block: ring about 120-140 px on a phone, number in Cormorant 48-56 px in the middle, a one-sentence verdict beside or under it. Fill the ring once, 700-900 ms ease-out, on first view. Why: understood in a second; a short fill adds life without noise.
5. Look cards: big thin "01 / 02 / 03" numeral in Cormorant, an intention line in italic (for example "Warm and dark for a cold night"), then a 3-5 piece row in the 4:5 tiles, fit % badge top-right, thin 1 px rule between looks. Why: matches the magazine feel and the "complete look" pattern.
6. Piece reasons: collapse under each look ("Why?" toggle), one line per piece, 13-14 px, grey #5A554D. Show only the first reason by default on a phone. Why: honest scores without a wall of text.
7. Phone swipe rows for looks and wardrobe: `scroll-snap-type: x mandatory`, cards 78-82% of width so the next one peeks, hide the scrollbar, a small "1 / 3" counter. Desktop: 3 looks side by side in a grid. Why: tells people it scrolls; keeps vertical length short.
8. Sticky bottom bar on phones for the main button ("Check my outfit" and later "Compare with another place"): ivory with a 1 px top rule, safe-area padding, 48-52 px high button. Why: the main action is always one tap away.
9. Spacing scale: use 4/8/16/24/40/64 only. Section gap 40-64 px on a phone and 80-96 px on desktop; content max-width about 1120-1200 px; body text 16 px (never smaller on inputs, to stop iOS zoom). Why: white space is our identity; a fixed scale keeps it even.
10. Motion kit, small: tap feedback `transform: scale(.98)` for 120 ms; fade-and-rise of 8 px for result sections, 300-400 ms, staggered by 60-80 ms; research steps tick in one by one with a thin progress line; all disabled under `prefers-reduced-motion`. Why: the live research feels alive, nothing bounces.
11. Selected state for chips and wardrobe tiles: 1.5 px near-black outline plus a small check, not a colour change. Why: works for colour-blind users and does not fight the score colours.
12. "Other combinations" and "Also works" as compact one-line rows (small tile thumbnails 48-56 px + piece names + % at right, 1 px rules between). Why: clearly secondary to the 3 main looks, easier to scan than more big cards.

## 4. Sources (studied for patterns only)

Read, with usable detail:
- SSENSE women listing (product image ratio, background): https://www.ssense.com/en-gr/women
- Zalando Norway home (look carousel with counter, skip links): https://www.zalando.no/
- Kinfolk home (module structure, labels, standfirsts): https://www.kinfolk.com/
- Whering, "best styling apps" comparison (wardrobe and outfit-builder patterns): https://whering.co.uk/best-styling-apps-2025
- Search results for digital wardrobe apps (Whering, Acloset, Stylebook; Good On You test): https://goodonyou.eco/wardrobe-organising-apps/
- App Store listings for AI outfit-rating apps (score and alternatives patterns; vendor claims): https://apps.apple.com/app/id6770057781 , https://apps.apple.com/app/id6761642702 , https://apps.apple.com/ca/app/stylesense-ai/id6746671017

Tried, but blocked or empty (so not used as evidence):
- Net-a-Porter, Mr Porter (403), Vogue (not fetchable), Matches (placeholder page), Baymard product-list article (paywalled summary), Apple HIG sheets (title only; sheet detents above are from general knowledge).

Lines marked "(convention)" are general web practice and not read from those pages.
