# AUTO_WORKFLOW_TEST_002 — Map Zoom Control Accessibility

## Project and scope

Project: `D:\Fourt Year (senior Project)\AirPollutions\airpollution_flask`

This is a planning-only handoff. The selected improvement is a small, safe dashboard UI/accessibility fix: give the existing map zoom controls explicit accessible names and button semantics.

Do not read or modify `.env` or `DB_Url.env`. Do not change backend logic, authentication, API responses, map data, dependencies, or database files.

## Read-only inspection findings

- `templates/air_quality.html:512-524` renders the dashboard map controls. The zoom controls are three `<button>` elements with IDs `zoom-in`, `zoom-out`, and `zoom-reset`, classes `zoom-btn`, visible symbols, and `title` attributes.
- The inline dashboard JavaScript later binds click handlers directly to those IDs (`templates/air_quality.html` near lines 982-990). These handlers call the existing D3 zoom operations and must remain unchanged.
- The buttons are not inside a form today, but explicit `type="button"` prevents accidental form submission if the surrounding markup is reorganized later.
- `static/css/theme.css` already provides a shared `:focus-visible` outline for `body.app-shell`, and the inline `.zoom-btn` styles provide the current visual appearance. No new stylesheet or dependency is required.
- `app.py` serves the dashboard and API; this improvement does not require a route or data change.

## Exact file to modify

Only:

- `templates/air_quality.html`

Do not modify `app.py`, `static/css/theme.css`, `static/css/dashboard.css`, any file under `core/`, `storage/`, `static/map/`, the login template, environment files, or database files.

## Required implementation

Update the existing three zoom buttons in the `zoom-box` markup:

1. Keep IDs exactly `zoom-in`, `zoom-out`, and `zoom-reset`.
2. Keep class `zoom-btn`, visible symbols, and existing `title` text.
3. Add `type="button"` to each button.
4. Add explicit accessible names:
   - `aria-label="Zoom in"`
   - `aria-label="Zoom out"`
   - `aria-label="Reset map view"`
5. Optionally add `aria-controls="map"` to each control, since all three operate the existing SVG with `id="map"`; if added, use the same value consistently.
6. Do not change the JavaScript event listeners, D3 zoom scale factors, transitions, IDs, classes, or surrounding layout.

No visible redesign is required. The result should improve screen-reader output while preserving the current visual controls and interaction behavior.

## Acceptance criteria

- The rendered dashboard contains exactly one button for each existing zoom action with the original IDs and `zoom-btn` class.
- Each zoom button has `type="button"` and a non-empty, action-specific `aria-label`.
- Existing `title` attributes and visible symbols remain present.
- The existing JavaScript still finds all three IDs and executes zoom-in, zoom-out, and reset behavior without selector changes or console errors.
- Keyboard users can reach all three controls with Tab, see the existing focus-visible outline, and activate each with Enter or Space.
- No form submission, navigation, API request, map-data load, or authentication behavior changes as a result of pressing a zoom control.
- Only `templates/air_quality.html` is modified; `.env`, `DB_Url.env`, backend files, stylesheets, map assets, dependencies, and unrelated templates remain untouched.

## Test cases

### Static/template checks

1. Render the authenticated dashboard and assert that `#zoom-in`, `#zoom-out`, and `#zoom-reset` each exist exactly once.
2. Assert each is a `<button class="zoom-btn">` with `type="button"` and the expected `aria-label`.
3. Assert the original titles (`Zoom in`, `Zoom out`, `Reset view`) and visible symbols (`+`, `−`, reset symbol) remain.
4. Assert the JavaScript still contains listeners for all three IDs and no duplicate IDs were introduced.

### Functional browser checks

1. At a desktop viewport, click Zoom in and verify the SVG map zoom transform increases.
2. Click Zoom out and verify the transform decreases.
3. Change the map zoom by wheel/drag or repeated clicks, then click Reset map view and verify the transform returns to the default view.
4. Use Tab to focus each button; verify the focus outline is visible. Activate each with Enter and Space and verify the same behavior as pointer clicks.
5. Confirm no page navigation, form submit, API call, or console error occurs during the controls test.

### Regression checks

1. Confirm authenticated `/dashboard` still renders and unauthenticated `/dashboard` still redirects to `/login`.
2. Confirm map station/township/state selection, search, labels/townships toggles, tooltip behavior, and API updates remain unchanged.
3. Check at approximately 320px, 390px, 768px, and 1280px widths for visible controls, no clipping, and no horizontal overflow.
4. Confirm no files outside `templates/air_quality.html` changed and no environment file was read.

## Developer handoff

Implement only this markup-level accessibility change. Keep the patch minimal and do not refactor the dashboard or alter the existing D3/map code. Report the changed file, static assertions, browser keyboard/pointer results, responsive checks, and any limitation. After implementation, assign the completed result to OpenCode Reviewer according to the channel workflow.

