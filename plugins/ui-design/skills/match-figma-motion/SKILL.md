---
name: match-figma-motion
description: >-
  How to match an animation, motion or prototype from Figma in code, by fitting
  the author's screen recording frame by frame instead of guessing from end-frame
  renders. Use when asked to match, rebuild or reproduce a Figma animation, a
  Smart Animate prototype, a moving background or a motion that looks off.
metadata:
  version: "2.0.1"
---

# Matching a Figma animation

Load `figma:figma-use` before any `use_figma` call. `figma:figma-implement-motion` covers motion
Figma stores as keyframes; this skill covers prototype motion (variants plus Smart Animate), where
`get_motion_context` returns nothing.

## 1. Rebuild the visual from Figma's source

Do not stitch end-frame renders and guess the gaps. Read the node with a read-only `use_figma`
script:

- Fills: `imageTransform`, `scaleMode`, filters, opacity, `blendMode`, `imageHash`.
- Effects: background blur radius, noise, blend layers.
- Differences between the variants.

Smart Animate between variants that differ only in an image fill's `imageTransform` is a pan of
that image.

## 2. Model the pipeline from the source image

Map card pixels to image coordinates through the `imageTransform`. Build per-pixel features (bins
of the source luminance), apply the blur, and fit the colour mapping by linear least squares. The
model then covers the whole travel path with nothing guessed.

## 3. Fit the author's screen recording

1. Extract frames with ffmpeg at about 10 fps.
2. Locate the card by correlating the static text and button region.
3. For each frame, find the motion position that matches best.
4. Compare candidate models (pan against crossfade) by per-frame error.
5. Fit the timing curve (cubic-bezier) to the per-frame positions.

CSS `alternate` reverses the easing on the way back. To ease out both ways, use keyframes at
0%, 50% and 100% with `animation-timing-function` on each keyframe.

## 4. Calibrate colours against the recording

Figma's exported renders (`get_screenshot`) can come out lighter than what Figma draws on screen,
so calibrate against the recording. Check per-region differences as well as the whole-card
average, since a near-white card hides colour gaps in the mean.

## 5. Implement the moving background

A decorative moving background is a `::before` with `background-image`, sized in container query
units so it keeps its aspect ratio, animating `background-position`:

```css
.card { container-type: size; }
.card::before { background-size: max(Xcqw, Ycqh) auto; }
```

## 6. Screenshot a running animation

Seek with the Web Animations API:

```js
document.getAnimations().forEach(a => { a.pause(); a.currentTime = ms; });
```

Overriding `animation-delay` does not reliably reach `::before`.

## 7. Hand over the comparison

Build an exact side-by-side video from deterministically seeked frames, since Playwright's
`recordVideo` drops frames. Save it in the handover folder the domain's rules name and open it in Finder.
