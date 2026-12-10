---
name: design-canvas-mockup
description: >-
  Mocks up a feature on a Claude Design canvas until the user approves every
  screen, writes a plan holding every technical decision, then hands the build
  to a smaller model. Use when asked to mock up a feature or screens, design
  something before building it, or iterate on a design with Claude.
metadata:
  version: "4.1.2"
---

# Claude mockup

A change to a mockup needs seconds, but a change to a real build needs minutes of fixing.
Make every visual decision on the canvas first, and build once.

## 1. Mock up

Open a Design canvas: the Artifact tool's `quickstart` with `intent: "design"`, or
`/design <brief>` in Claude Code. Give the user its link.

- **Start from the codebase.** Before drawing anything, read the components, tokens and
  screens the feature touches, and evolve them. Don't invent new components. Name the
  component each frame reuses.
- **One row per version.** Each round of feedback adds a new row under the last one, with
  the changes made. Keep every older row, since comparing versions is how the user spots a regression.
- **Show options side by side.** Where the user hasn't picked a direction, put two or three
  options in one row and label each one.
- **Handle feedback per frame.** The user may paste a screenshot of a frame or comment on the
  canvas. Answer each point against the frame it names.
- **Quiz the user.** Ask numbered questions about the open decisions, so they can reply
  "2 -> yes" without rereading the boards.
- **Review before the plan.** When the user thinks the boards are done, send the canvas link
  to a few fresh agents, each one reviewing as a designer from a different angle (layout,
  accessibility, consistency with the codebase). Add a new row with any fixes the user
  accepts.

Move on only when the user approves the boards.
- **Build from the real sources.** When the work has Figma frames, read them through the Figma MCP, and reuse the design system and the components in the repo's UI libraries (for example a shared `components/Pill`). Where there are frames and the Figma MCP is not signed in, stop and get it signed in before drawing. Before the first board, confirm the Figma read succeeded (when there are frames) and list the repo components you reuse.

## 2. Plan

Write a plan holding every technical decision, so the build needs no judgement calls:

- each frame mapped to the files and components it changes
- data, state and API changes
- edge states the boards show (empty, loading, error)
- what is out of scope

Link the approved row of the canvas from the plan. The user approves the plan.

## 3. Build

Hand the plan and the canvas link to a smaller model, such as a Sonnet agent. When it
finishes, compare the running build against the approved row, and send any differences
back to the same agent.
