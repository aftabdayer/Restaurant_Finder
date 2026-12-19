---
name: "Restaurant Finder Editorial Dark"
description: "A calm, editorial dark-theme design system for personalized dining discovery and side-by-side restaurant comparison."
---

## Overview

Restaurant Finder Editorial Dark is designed for focused, high-confidence dining discovery. Rather than feeling like a loud promotional marketplace, the interface behaves like a trusted culinary guide: quiet charcoal surfaces recede behind warm ivory typography, restrained amber accents mark active choices and ratings, and muted sage signals live availability. Every layout decision prioritizes scannability and effortless comparison across rank, cuisine, cost for two, and AI-grounded rationale.

## Colors

The palette pairs deep charcoal grounds (`#111315`) and elevated slate surfaces (`#1B1F22`) with warm ivory ink (`#F4F1EA`) to eliminate harsh glare. A single restrained amber accent (`#F2A65A`) guides primary actions, selected filters, and rating highlights, while muted sage (`#7FA88B`) communicates positive status and subtle borders (`#30363A`) define structure without visual noise.

```yaml
colors:
  primary: "#F2A65A"
  on-primary: "#1F1406"
  primary-container: "#332516"
  on-primary-container: "#F6BE82"
  secondary: "#A1A6AA"
  on-secondary: "#111315"
  secondary-container: "#24292D"
  on-secondary-container: "#D6D8DA"
  background: "#111315"
  on-background: "#F4F1EA"
  surface: "#111315"
  on-surface: "#F4F1EA"
  surface-container-low: "#16191C"
  surface-container: "#1B1F22"
  surface-container-high: "#23282C"
  surface-container-highest: "#2C3237"
  on-surface-variant: "#A1A6AA"
  outline: "#7A8288"
  outline-variant: "#30363A"
  success: "#7FA88B"
  on-success: "#0F1A12"
  success-container: "#1A281E"
  on-success-container: "#A8CCB2"
  warning: "#E5B567"
  on-warning: "#1E1608"
  warning-container: "#292216"
  on-warning-container: "#F2CE91"
  error: "#E57A7A"
  on-error: "#210A0A"
  error-container: "#2C191A"
  on-error-container: "#F4B4B4"
```

## Typography

A dual-family editorial pairing balances warmth with analytical clarity: **Crimson Pro** brings measured editorial authority to the main page heading, while **Commissioner** handles all interface controls, metadata, and AI explanations with crisp legibility. **Spline Sans Mono** is reserved for rank indices and numeric alignment where needed.

```yaml
typography:
  display-lg:
    fontFamily: "Crimson Pro"
    fontSize: 40px
    fontWeight: 600
    lineHeight: 46px
    letterSpacing: -0.5px
  display-lg-mobile:
    fontFamily: "Crimson Pro"
    fontSize: 32px
    fontWeight: 600
    lineHeight: 38px
    letterSpacing: -0.4px
  headline-lg:
    fontFamily: "Crimson Pro"
    fontSize: 28px
    fontWeight: 600
    lineHeight: 34px
    letterSpacing: -0.3px
  headline-md:
    fontFamily: "Commissioner"
    fontSize: 20px
    fontWeight: 600
    lineHeight: 28px
    letterSpacing: -0.2px
  title-md:
    fontFamily: "Commissioner"
    fontSize: 16px
    fontWeight: 600
    lineHeight: 24px
    letterSpacing: -0.1px
  body-lg:
    fontFamily: "Commissioner"
    fontSize: 15px
    fontWeight: 400
    lineHeight: 24px
    letterSpacing: 0px
  body-md:
    fontFamily: "Commissioner"
    fontSize: 14px
    fontWeight: 400
    lineHeight: 22px
    letterSpacing: 0px
  body-sm:
    fontFamily: "Commissioner"
    fontSize: 13px
    fontWeight: 400
    lineHeight: 19px
    letterSpacing: 0px
  label-lg:
    fontFamily: "Commissioner"
    fontSize: 14px
    fontWeight: 600
    lineHeight: 20px
    letterSpacing: 0.1px
  label-md:
    fontFamily: "Commissioner"
    fontSize: 12px
    fontWeight: 500
    lineHeight: 16px
    letterSpacing: 0.2px
  label-sm:
    fontFamily: "Commissioner"
    fontSize: 12px
    fontWeight: 500
    lineHeight: 14px
    letterSpacing: 0.3px
  mono-md:
    fontFamily: "Spline Sans Mono"
    fontSize: 13px
    fontWeight: 500
    lineHeight: 18px
    letterSpacing: 0px
```

## Layout & Spacing

Desktop uses a centered max-width container (`1280px`) with a compact top navigation bar and a two-column workspace: a `340px` left filter rail paired with a fluid right-hand results column separated by a `32px` gutter. Mobile (`< 1024px`) collapses to a single-column stack with a collapsible filter drawer/panel so recommendations and the primary "Find restaurants" action remain immediately accessible. All spacing adheres to a `4px` base unit (`8px`, `12px`, `16px`, `20px`, `24px`, `32px`).

```yaml
spacing:
  xs: 4px
  sm: 8px
  md: 12px
  lg: 16px
  xl: 24px
  2xl: 32px
  3xl: 48px
```

## Elevation & Depth

Hierarchy relies on **tonal surface stepping** paired with **low-contrast 1px outlines** (`#30363A`). Primary canvas sits at `#111315`, cards and the filter panel step up to `#1B1F22`, and interactive hover or selected containers step to `#23282C`. Shadows are subtle, dark, and diffused (`0 8px 24px -8px rgba(0, 0, 0, 0.45)`)—never glowing or neon. Pure `#000000` backgrounds and heavy gradients are strictly avoided.

## Shapes

Cards, filter panels, and inputs use calm, approachable rounded corners (`12px` for inputs/banners, `16px` for cards and panels) with pill-shaped (`9999px`) cuisine chips, status badges, and rank indicators.

```yaml
rounded:
  sm: 6px
  DEFAULT: 10px
  md: 12px
  lg: 16px
  xl: 20px
  full: 9999px
```

## Motion & Micro-interaction

Interactions are crisp and immediate. Hover, focus-ring, and chip-selection transitions complete in `120ms` with `ease-out`. Collapsible mobile filter panels and state transitions decelerate smoothly over `220ms`. Nothing pulses or loops decoratively.

```yaml
motion:
  state-change:
    duration: 120ms
    delay: 0ms
    timingFunction: ease-out
  surface-enter:
    duration: 220ms
    delay: 0ms
    timingFunction: cubic-bezier(0.2, 0, 0, 1)
```

## Voice & Content Strategy

Copy is calm, culinary, and matter-of-fact—never hyperbolic or promotional.
- **Capitalisation:** Sentence case across all headings, labels, buttons, and notices (`Find your next favorite.`, `Find restaurants`, `Any budget`).
- **Action labels:** Direct verb phrases (`Find restaurants`, `Reset filters`, `Try again`).
- **Transparency & states:** Relaxed-filter notices explain clearly what changed without alarm (`Showing close matches — we broadened your minimum rating to 4.0 to include 4 strong options in SoHo.`). Empty and error states offer concrete next steps (suggested locations or a retry button).
- **Numbers:** Ratings use one decimal (`4.8 / 5`), cost for two uses currency without decimals (`$85 for two`), and all numeric metrics use `tabular-nums`.

## Components

Component implementations live as individual HTML sticker sheet files in
`components/`. Each file contains the canonical, styled HTML components with
`<!-- COMPONENT: name -->` comment markers. Read each file before use.

- **Banner** → `@components/banner.html` — `banner-info`, `banner-with-action`, `banner-dismissible`
- **Button** → `@components/button.html` — `button-primary`, `button-icon`, `button-with-icon`
- **Card** → `@components/card.html` — `card-elevated`, `card-action`, `card-interactive`, `card-interactive-2`
- **Chip** → `@components/chip.html` — `chip-action`, `chip-input`, `chip-with-icon`
- **Input Field** → `@components/input-field.html` — `input-field-text`, `input-field-icon`
