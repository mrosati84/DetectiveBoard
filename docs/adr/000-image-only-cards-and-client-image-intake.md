# ADR 000: Image-Only Cards and Client-Side Image Intake

## Date

2026-12-31

## Title

Represent image-only cards as title-less `Card` records and optimize pasted/dropped images client-side.

## Body

### Context

Users asked to paste screenshots directly from the clipboard onto a DetectiveBoard canvas (GitHub issue #15). Extending this to support drag & drop of single or multiple image files raises three architectural decisions:

1. How to store and render "image-only" items (photo/Polaroid cards).
2. Where to handle format conversion (e.g., WebP) and compression of large screenshots (which routinely exceed the 1 MB upload limit).
3. How to disambiguate user intent when pasting or dropping an image (photo card vs. full titled card vs. attaching to an existing card).

### Decision

1. **Image-only items are `Card` rows with nullable `title`**:
   - Instead of creating a separate table/entity (like `notes` or `symbols`), we make `cards.title` nullable and enforce the invariant that every card must have at least one of a non-empty `title` or an `image_path`.
   - A card with `image_path` and empty/null `title` and `description` renders in Polaroid/photo style (`.card-image-only`). Adding a title or description seamlessly promotes it to a standard card; clearing both demotes it back.
   - Because it remains a `Card`, image-only cards natively inherit pushpins, red-yarn connections, colors, inactive state, stacking, realtime sync, read-only sharing, and board export without duplicating any infrastructure.
   - `POST /api/boards/<board_id>/cards` accepts optional `width`/`height` so proportional initial sizes are persisted immediately.
   - `PUT /api/cards/<card_id>` in `multipart/form-data` supports partial image-only updates (only `image` present) so attaching/replacing an image never overwrites concurrent edits to other fields.

2. **Client-side image optimization via `<canvas>`**:
   - The backend upload contract stays strict and unchanged: JPEG/PNG files, magic-byte validated, maximum 1 MB.
   - On the client, JPEG/PNG files ≤ 1 MB pass through untouched. Larger images or other browser-decodable formats (e.g., WebP) are resized (longest side capped at 1920 px) and compressed via `<canvas>` (trying PNG first for PNG/WebP, then progressive JPEG with white background) until ≤ 1 MB.

3. **Context-aware centered choice modal on paste/drop**:
   - Pasting or dropping onto the board opens a lightweight centered modal with preview, file metadata, `Enter` bound to the context-appropriate primary action, and `Esc` to cancel.
   - Empty board / global paste defaults to **Add as Photo** (keeping **Create Full Card…** one click away).
   - `Ctrl+V` with a single selected card keeps **Add as Photo** as primary to prevent accidental overwrites, while offering **Attach / Replace on «card»** as a secondary option.
   - Dropping a single image directly onto an existing card promotes **Attach / Replace on «card»** to primary.
   - Pasting while the Create Card modal or Edit Card panel is open stages the image directly into that form's dropzone.

### Consequences

- Minimal schema change (single nullable column alteration in migration `017`).
- Full compatibility with red yarn, sharing, export, and realtime sync.
- Backend security/storage footprint stays unchanged (JPEG/PNG ≤ 1 MB).
- Slightly more client-side JS in `static/js/board/image-intake.js` for `<canvas>` optimization, drag-depth tracking, and modal coordination.

## Supersedes

None.

## Superseded by

None.
