# Motion Design System — Nông trại

## Purpose

Motion should make the current context, action, or change easier to understand. It is never proof of live weather, crop health, or an agronomic recommendation. The system is intentionally layered: a route may use a small interaction transition without inheriting a moving background.

The shared implementation lives in `frontend/src/components/motion.tsx` and `frontend/src/styles.css`. The Landing-only Canvas reference is `frontend/src/components/living-weather-background.tsx` with `living-weather-scene.ts`; its original source remains under `design-references/living-weather/`.

## Principles

1. **Purpose first.** Name the user-visible change before choosing an effect.
2. **One hierarchy cue at a time.** A page entry or story can lead; surrounding content stays quiet.
3. **Data remains literal.** A value animation must not imply a forecast or measurement that was never returned by the API.
4. **Motion is optional.** Every route remains understandable when all nonessential movement rests.
5. **Native interaction remains native.** No scroll-jacking, forced playback, or control blocked by animation.

## Categories

| Category | Use when | Preferred implementation | Avoid |
| --- | --- | --- | --- |
| Ambient | The Landing Hero needs an atmospheric sense of place | Canvas 2D/RAF or a small CSS loop | Background animation on forms, Weather, chat, or admin by default |
| Entrance | A route or one key object needs an initial hierarchy | One opacity/translate sequence | Delaying every card or hiding required content |
| Scroll | Scroll tells a real multi-step story | Existing `ScrollStory` / `ScrollScene` | Moving reading text or hijacking the wheel |
| Interaction | A click, hover, selection, modal, or navigation changes state | CSS `transform`/`opacity` transitions | Tilt, unnecessary bounce, or unrelated loops |
| Data | Loading, status, chart, or streamed response changes | State-based transition/skeleton | Animated or interpolated fake Weather values |

## Timing, easing, and intensity

Use the shared tokens: `--motion-duration-instant` (120 ms), `--motion-duration-ui` (180 ms), `--motion-duration-enter` (620 ms), `--motion-duration-story` (760 ms), `--motion-ease`, and `--motion-ui`.

- Micro interaction: 120–180 ms; a button may lift 1–2 px and press back down.
- Panel/modal/tab: 180–320 ms; change opacity and at most 8–16 px of translation.
- Route entrance: 420–700 ms; one ordered sequence, not a grid of repeated fades.
- Continuous atmosphere: 12–30 seconds for a clearly visible large layer; independent, seamless cycles. It should remain visually secondary to content.
- Scroll-linked position: derive from scroll in `requestAnimationFrame`; use bounded distance and do not animate text bodies.

Intensity is low for data and task routes, medium for onboarding, and may be higher only for the public Landing Hero. Prefer an obvious motion in one meaningful layer over many nearly invisible effects.

## Continuous motion lifecycle

For RAF/Canvas scenes, maintain a single loop. Draw layers from a shared elapsed time; wrap travel with modulo arithmetic instead of snapping at the edge; use `ResizeObserver` and a DPR cap of 2; cancel `requestAnimationFrame`, observers, and media-query listeners on unmount. A canvas must be decorative (`aria-hidden`, `pointer-events: none`) and behind the semantic content.

The Living Weather scene contains clouds, leaves, mist, and an artistic sunlight cycle. Those visuals are landscape-specific; reusable parts are its lifecycle and verification approach, not the scenery itself.

## Responsive and reduced motion

Canvas dimensions follow the actual Hero bounds. UI motion must work on desktop, tablet, and phone without horizontal overflow or controls covered by an overlay.

When `prefers-reduced-motion: reduce` is enabled:

- Stop continuous RAF/CSS loops and draw a calm initial frame, except the product-mandated Living Weather Canvas on the public Landing Hero.
- Remove nonessential entrance and scroll movement.
- Show all content and final states immediately.
- Keep useful state feedback readable without relying on motion alone.

### Landing Living Weather exception

The public Landing Hero Canvas is an explicit product decision and remains active for every browser session, including when `prefers-reduced-motion: reduce` is reported. Keep it slow, decorative, pointer-transparent and limited to one DPR-capped RAF loop. Do not extend this exception to UI entrances, scroll storytelling, forms, Weather, chat, or admin routes.

## Page guidance

- **Landing:** Living Weather ambient scene, one hero entrance, and existing scroll storytelling are appropriate.
- **Weather bulletin/forecast:** use state and chart transitions only for real returned values; no decorative Canvas by default.
- **Question and answer:** message entrance, loading/streaming feedback, and citation/context changes; keep the conversation calm.
- **Garden management:** card, form, modal, and navigation feedback; favor clarity during edits.
- **Admin:** status and data-visualization transitions only; no moving background.

## Performance and functional safeguards

- Favor transform and opacity; avoid animating layout properties in repeated interactions.
- Do not add an animation library unless the existing CSS/React primitives cannot meet a concrete requirement.
- Do not change APIs, routing, authentication, or forecast/RAG data to implement motion.
- Never let a decorative loop consume pointer input or obscure an action.

## Visual acceptance checklist

1. Confirm the expected route and current frontend bundle are rendered.
2. For ambient scenes, compare visible frames at 0, 5, 15, and 30 seconds. At least one layer must visibly change and still be running at 30 seconds.
3. Check hover/press and any relevant scroll interaction.
4. Check 1440×900 and 390×844 for clipping, overlays, and horizontal overflow.
5. Check reduced-motion both at initial load and after a media-preference change: Living Weather must continue, while nonessential UI entrance and scroll motion rests.
6. Review console errors, typecheck, and production build.

Do not mark an effect complete merely because its source declares a keyframe or reports `running`.
