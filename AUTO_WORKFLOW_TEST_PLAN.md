# AUTO-WORKFLOW TEST PLAN

## Task

- **Task ID:** UI-LOGIN-001
- **Project:** AirPollution Flask
- **Improvement:** Add a password visibility toggle to the login and registration forms.
- **Scope:** UI-only; no authentication logic or API behavior changes.

## Read-only Inspection Findings

- `templates/login.html` contains password inputs for the Sign In and Create Account forms.
- Both password inputs use `type="password"` and have no show/hide control.
- The login page already loads `static/css/theme.css` and has reusable `.btn` and `.btn-ghost` styles.
- `app.py` receives the submitted password through the existing `login()` route and passes it to `authenticate_user()` or `register_user()`; the route does not need to change for this improvement.
- No password visibility or toggle implementation was found in the inspected login template or shared CSS.

## Objective

Improve usability for users entering passwords by allowing them to temporarily reveal or hide the value in both authentication forms, while preserving the existing form submission, validation, and authentication behavior.

## Exact Files to Modify

1. `templates/login.html`
   - Add a password-field wrapper for the login password input.
   - Add a password-field wrapper for the registration password input.
   - Add a type=`button` visibility control beside each password input.
   - Add accessible labels and state attributes such as `aria-label` and `aria-pressed`.
   - Add small client-side JavaScript to switch each input between `password` and `text`.
   - Keep the current input names, IDs, `required` attributes, form actions, and hidden `action` fields unchanged.

2. `static/css/theme.css`
   - Add reusable `.password-field` and `.password-toggle` styles.
   - Match the existing dark theme, borders, focus rings, spacing, and button sizing.
   - Add a visible focus state for the toggle.
   - Ensure the control does not cause layout shift or overflow on narrow screens.

## Expected Implementation Changes

1. Wrap each password input in a positioned password-field container.
2. Add a button that starts in the hidden-password state.
3. On activation, toggle only the associated input:
   - Hidden state: `type="password"`, label such as `Show password`.
   - Visible state: `type="text"`, label such as `Hide password`.
4. Update `aria-pressed` to reflect the visible state.
5. Preserve the typed value during toggling.
6. Do not log, submit, copy, persist, or expose the password anywhere else.
7. Do not change `app.py`, `core/auth_service.py`, database code, session behavior, or form endpoints.

## Acceptance Criteria

- The Sign In password field has a working show/hide control.
- The Create Account password field has a working show/hide control.
- Clicking the control reveals the current value without clearing it.
- Clicking it again hides the value without changing it.
- The control is keyboard reachable and activatable with Enter or Space.
- The control has an accurate accessible name and `aria-pressed` state.
- Existing email, username, password, and hidden action fields retain their names and IDs.
- Existing login and registration submissions still use `POST /login`.
- Browser-side toggling does not send a request or alter authentication state.
- The control is visually consistent with the existing theme.
- The layout remains usable at desktop and mobile widths.
- No environment files, credentials, or unrelated source files are changed.

## Test Cases

### Functional UI tests

1. Open the login page and confirm the Sign In password input is initially masked.
2. Click its visibility control and confirm the input type becomes `text`.
3. Type a test value, toggle twice, and confirm the value is unchanged.
4. Repeat the same test for the registration password field.
5. Switch between Sign In and Create Account tabs and confirm each form retains its own toggle state and value.

### Accessibility tests

1. Navigate to each toggle using only the keyboard.
2. Activate each toggle with Enter and Space.
3. Confirm the accessible label changes between Show password and Hide password.
4. Confirm `aria-pressed="false"` when masked and `aria-pressed="true"` when visible.
5. Confirm focus remains visible and the control is not hidden from assistive technology.

### Authentication regression tests

1. Submit valid login credentials and confirm the existing redirect behavior is unchanged.
2. Submit invalid login credentials and confirm the existing error rendering remains unchanged.
3. Submit valid registration data and confirm the existing dashboard redirect remains unchanged.
4. Confirm the server still receives the original password field names and values.

### Responsive tests

Check at approximately 320px, 390px, 768px, and desktop widths:

- The toggle remains inside the password field.
- Text does not overlap the toggle.
- Focus rings remain visible.
- The form does not create horizontal page scrolling.

### Regression checks

- Verify `app.py` is unchanged.
- Verify `core/auth_service.py` is unchanged.
- Verify `.env` and `DB_Url.env` are untouched and were not read.
- Verify no password value appears in the DOM outside its input, browser URL, console, or generated page source.
- Verify the toggle does not add a dependency or network request.

## Risks and Mitigations

- **Accidental password exposure:** visibility is temporary and local to the browser; no value is copied or stored.
- **Form regression:** retain all existing names, IDs, methods, actions, and hidden fields.
- **Mobile overflow:** use an input wrapper with controlled padding and responsive width.
- **Accessibility regression:** use a real button, not a clickable `<div>`, and update its accessible state.

## Out of Scope

- Password reset or account recovery.
- Password strength rules.
- Authentication logic changes.
- Database or session changes.
- Full visual redesign.
- Language switching or translation work.

## Completion Definition

The Developer may implement this plan only after confirming the two listed source files are the only intended production changes. Completion requires all acceptance criteria and test cases to pass, with no implementation performed by the Planning Agent.

## Inspection Boundary

This plan was created from read-only inspection. `.env` and `DB_Url.env` were not read. The only new file created by the Planning Agent is this plan document.
