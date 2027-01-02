---
title: Copy and paste cards, notes, and symbols across boards
date: 2027-01-02
summary: Press Ctrl+C and Ctrl+V (or Cmd+C / Cmd+V) to duplicate cards, photos, sticky notes, hand-drawn symbols, and their internal red yarn connections — on the same board or across boards.
tag: Feature
notify: true
draft: false
---

Building out recurring suspect profiles, timelines, or linked clue clusters shouldn't mean recreating the same cards, notes, and markings from scratch. Starting today, you can **copy and paste selected items on your board** with `Ctrl+C` / `Ctrl+V` (or `Cmd+C` / `Cmd+V` on macOS).

## Duplicate cards, notes, and symbols in one go

Select a single item or a whole cluster — using `Shift` + click or drag-area selection — and copy everything together:

- **Full item fidelity**: evidence cards (title, description, color, pin position, size, and inactive state), sticky notes (exact text and size), and hand-drawn symbols (type, ink color, size, and rotation) are all duplicated intact.
- **Clean progressive offset**: pasting on the same board offsets each duplicate slightly (`+24px`) while preserving relative positions and stacking order, so repeated pastes cascade cleanly without hiding underneath the originals.
- **Ready to move immediately**: freshly pasted items are automatically selected, so you can drag the entire duplicated cluster right into place.

## Red yarn connections and images come along safely

Copying a group of linked clues preserves the structure of your investigation without entangling the originals:

- **Internal connections preserved**: when you copy two or more cards that are connected by red yarn, those internal links are recreated between the new duplicates — connections pointing to unselected cards are left out.
- **Independent photo copies**: images attached to copied cards (including photo-only cards) are duplicated as separate files, so editing or deleting the original card never breaks your pasted copy.

## Copy across boards with real-time sync

Your copied selection stays in the board clipboard while you switch between any boards you can access in the same tab:

- **Lands right in view**: pasting onto a different board (or when the original cluster is scrolled out of sight) centers the duplicated group inside your current viewport while keeping every relative position intact.
- **Live for collaborators**: everyone viewing the board sees newly pasted items and connections appear together in real time.

## Smart shortcut behavior

Board copy-paste stays out of the way of everything else you already do:

- **Native text editing preserved**: `Ctrl+C` / `Ctrl+V` continue to copy and paste text normally inside forms, modals, text selections, and sticky notes you are actively editing.
- **System image paste takes priority**: pasting a screenshot or image from your system clipboard still opens the image import flow even when board items are copied.
- **Pan-safe on Linux**: panning the board with the middle mouse button will never trigger accidental duplicate pastes.

---

Thank you for all the feedback helping shape DetectiveBoard! Have an idea for what we should build next? Click **Feedback** in the board header and let us know.
