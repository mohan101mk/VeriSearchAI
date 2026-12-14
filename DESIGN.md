---
name: VeriSearch
description: A research workspace set as an accession register, where every source is filed under a number and every claim carries its audit stamp.
colors:
  box: "#2e3f4c"
  box-deep: "#24323d"
  box-raise: "#364957"
  box-line: "#455866"
  bone: "#eef1f2"
  fog: "#aebcc6"
  paper: "#fcfcfa"
  paper-shade: "#f3f4f2"
  ink: "#17212b"
  ink-soft: "#4a5662"
  ink-faint: "#636f7a"
  rule: "#dadfe3"
  buff: "#e9dcbc"
  buff-deep: "#dccb9f"
  buff-ink: "#3b2f17"
  verified: "#2c7a4b"
  check: "#9a5b07"
  conflict: "#b42318"
  verified-lift: "#7cc79a"
  check-lift: "#e3b35a"
  conflict-lift: "#f2958b"
typography:
  display:
    fontFamily: "Literata Variable, ui-serif, Georgia, serif"
    fontSize: "2.25rem"
    fontWeight: 600
    lineHeight: 1.12
    letterSpacing: "-0.02em"
    fontVariation: "'opsz' 60"
  headline:
    fontFamily: "Literata Variable, ui-serif, Georgia, serif"
    fontSize: "2rem"
    fontWeight: 600
    lineHeight: 1.15
    letterSpacing: "-0.015em"
    fontVariation: "'opsz' 48"
  title:
    fontFamily: "Literata Variable, ui-serif, Georgia, serif"
    fontSize: "1.3125rem"
    fontWeight: 600
    lineHeight: 1.375
    letterSpacing: "-0.005em"
    fontVariation: "'opsz' 24"
  body:
    fontFamily: "Literata Variable, ui-serif, Georgia, serif"
    fontSize: "1.0625rem"
    fontWeight: 400
    lineHeight: 1.72
    fontVariation: "'opsz' 16"
  quote:
    fontFamily: "Literata Variable, ui-serif, Georgia, serif"
    fontSize: "0.9375rem"
    fontWeight: 400
    lineHeight: 1.65
  figure:
    fontFamily: "Public Sans Variable, ui-sans-serif, system-ui, sans-serif"
    fontSize: "1.375rem"
    fontWeight: 600
    lineHeight: 1
    letterSpacing: "-0.01em"
    fontFeature: "'tnum'"
  wordmark:
    fontFamily: "Public Sans Variable, ui-sans-serif, system-ui, sans-serif"
    fontSize: "1.0625rem"
    fontWeight: 700
    letterSpacing: "-0.01em"
  ui:
    fontFamily: "Public Sans Variable, ui-sans-serif, system-ui, sans-serif"
    fontSize: "0.875rem"
    fontWeight: 400
    lineHeight: 1.375
  ui-small:
    fontFamily: "Public Sans Variable, ui-sans-serif, system-ui, sans-serif"
    fontSize: "0.75rem"
    fontWeight: 400
    lineHeight: 1.333
  label:
    fontFamily: "Public Sans Variable, ui-sans-serif, system-ui, sans-serif"
    fontSize: "0.6875rem"
    fontWeight: 600
    lineHeight: 1
    letterSpacing: "0.02em"
    fontFeature: "'tnum'"
rounded:
  hairline: "2px"
  tag: "3px"
  control: "4px"
  popover: "6px"
spacing:
  row-tight: "6px"
  row: "10px"
  bar: "12px"
  block: "16px"
  pane-trace: "20px"
  pane-report: "24px"
  pane-report-wide: "40px"
  section: "56px"
components:
  button-primary:
    backgroundColor: "{colors.buff}"
    textColor: "{colors.buff-ink}"
    typography: "{typography.ui}"
    rounded: "{rounded.control}"
    padding: "0 14px"
    height: "36px"
  button-primary-hover:
    backgroundColor: "{colors.buff-deep}"
    textColor: "{colors.buff-ink}"
  button-primary-unready:
    backgroundColor: "{colors.box-raise}"
    textColor: "{colors.fog}"
  button-outline-box:
    textColor: "{colors.bone}"
    typography: "{typography.ui}"
    rounded: "{rounded.control}"
    padding: "0 12px"
    height: "36px"
  button-outline-box-hover:
    backgroundColor: "{colors.box-raise}"
    textColor: "{colors.bone}"
  button-outline-paper:
    textColor: "{colors.ink}"
    typography: "{typography.ui-small}"
    rounded: "{rounded.control}"
    padding: "0 10px"
    height: "32px"
  button-outline-paper-hover:
    backgroundColor: "{colors.paper-shade}"
    textColor: "{colors.ink}"
  input-query:
    backgroundColor: "{colors.box}"
    textColor: "{colors.bone}"
    typography: "{typography.ui}"
    rounded: "{rounded.control}"
    padding: "0 12px"
    height: "36px"
  segment-depth:
    textColor: "{colors.fog}"
    typography: "{typography.ui-small}"
    rounded: "{rounded.tag}"
    padding: "0 10px"
  segment-depth-selected:
    backgroundColor: "{colors.box-raise}"
    textColor: "{colors.bone}"
  tag-source:
    backgroundColor: "{colors.buff}"
    textColor: "{colors.buff-ink}"
    typography: "{typography.label}"
    rounded: "{rounded.tag}"
    padding: "0 6px"
    height: "18px"
  tag-record:
    textColor: "{colors.fog}"
    typography: "{typography.label}"
    rounded: "{rounded.tag}"
    padding: "0 6px"
    height: "18px"
  tag-paper:
    textColor: "{colors.ink-soft}"
    typography: "{typography.label}"
    rounded: "{rounded.tag}"
    padding: "0 6px"
    height: "18px"
  accession-no:
    backgroundColor: "{colors.buff}"
    textColor: "{colors.buff-ink}"
    rounded: "{rounded.tag}"
    padding: "0 8px"
    height: "28px"
  citation-tag:
    backgroundColor: "{colors.buff}"
    textColor: "{colors.buff-ink}"
    typography: "{typography.label}"
    rounded: "{rounded.tag}"
    padding: "0 0.3rem"
    height: "1.15rem"
  citation-tag-hover:
    backgroundColor: "{colors.buff-deep}"
    textColor: "{colors.buff-ink}"
  citation-tag-pressed:
    backgroundColor: "{colors.ink}"
    textColor: "{colors.buff}"
  citation-tag-unknown:
    textColor: "{colors.conflict}"
    typography: "{typography.label}"
    rounded: "{rounded.tag}"
  evidence-drawer:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.ink}"
    width: "min(32rem, 100vw)"
  recorded-runs-menu:
    backgroundColor: "{colors.box-deep}"
    textColor: "{colors.bone}"
    rounded: "{rounded.popover}"
    padding: "6px"
    width: "min(26rem, calc(100vw - 2rem))"
---

# Design System: VeriSearch

<!-- Status, 2026-12-15. Recorded from the shipped frontend (frontend/src, Tailwind v4 @theme in frontend/src/index.css), not from intentions. The finish review returned "fix" with 8 material fixes; all 8 were applied and the verdict pass returned "ship", scoped to those fixes. This was an unattended run: the direction decision page was never served to the owner, so this direction (accession register, seed:bd415e8eacd39b33) is unconfirmed by them. Confirm or re-roll before treating it as settled. The conflicting state (doubled underline, double-bordered badge, doubled StatusLine) is implemented but appears in no recorded run, so no capture shows it. -->

## Overview

**Creative North Star: "The Accession Register"**

The run is an archive taking in evidence. The working record sits in a document box of slate (the trace pane, left); the finished document sits on bond paper (the report pane, right). Every retrieved source is accessioned: filed under a strictly sequential S-number on buff label stock, and that same label reappears in the report as the citation that opens the passage actually held. The auditor is the archivist, and its verdict on each sentence is a stamp drawn as a line under the text.

The system is dense and quiet. It is flat, ruled with hairlines, and near-rectangular. Two typefaces split the work: a records-office sans (Public Sans) for everything operational and every number, and a reading serif (Literata, optical sizes on) for the document itself. Colour carries a job or it is not used: slate and bone for the working record, ink and paper for the document, buff for what has been filed and for the one primary action, and three stamp inks for audit state, always paired with a line form. Motion is limited to the archive's own verbs: a tag stamps in, a filed line dries, the drawer slides out.

Rejected by the direction (unconfirmed by the owner, see status note): a chat transcript with source chips, and a dark AI dashboard with gradient accents.

**Key Characteristics:**
- Two surfaces with fixed jobs: slate box for the live working record, bond paper for the finished document.
- Buff label stock marks accessioned sources (S#) everywhere they appear, and the primary action.
- Audit state lives in line form (solid, dashed, doubled), with colour second.
- A fixed reading measure (68ch) with a shoulder column for claim tallies; extra width goes to the shoulder.
- Flat: hairline rules and tonal steps for structure; one shadow in the whole system, on the evidence drawer.
- Tabular figures on every number: cost, tokens, counts, S-numbers, timings.

## Colors

A cool slate-and-bone working record against a warm-white document, with one warm label stock and three stamp inks that each have exactly one meaning.

### Primary
- **Buff Label Stock** (buff): the accession tag fill (S1, S2 in the ledger, the register and inline citations), the primary Research button, the matched-passage highlight in the drawer, text selection, the hover and active wash on a claim, the focus ring on slate, the budget meter fill below 75% of cap, the running stage's node border, and the stage figure ("S1–S9 filed").
- **Buff Deep** (buff-deep): hover for buff surfaces; the left rule on an auditor's quoted passage.
- **Label Ink** (buff-ink): text on buff. Never use bone or ink on buff.

### Secondary (stamp inks)
- **Verified Green** (verified / verified-lift): the verified line form and its checkmarks. On paper the claim underline is this ink at 50% so a fully verified report reads calm.
- **Pencil Ochre** (check / check-lift): needs-check. Also the warning voice on slate: the mock-backend badge, form hints, remediation notices, budget meter fill from 75% to 95% of cap.
- **Stamp Red** (conflict / conflict-lift): conflicting claims, failed workers, a run failure, a citation to a source not in the register, and the budget meter fill at 95% of cap and above.

### Neutral
- **Document Box Slate** (box): the trace pane ground and form-field fill in the top bar.
- **Box Deep** (box-deep): the top bar, the mobile pane tabs, the page ground, popovers on slate.
- **Box Raise** (box-raise): hover and selected states on slate (rows, depth segment, ghost buttons); the unready Research button.
- **Box Line** (box-line): hairlines, timeline spine, and field borders on slate.
- **Bone** (bone): primary text on slate.
- **Fog** (fog): secondary text on slate; record-tone tag text.
- **Bond Paper** (paper): the report pane, the sticky audit bar, the drawer.
- **Paper Shade** (paper-shade): hover rows on paper, the quoted-passage block, code.
- **Archival Ink** (ink): primary text on paper; the pressed citation tag; the default focus ring.
- **Ink Soft** (ink-soft): secondary prose and UI text on paper.
- **Ink Faint** (ink-faint): metadata on paper (domains, counts, shoulder tallies).
- **Rule** (rule): hairlines and borders on paper; skeleton bars.

### Named Rules
**The Lifted Ink Rule.** Each stamp ink has two strengths. Use the base ink on paper and the `-lift` ink on slate. Never put a base ink on slate or a lifted ink on paper.

**The Label Stock Rule.** Buff means "filed" or "act here". It marks accession numbers, the primary action, and the reader's current selection. It never decorates a heading, a panel, or a chart.

**The Stamp Ink Rule.** Green, ochre and red are reserved for audit and run state. A stamp ink is never a brand accent, a link colour, or a category colour.

## Typography

**Display Font:** Literata Variable (with ui-serif, Georgia)
**Body Font:** Literata Variable for the document; Public Sans Variable (with ui-sans-serif, system-ui) for interface
**Label/Mono Font:** Public Sans at 0.6875rem semibold with tabular figures for tags; the system monospace only for code in reports

**Character:** A plain, legible records-office sans that files and counts, set against a bookish serif with real optical sizing that reads. The split is by job, not by hierarchy level: the report title and the drawer's anchor sentence are serif; the trace headline and the audit bar are sans.

### Hierarchy
- **Display** (600, 2.25rem, 1.12, -0.02em, opsz 60): the idle-state promise headline only.
- **Headline** (600, 2rem, 1.15, -0.015em, opsz 48): the report title.
- **Title** (600, 1.3125rem, 1.375, opsz 24): report section headings. Report h3 is 1.0625rem semibold.
- **Body** (400, 1.0625rem, 1.72, opsz 16): report prose at a 68ch maximum measure; lists at 1.68, blockquotes italic at 1.7 in ink-soft.
- **Quote** (400, 0.9375rem, 1.65): verbatim source passages in the drawer. The drawer's anchor sentence is 1.125rem at 1.6.
- **Figure** (Public Sans 600, 1.375rem, 1, tabular): the spent amount in the cost meter.
- **UI** (Public Sans, 0.875rem): trace headlines and messages, buttons, register rows. Section labels are UI semibold in sentence case.
- **UI Small** (Public Sans, 0.75rem): metadata, tallies, segmented control, secondary buttons.
- **Label** (Public Sans 600, 0.6875rem / 1rem, 0.02em, tabular): accession tags, worker IDs, ledger column heads, shoulder tallies.

### Named Rules
**The Serif-Is-the-Document Rule.** Literata sets only what the run produced or retrieved: the report, quoted passages, the claim under review, the idle-state promise and recorded-run questions. Every control, count and status is Public Sans.

**The Tabular Figures Rule.** Every number that can change or be compared (cost, tokens, counts, timings, S-numbers) uses tabular figures.

## Layout

A two-pane workspace under a single top bar, each pane scrolling independently in a full-height grid (`h-dvh`).

- **Top bar** (box-deep, 12px vertical padding, 16px/20px inset): wordmark, the query field taking all remaining width, the depth segmented control, the budget select, Research, and Recorded runs. All controls share a 36px height.
- **Panes at lg (1024px) and up:** slate trace pane left at 38 parts (never below 22rem), paper report pane right at 62 parts, separated by a single box-line hairline.
- **Below lg:** a Trace / Report tab strip on box-deep replaces the split; one pane shows at a time. Once a run exists, the question controls fold behind a "New question" button (or Stop while running), and Recorded runs collapses to its icon below sm.
- **Trace pane rhythm:** 20px inset; header, cost meter, then the vertical timeline with 24px between stages and a 1px box-line spine.
- **Report pane rhythm:** 24px inset (40px at lg); a sticky audit bar; prose blocks in a grid of `minmax(0, 68ch)` plus a 9.5rem shoulder at xl (1280px), 32px gutter. Below xl the shoulder is hidden and its information remains in the inline badges.
- **Sections** in the report pane are separated by 56px (the evidence register under the report, the recorded runs on the idle state).
- **Trace follows the tail** while a run streams: the pane stays pinned to its newest line until the reader scrolls away; a "Follow run" button then appears at the bottom of the pane and resumes following.

### Named Rules
**The Fixed Measure Rule.** Report prose never exceeds 68ch. Extra width goes to the shoulder column, never to the line.

## Elevation & Depth

Flat by default. Structure comes from hairline rules (box-line on slate, rule on paper), tonal steps (box-deep, box, box-raise; paper, paper-shade), and the hard edge between the two panes. The sticky audit bar is separated by a rule, not a shadow.

### Shadow Vocabulary
- **Drawer lift** (`box-shadow: -24px 0 48px -24px rgb(23 33 43 / 0.28)`): the evidence drawer only, cast leftward over the report so the pulled file reads as lying on top of the register.

### Named Rules
**The One Shadow Rule.** The evidence drawer is the only element with a shadow. Popovers, buttons, tags and bars stay flat and use a border instead.

## Shapes

Near-rectangular. Corners are just softened: 2px on highlights and skeleton lines, 3px on tags and segment cells, 4px on buttons, fields and quote blocks, 6px on the Recorded runs popover. Borders are 1px hairlines. Timeline nodes are 9px squares, not dots: hollow while a stage runs, filled bone when it completes. Lines carry state: solid, dashed and doubled underlines, matched by the 18px StatusLine glyph and by the badge border (dashed for needs-check, 3px double for conflicting).

Two pill forms exist in the build, the budget meter track and the Audit marks switch. They are recorded as present, not as part of the form language; do not extend them to new elements.

## Components

### Buttons
Plain, firm and short, with a 4px corner and a 36px height in the top bar.
- **Primary (Research):** buff fill, label ink text, semibold 0.875rem, 14px horizontal padding, trailing arrow. Hover deepens to buff-deep; press nudges down 1px. When the question is not ready, it stays focusable and clickable (aria-disabled), shows box-raise with fog text, and says why in an ochre hint below the field instead of failing silently.
- **Outline on slate (Stop, New question, Follow run):** 1px fog border at 40 to 50% opacity, bone text; hover brightens the border to bone and fills box-raise.
- **Outline on paper (Export .md, Start over):** 1px rule border, ink text; hover darkens the border to ink-faint and fills paper-shade. Disabled drops to ink-faint text.
- **Ghost (Recorded runs, Skip to report, drawer close):** no border; hover fills box-raise on slate or paper-shade on paper.

### Tags (accession labels)
- **Source (S#):** buff fill, label ink, 0.6875rem semibold tabular, 18px tall, 3px corner. Used for every accessioned source, on either surface.
- **Record:** 1px box-line border, fog text, for working-record identifiers on slate (Q1, L0-Q1).
- **Paper:** 1px rule border, ink-soft text, for identifiers on paper.
- **Accession number (headline):** buff, 28px tall, 1.0625rem semibold. The source's name in the drawer header.

### Inputs / Fields
- **Query field:** box fill, 1px box-line border, 4px corner, bone text, fog placeholder. Hover lifts the border to fog at 50%; focus turns the border buff with no ring. Caret is buff on slate, ink on paper.
- **Depth segmented control:** a 1px box-line frame with 2px inset; options in fog, the checked option filled box-raise in bone; keyboard focus draws a 2px buff outline on the option.
- **Budget select:** matches the query field at 0.75rem with tabular figures.

### Navigation
The top bar is the only navigation. Below lg, the Trace / Report tab strip uses a 2px buff bottom border and bone text for the selected tab, fog for the other.

### Recorded runs menu
A native popover on box-deep with a 1px fog border at 45% and a 6px corner; each run is a full-width row showing its question, an S-range tag and its filed tallies in fog.

### Accession Ledger (signature)
The register as it fills, inside the Research stage of the trace. A ledger header row ("No.", "Filed to the evidence register", "By") in fog labels over a fog hairline; each row is a 3rem number column, title and domain, and the worker that filed it. A new row stamps its S-number in (scale 1.75 and -5 degrees, overshooting to 0.92, settling flat over 380ms) while the row carries a 20% buff wash that dries to slate over 1600ms. Rows hover and mark the open source with box-raise.

### Claim marks (signature)
Every audited sentence in the report is underlined by its state: verified is a solid 1px line in green at 50%; needs-check is a dashed 1.5px ochre line over a 7% ochre wash; conflicting is a 3px double red line over a 6% red wash. Hover or an open sentence fills it with a 45% buff wash. A flagged sentence ends in a small badge naming its state, bordered in the same line form; a verified sentence that was rewritten ends in a dotted "revised" link in ink-faint. The Audit marks switch removes the underlines and badges but keeps the hover wash.

### Citation tags
Inline S-numbers in the report, set in Public Sans inside the serif line: buff fill, deepening on hover, inverting to ink with buff text while their source is open. A citation to a source not in the register is drawn with a dashed red border and red text instead of buff.

### Audit bar and shoulder tally
The sticky ledger line above the report: the headline result in ink semibold, then the claim tally with a StatusLine glyph beside each count, then the Audit marks switch and Export. A halt reason, when present, sits below on paper-shade. At xl, each paragraph's shoulder shows its worst state's StatusLine and "n claims verified" or "n of m flagged" in label type.

### Cost meter
Spent amount as a 1.375rem tabular figure with "of $cap cap" in fog, the phase and clock at right, a 6px meter bar (buff, then ochre-lift at 75%, red-lift at 95% of cap), and a tokens / by-stage / last-model ledger in 0.75rem.

### Evidence drawer
A paper panel fixed to the right edge, min(32rem, 100vw) wide, with a rule border, the one shadow, and a 220ms slide from 24px right. The header names the source by its accession number "in the evidence register". It shows the sentence under review in serif, the verbatim passage in a paper-shade block with the cited span highlighted in buff, and each auditor verdict with its reasoning. A sentence that was rewritten keeps its struck original (line-through in ink-faint) under "Rewritten after re-research".

### Named Rules
**The Line Form Rule.** Audit state is never colour alone. Solid means verified, dashed means needs check, doubled means conflicting, in the underline, the badge border and the StatusLine glyph alike.

**The Nothing Disappears Rule.** A revised claim keeps its original, struck through, in the drawer. Failures are marked, not hidden.

**The Archive Verbs Rule.** Motion is limited to stamp (380ms), file (1600ms) and drawer (220ms), all on the ease-out-quint curve, plus 160 to 300ms colour and transform transitions. Under reduced motion every animation and transition collapses to 1ms.

## Do's and Don'ts

### Do:
- **Do** put the live working record on slate (box) and the finished document on paper; mark every slate container `on-box` so focus rings, carets and scrollbars switch to their slate forms.
- **Do** give every retrieved source a sequential S-number on buff and reuse that exact tag wherever the source is referenced.
- **Do** pair every stamp ink with its line form: solid (verified), dashed (needs check), doubled (conflicting).
- **Do** use the `-lift` inks on slate and the base inks on paper.
- **Do** cap report prose at 68ch and send extra width to the shoulder.
- **Do** set every changing or compared number in tabular figures.
- **Do** say why an action cannot run, in place, instead of disabling it silently.
- **Do** show loading as the shape of what is coming (the report skeleton), and say what the run is doing.

### Don't:
- **Don't** add shadows beyond the evidence drawer; use a hairline or a tonal step.
- **Don't** use buff for decoration, headings or panels; it means filed or primary action.
- **Don't** use green, ochre or red for anything but audit and run state.
- **Don't** signal audit state by colour alone.
- **Don't** set controls, counts or status in Literata, or report prose in Public Sans.
- **Don't** build the surface as a chat transcript with source chips, or as a dark dashboard with gradient accents.
- **Don't** add new pill-shaped elements; the system's corners are 2 to 6px.
