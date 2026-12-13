---
name: nongtrai-motion
description: Plan, implement, and verify purposeful motion for the Nông trại frontend while preserving accessibility, performance, and existing product behavior.
---

# Nông trại Motion

Use this skill for a frontend request that adds, changes, diagnoses, or reviews motion. Read [MOTION_SYSTEM.md](../../../docs/design/MOTION_SYSTEM.md) first, then inspect the existing component, CSS tokens, and route before editing.

## Choose the smallest suitable motion

- **Ambient:** continuous decorative movement only when it establishes place or atmosphere. It belongs mainly on public introduction areas. Do not place an animated Canvas, particles, or moving background behind Weather, forms, chat, or admin data by default.
- **Entrance:** use one short, ordered entrance to establish hierarchy when a route first appears. Never hide essential content while waiting for an animation.
- **Scroll:** use reveal, parallax, or a sticky story only when scroll explains a real sequence. Keep text stationary and keep native scrolling.
- **Interaction:** use hover, press, drawer, tab, modal, loading, success, and error motion to explain an action or changed state.
- **Data:** animate transitions between real Weather/RAG states without inventing numbers, interpolating an unknown forecast, or disguising stale data.

## Reuse reference code deliberately

The project reference at `design-references/living-weather/` is a Canvas 2D landscape for the Landing Hero only. Its reusable method is: independent layers, one `requestAnimationFrame` loop, modulo-based cloud wrap, `ResizeObserver`, capped device-pixel ratio, and cleanup on unmount. The integrated Landing Canvas is a product-mandated always-on exception; do not copy its clouds, sunrise, leaves, or always-on policy into unrelated routes.

For ordinary UI motion, prefer the shared `frontend/src/components/motion.tsx` primitives and CSS tokens. Prefer CSS transitions/keyframes for opacity and transform. Introduce a library only when native CSS and the existing primitives cannot express the interaction safely.

## Implementation safeguards

- Respect `prefers-reduced-motion` in CSS and JavaScript for UI, scroll and interaction motion. The public Landing Living Weather Canvas is the sole explicit always-on exception and must stay slow, decorative and pointer-transparent.
- Use `transform` and `opacity` for UI movement. Keep Canvas work within a single loop; cap DPR at 2; cancel frames, observers, and listeners on unmount.
- Keep decorative layers behind content with `pointer-events: none`; check z-index, clipping, focus rings, and mobile overflow.
- Preserve API calls, Weather values, authentication, routing, and business logic unless the task explicitly includes them.
- Do not add continuous motion solely because a page is being polished. Admin and data-dense routes normally use interaction and data-state feedback only.

## Visual verification is required

Do not conclude motion works from a CSS declaration, `animationPlayState`, or a successful build. Run the app and inspect the rendered route:

1. Record or compare frames at the specified intervals; for ambient motion use 0, 5, 15, and 30 seconds.
2. Check an actual changed visual region or coordinates between frames.
3. Exercise hover/press and the relevant scroll path.
4. Check desktop and mobile for clipping, overflow, and overlays.
5. Check reduced-motion separately: the Landing Canvas must keep painting, while nonessential entrance, scroll and interaction motion rests.
6. Check browser console, typecheck, and production build.

Common failures to rule out: a reduced-motion media query disabling all layers, a stale frontend bundle, a keyframe overridden by higher specificity, animation completing before the user sees it, a transformed ancestor breaking a fixed diagnostic panel, canvas hidden beneath an overlay, or a resize loop that does not repaint.
