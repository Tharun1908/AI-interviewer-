# Design System Rules — AI Interviewer

Comprehensive design system reference for integrating Figma designs (via Figma MCP) into the **AI Interviewer** web application and Android companion wrapper.

---

## 1. Token Definitions

- **Location:** All CSS custom properties (design tokens) are defined in `:root` at the top of [`static/css/styles.css`](static/css/styles.css) for the web app, with matching Android resource tokens in [`android-app/app/src/main/res/values/colors.xml`](android-app/app/src/main/res/values/colors.xml) and PWA theme metadata in [`static/manifest.json`](static/manifest.json).
- **Format:** Plain CSS Custom Properties (`--token-name: value`), grouped by surface/ink, brand blue-and-white palette, semantic button roles, status alerts, radius, and elevation shadow.
- **Token Transformation:** None (no Style Dictionary or preprocessor pipeline); CSS variables are consumed directly at runtime across all views, while Android XML `<color>` tokens mirror the primary blue/navy/white brand values.

```css
/* static/css/styles.css */
:root {
  --bg: #eef4ff;
  --surface: #ffffff;
  --surface-alt: #f5f9ff;
  --border: #d0e0fa;
  --text: #0b1f44;
  --muted: #4b648a;

  /* Brand Blue & White Palette */
  --navy: #0f2d6b;
  --primary: #1d4ed8;
  --primary-hover: #1e40af;
  --primary-soft: #dbeafe;

  /* Specific Semantic Button Tokens */
  --btn-home-bg: #ffffff;
  --btn-home-text: #1d4ed8;
  --btn-home-border: #93c5fd;
  --btn-secondary-bg: #eff6ff;
  --btn-secondary-text: #1e3a8a;
  --btn-secondary-border: #bfdbfe;
  --btn-skip-bg: #d97706;
  --btn-success-bg: #059669;
  --btn-danger-bg: #dc2626;

  --radius: 14px;
  --shadow: 0 8px 26px rgba(15, 45, 107, 0.08);
}
```

---

## 2. Component Library

- **Location:** Reusable UI patterns are implemented across Jinja2 templates in [`app/templates/`](app/templates/) and styled by component classes in [`static/css/styles.css`](static/css/styles.css), with dynamic DOM builders in [`static/js/app.js`](static/js/app.js).
- **Architecture:** Server-rendered HTML templates inheriting from [`app/templates/base.html`](app/templates/base.html), paired with semantic utility/component classes (`.card`, `.dashboard-hero`, `.stat-card`, `.btn-*`, `.wa-chat-shell`, `.wa-bubble-*`, `.modal-card`) and XSS-safe vanilla JS DOM helpers (`createSummaryBox`, `showAlert`).
- **Documentation / Storybook:** No Storybook instance is configured; live interactive API endpoints are documented via FastAPI Swagger UI at `/docs`.

```html
<!-- app/templates/base.html (shared header shell) -->
<header class="site-header no-print">
  <div class="container header-inner">
    <div class="header-left">
      <a href="/" class="brand" aria-label="AI Interviewer Dashboard">
        <img src="/static/images/logo.svg" alt="AI Interviewer Logo" class="brand-logo" width="40" height="40">
        <span>
          <span class="brand-title">AI Interviewer</span>
          <span class="brand-sub">Android · Windows · Mac Studio</span>
        </span>
      </a>
      <a href="/" class="btn btn-home btn-sm" aria-label="Home Dashboard">...</a>
    </div>
  </div>
</header>
```

---

## 3. Frameworks & Libraries

- **UI Framework:** Server-side **Jinja2** (`jinja2==3.1.6`) templates served by **FastAPI** (`fastapi==0.168.0`) + vanilla ES6 JavaScript ([`static/js/app.js`](static/js/app.js)). No React/Vue/Next.js runtime is used.
- **Android Shell:** Native Kotlin Android WebView wrapper ([`android-app/app/src/main/java/com/aiinterviewer/app/MainActivity.kt`](android-app/app/src/main/java/com/aiinterviewer/app/MainActivity.kt)) using AndroidX AppCompat/Material (`minSdk 24`, `targetSdk 35`).
- **Styling:** Hand-authored vanilla CSS3 with Flexbox, CSS Grid, and CSS `@keyframes` animations (`bubblePop`, `waBounce`, `spin`).
- **Build System / Bundler:** Zero-build frontend (static CSS/JS served directly by FastAPI `StaticFiles` mounted at `/static` in [`app/main.py`](app/main.py)); Gradle Kotlin DSL (`android-app/build.gradle.kts`) for the Android package.

---

## 4. Asset Management

- **Storage & References:** Static public assets live in [`static/`](static/) (`static/images/logo.svg`, `static/manifest.json`, `static/css/styles.css`, `static/js/app.js`) and are served via `/static/*`.
- **Private Uploads Separation:** User-uploaded PDF resumes are written temporarily to [`uploads/`](uploads/) using random UUID filenames and deleted immediately after text extraction; `uploads/` is never mounted as a static directory.
- **Optimization & CDN:** Vector SVG (`logo.svg`) is used for resolution-independent crisp rendering across Android high-DPI, Mac Retina, and Windows displays without extra bitmap sizes. No external CDN is required.

---

## 5. Icon System

- **Storage & Usage:**
  - Brand logo & favicon: [`static/images/logo.svg`](static/images/logo.svg), referenced via `<img src="/static/images/logo.svg" ...>` and `<link rel="icon" type="image/svg+xml" href="/static/images/logo.svg">`.
  - UI action icons (Home icon in [`app/templates/base.html`](app/templates/base.html), Send paper-plane icon in [`app/templates/interview.html`](app/templates/interview.html)): inline `<svg>` elements using `currentColor` so icons inherit button text color automatically.
- **Naming Convention:** Semantic lowercase hyphenated filenames in `static/images/` (e.g., `logo.svg`) and `aria-hidden="true"` on decorative inline SVGs inside labeled buttons.

---

## 6. Styling Approach

- **Methodology:** Global semantic CSS stylesheet ([`static/css/styles.css`](static/css/styles.css)) combining token variables (`:root`), layout containers (`.dashboard-hero`, `.dashboard-grid`, `.wa-chat-shell`), and state modifiers (`.hidden`, `.active`, `.done`, `.alert-*`, `.btn-*`).
- **Global Styles:** System UI font stack (`"Inter", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Arial, sans-serif`) for native rendering across macOS, Windows, and Android, plus `@media print` rules on [`app/templates/results.html`](app/templates/results.html) for Print / Save-as-PDF reports.
- **Responsive Breakpoints:**
  - `max-width: 1024px` (Android tablets / compact laptops): horizontal scrollable `.stepper` (`-webkit-overflow-scrolling: touch`).
  - `max-width: 860px` / `840px`: collapses `.dashboard-hero` and `.dashboard-grid` to single-column stacks.
  - `max-width: 640px` (Android phones): `44px` minimum touch targets, `env(safe-area-inset-bottom)` padding, and `calc(100dvh - 280px)` WhatsApp chat viewport.

---

## 7. Project Structure

```text
ai-interviewer/
├── CLAUDE.md                        # Design system rules (this file)
├── app/
│   ├── main.py                      # FastAPI entry point, static mount, exception handlers
│   ├── core/                        # config.py, database.py, security.py (HMAC cookies, PDF checks)
│   ├── routers/                     # pages.py, auth.py, candidates.py, resumes.py, interviews.py, results.py, video.py
│   ├── services/                    # resume_service, llm_service, interview_service, evaluation_service, beyond_presence_service
│   ├── models/                      # SQLAlchemy ORM entities
│   ├── schemas/                     # Pydantic v2 validation schemas
│   ├── repositories/                # InterviewRepository (DB access)
│   ├── prompts/                     # Versioned LLM system prompt templates
│   └── templates/                   # base.html, login.html, welcome.html, resume.html, mode.html, interview.html, results.html
├── static/
│   ├── manifest.json                # Cross-platform PWA manifest (Android/Windows/Mac)
│   ├── css/styles.css               # Blue & white design tokens, dashboard, WhatsApp chat UI
│   ├── js/app.js                    # Client API wrappers, XSS-safe DOM updates, chat & login controllers
│   └── images/logo.svg              # Vector brand mark
├── android-app/                     # Kotlin WebView Android project (PDF picker + mic/camera permissions)
├── uploads/                         # Private temporary upload folder (not publicly served)
└── tests/                           # Pytest unit, integration, and E2E suites
```
