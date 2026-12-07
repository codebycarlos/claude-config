---
name: accessibility-rules
description: The accessibility rules frontend work has to meet, WCAG 2.2 AA under the A11Y.md Standard profile. Read before writing or reviewing any UI code - components, forms, modals, navigation, charts, colour, focus handling - and when asked whether something is accessible.
metadata:
  version: "2.1.0"
---

# Accessibility

Frontend work follows `references/A11Y.md` in this skill, a vendored copy of
[A11Y.md](https://github.com/fecarrico/A11Y.md/blob/main/docs/en/A11Y.md) (version 2.0.0,
fetched 27 Aug 2026). Apply the **Standard (AA)** profile without asking.

Read `references/A11Y.md` first. It carries the core rules (semantics, contrast, focus, target
sizes, forms, media) and links each component-specific guide: read the one for the
component you are touching (`guide-modals.md`, `guide-forms.md`, `guide-charts.md`) before
writing it.

Following it makes the work certifiable; only human validation with assistive technology makes
it certified. Say when a change needs that check rather than claiming compliance.

To refresh the vendored copy, re-fetch the doc and its `references/guide-*.md` files from the
repository above and note the new version and date in this file.

A control that cannot be used says why on hover and on focus ("New on this branch: no base version to compare against"), never a greyed-out button with no explanation. Do not hide a control conditionally: show it disabled with the reason, or it looks missing. Prefer making the control useful over disabling it. Use `aria-disabled="true"` with a disabled look and a tooltip, since the `disabled` attribute stops hover events in some browsers and a `title` never shows.
