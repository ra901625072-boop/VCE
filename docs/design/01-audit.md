# Phase 0: UX Audit — VCE Pali (e-Gram Digital Services & Financial Ledger)

## Project Context & Inferred Assumptions

- **Product:** VCE Pali — Dedicated service delivery and double-entry financial ledger for Village Computer Entrepreneurs (VCEs) at Pali e-Gram Kendra under Gujarat's e-Gram Vishwagram Project (`README.md:1-11`, `PROJECT.md:1-22`).
- **Users & Top Jobs-to-be-Done:**
  - **Primary User:** VCE Center Operator (single-operator workstation with 8-hour shift token; `AuthContext.tsx:32,125`, `Sidebar.tsx:243`). *ASSUMPTION:* Secondary viewer/reviewer is the Talati-cum-Mantri or TDO via printed statements (`ReportsPage.tsx:290-303`, `DailyRojmelPage.tsx:197-218`), not a separate login role.
  - **Top 3 Jobs:** (1) Issue & track citizen G2C service tokens (AnyRoR 7/12, Digital Gujarat certificates, iKhedut) with fee/wallet splits; (2) Record cash/UPI receipts, center expenses, and village credit (*Udhar*); (3) Reconcile Daily *Rojmel* (cash drawer vs bank) and export/print statutory statements.
- **Current Front-end & Styling:** React 18.3.1, TypeScript 5.7, Vite 6.0, React Router DOM v6, TanStack React Query v5, `lucide-react`, and custom vanilla CSS sheets (`frontend/package.json:11-26`, `frontend/src/styles/index.css`). No Tailwind or MUI installed.
- **Platforms & Browser Support:** Web desktop-first workstation + responsive mobile web (`<= 768px` and `<= 480px`) + Android WebView APK (`main.tsx:6-14`, `responsive.css:56,722`). Modern evergreen browsers + Android System WebView.
- **Brand & Tone:** Existing VCE monogram SVG (`frontend/assets/vce-logo.svg`) and Gujarat terracotta/saffron accent (`--accent: #c2410c` in `variables.css:36`); bilingual English + Gujarati labels (`font-gujarati`). Tone: calm, authoritative civic workstation.
- **Hard Constraints:** Preserve all existing routes, legacy `.html` redirects (`App.tsx:41-60`), query/API contracts (`api/client.ts`), print stylesheets (`print.css`), and `.is-native-app` APK hiding rules (`layout.css:8-16`).

---

## 1. Screen & Route Inventory

### Routes (`frontend/src/App.tsx:36-74`)
- **Public:** `/login` (`LoginPage.tsx`), plus legacy redirects `/pages/login(.html)` -> `/login`.
- **Protected (`AppLayout.tsx:62-73`):**
  - `/` -> `/dashboard` (`DashboardPage.tsx`)
  - `/work` (`ApplicationsPage.tsx`)
  - `/citizens` and `/people` -> `/citizens` (`CitizensPage.tsx`)
  - `/rojmel` (`DailyRojmelPage.tsx`)
  - `/transactions` (`TransactionsPage.tsx`)
  - `/reports` (`ReportsPage.tsx`)
  - `/settings` (`SettingsPage.tsx`)
  - Legacy `/pages/*.html` and `*` fallback redirects (`App.tsx:41-72`).

### Screens, Modals, Forms, Tables & States Matrix

| Screen | Core Sections & Tables | Modals / Drawers | Forms | Loading / Empty / Error States |
| :--- | :--- | :--- | :--- | :--- |
| **Login** (`LoginPage.tsx`) | 2-column split: Civic identity hero + Operator sign-in terminal; top bar with clock, APK link, theme toggle | None | Operator ID, password + show/hide + CapsLock warning, 2 quick-fill buttons (`LoginPage.tsx:270-437`) | Inline alert banner (`login-alert`) for error/expired/logged-out (`LoginPage.tsx:263-268`); button spinner (`LoginPage.tsx:381`) |
| **App Shell** (`AppLayout.tsx`) | Fixed `252px` sidebar (`Sidebar.tsx`), sticky `60px` topbar (`TopBar.tsx`), mobile bottom nav + raised FAB (`MobileBottomNav.tsx`) | `MobileDrawer` (`MobileDrawer.tsx`), `QuickEntryModal` (`QuickEntryModal.tsx`) | Quick Entry 3-tab form: New App, Receive Cash/UPI, Center Expense (`QuickEntryModal.tsx:151-230`) | Connection status pill (`Online`/`Connecting`/`Offline`) in `TopBar.tsx:72-78`; toast stack (`ToastContext.tsx:49-116`) |
| **Dashboard** (`DashboardPage.tsx`) | Action toolbar + date preset; 4 KPI stat cards; 5-metric period ribbon; 7-day bar chart; expense breakdown bars; Today's Applications table + mobile cards | Inline Wallet Top-up Modal (`DashboardPage.tsx:597-672`); `QuickEntryModal` (`DashboardPage.tsx:675-679`) | Date preset + custom range (`DashboardPage.tsx:163-200`); Wallet top-up form (`DashboardPage.tsx:606-669`) | `DashboardSkeleton` (`DashboardPage.tsx:205`); inline text empty states (`DashboardPage.tsx:339,427,489`); **No error state UI** |
| **Applications** (`ApplicationsPage.tsx`) | Search + Status + Category filter card; Applications Ledger table (9 cols) + mobile card list | Inline New Application Modal (`:518`), Details & Timeline Modal (`:648`), Edit Application Modal (`:756`) | New App (citizen, catalog service, mode, ack no, notes); Edit App (status, received ₹, notes) | Table row `<Skeleton>` (`:268-295`) + mobile card `<Skeleton>` (`:443-456`); inline empty text (`:298,458`); **No error state UI** |
| **Citizens & Khata** (`CitizensPage.tsx`) | Search + Category + "Only Pending Udhar" checkbox; Citizens Directory table (9 cols) + mobile cards | Inline Add/Edit Citizen Modal (`:484`), Citizen Khata Statement & Settlement Modal (`:596`) | Citizen profile (7 fields); Khata settlement form (amount ₹, method) | Table/mobile `<Skeleton>` (`:260-282,419-434`); inline empty text (`:285,436`); **No error state UI** |
| **Daily Rojmel** (`DailyRojmelPage.tsx`) | Date picker + Remit GP / Close Day / Print actions; Deficit & Day-Closed banners; 4 balance cards; Mobile segmented tab; Dual Aavak/Javak tables | Inline Remit GP Modal (`:489`), Inline Close Day Modal (`:555`) | Remit GP (amount, mode, ref); Close Day (physical cash count, notes) | `RojmelSkeleton` (`:193`); empty table rows (`:402,456`); **Missing mobile card list** (`:390,444` hidden on mobile); **No error state UI** |
| **Transactions** (`TransactionsPage.tsx`) | Top 3 action buttons; 4 type tabs + search + collapsible filter drawer; Ledger Journal table (6 cols) + mobile cards | Inline Record Receipt/Udhar Modal (`:641`), Inline Record Expense Modal (`:1308`) | Dual-mode Receipt/Udhar (Registered Citizen vs Walk-in presets, quick ₹ chips, payment mode, notes); Expense form | Table/mobile `<Skeleton>` (`:507-526,586-600`); inline empty text (`:528,603`); **No error state UI** |
| **Reports** (`ReportsPage.tsx`) | Export toolbar (CSV, Excel, Print); Statement type (11 types) + Period (13 presets) + Generate button; Dynamic report table; Print letterhead & dual signatures | None | Statement config form (`ReportsPage.tsx:140-213`) | Table `<Skeleton>` (`:242-254`); empty row (`:256`); **Missing mobile card list** (`:229` hidden on mobile); **No error state UI** |
| **Settings** (`SettingsPage.tsx`) | GP Center Profile card; Theme Radio Cards; Android APK Distribution card; Portal Wallets list; Work Categories tag manager *(Expense categories query fetched at `:32` but no UI card rendered!)* | Inline Add Portal Wallet Modal (`:550`), Inline Top-up Float Modal (`:611`) | Center Profile (7 fields); Add/Delete Work Category; Add Wallet; Top-up Wallet | `SettingsSkeleton` (`:181`); inline empty text (`:469`); **No error state UI** |

---

## 2. Top User Flows & Friction Analysis

```mermaid
flowchart LR
    subgraph F1["Flow 1: Issue New Service Token (4 clicks from Dashboard)"]
        D1["Dashboard"] -->|"Click 'New Token' (1)"| QE["QuickEntryModal"]
        QE -->|"Select Citizen dropdown (2)"| S1["Select Service dropdown (3)"]
        S1 -->|"Select Cash/UPI/Udhar + Submit (4)"| OK1["Token Created (No receipt preview)"]
    end

    subgraph F2["Flow 2: Collect Citizen Udhar Settlement (4 clicks)"]
        D2["Sidebar -> Citizens / C"] -->|"Scroll/Search Citizen (1)"| L1["Click 'Ledger' (2)"]
        L1 -->|"Verify prefilled amount + Method (3)"| S2["Click 'Accept Settlement' (4)"]
        S2 --> OK2["Balance Updated"]
    end

    subgraph F3["Flow 3: Close Daily Rojmel (4 clicks)"]
        R1["Sidebar -> Rojmel / R"] -->|"Review Aavak & Javak (1)"| C1["Click 'Close Day' (2)"]
        C1 -->|"Enter physical cash + notes (3)"| S3["Click 'Close & Lock Daybook' (4)"]
        S3 --> LCK["Daybook Locked Banner"]
    end

    subgraph F4["Flow 4: Record Walk-in Receipt / Udhar (5-6 clicks)"]
        T1["Sidebar -> Transactions / P"] -->|"Click 'Record Receipt' (1)"| M1["Switch tab: Walk-in (2)"]
        M1 -->|"Pick preset chip (3) + ₹ chip (4)"| M2["Pick Payment Mode (5) + Save (6)"]
    end
```

### Friction Points Observed
1. **Unsearchable `<select>` for Citizens & Services (`QuickEntryModal.tsx:239`, `ApplicationsPage.tsx:536,553`):** Long citizen registries and service catalogs force scrolling native `<select>` dropdowns; only `TransactionsPage.tsx:779-811` adds a separate search input above `<select>`.
2. **Broken Mobile Views on Rojmel & Reports (`DailyRojmelPage.tsx:390,444`, `ReportsPage.tsx:229`):** Both wrap tables in `.hide-on-mobile` without rendering mobile card lists, leaving mobile/Android APK users with blank content areas.
3. **Hidden Desktop Filter Controls (`TransactionsPage.tsx:372`, `components.css:1143`):** `.trans-filter-toggle-btn` has `display: none` above `768px`, making Payment Method, Date Preset, and Reset Filters unreachable on desktop.
4. **Print Receipt Does Not Isolate a Receipt (`ApplicationsPage.tsx:152-154`):** `printReceipt()` simply calls `window.print()` on the Applications table view without a dedicated printable token slip.
5. **No Global Search / Command Palette:** Operators switching between citizen lookup, token lookup, and quick entry rely on single-key shortcuts (`w`, `c`, `r`, `p`, `?` in `AppLayout.tsx:29-40`) with no visual discoverability on mobile or command search.
6. **Hard-coded Credentials on Login (`LoginPage.tsx:7-8,395-436`):** Pre-filled credentials and quick-fill buttons expose operator passwords in client source and clutter the auth terminal.

---

## 3. Current UI Problems (Grouped & Prioritized)

### P0 — Functional & Accessibility Blockers
- **WCAG 2.2 AA Contrast Failures:** `--text-dim` (`#71717a` on `#18181b` dark = ~3.6:1; `#a1a1aa` on `#ffffff` light = ~2.5:1) fails 4.5:1 normal text contrast across table metadata, labels, and empty states (`variables.css:32,150`). `--accent` (`#c2410c`) on dark `#18181b` (~3.8:1) fails 4.5:1 when used for text (`Sidebar.tsx:262`, `LoginPage.tsx:183`).
- **Missing Mobile Content on Rojmel & Reports:** Tables hidden via `.hide-on-mobile` lack mobile card counterparts (`DailyRojmelPage.tsx:390,444`, `ReportsPage.tsx:229`).
- **Desktop Filter Drawer Inaccessible:** `.trans-filter-toggle-btn` is `display: none` on desktop (`components.css:1143`), locking out method/date filters on `TransactionsPage.tsx:370-458`.
- **Inaccessible Modals & Clickable Divs:** Inline modals across all 6 pages omit `role="dialog"`, `aria-modal="true"`, `Escape` handling, focus trap, and scroll lock; mobile cards use clickable `<div>` without keyboard/role support (`ApplicationsPage.tsx:470`, `CitizensPage.tsx:445`).
- **Touch Targets < 44px:** `.topbar-right .btn` is forced to `34px` on mobile (`responsive.css:181-184`), and `.btn-table-action` (`components.css:568`) is ~26px tall.
- **No Error States on Data Queries:** Every `useQuery` across Dashboard, Applications, Citizens, Rojmel, Transactions, Reports, and Settings ignores `isError` / `error`, rendering empty tables on API failure instead of retryable error states.

### P1 — Visual Hierarchy, Consistency & System Debt
- **Orphaned Design System Primitives:** `StatCard.tsx`, `Badge.tsx`, and `EmptyState.tsx` are unused; `Modal.tsx` and `Button.tsx` are used only in `QuickEntryModal.tsx` (`Select-String` import audit). Pages duplicate raw HTML/CSS instead.
- **Raw Hex & Inline Style Sprawl:** Pages mix tokens with hardcoded hex (`#10b981`, `#ef4444`, `#f59e0b`, `#f97316`, `#d97706` in `DashboardPage.tsx:290,527,614`, `ApplicationsPage.tsx:356,367,591`, `TransactionsPage.tsx:280,654,1290`), undermining dark/light parity.
- **Iconography & Emoji Inconsistency:** Raw emojis (`☀️`, `🌙`, `📍`, `📞`, `⚠️`, `🏛️`, `🎨`, `📱`, `❌`, `⏳`, `👤`, `🖨️`, `✏️`, `🗑️`) mixed with inline raw `<svg>` paths (some with invalid JSX `stroke-width` in `LoginPage.tsx:124`) alongside `lucide-react` in `MobileDrawer.tsx` and `ToastContext.tsx`.
- **Theme-Blind SVG Logo:** `vce-logo.svg:19` relies on `@media (prefers-color-scheme: light)` inside `<img>`, failing to invert when toggling `data-theme` via `ThemeContext.tsx:21`, plus uses an orange drop-shadow glow (`Sidebar.tsx:30`, `LoginPage.tsx:110,178`).
- **Dead CSS & Class Mismatches:** `.show-on-mobile-only` (`DashboardPage.tsx:539`, `DailyRojmelPage.tsx:358`, etc.) is undefined in CSS; `.btn-ghost` and `.btn-lg` (`Button.tsx:27,33`) are undefined in `components.css`; `.metric-card` (`StatCard.tsx:39`) is undefined.

### P2 — Density, Typography, Navigation & Feedback
- **Density & Scannability:** `DashboardPage.tsx` stacks 4 stat cards + 5-column period ribbon + 2 charts + 7-col table; `TransactionsPage.tsx` Receipt modal (`:641-1305`) is a 660-line dense form with 4 nested chip grids and dual borders.
- **Typography Mixing:** `StatCard.tsx:66` uses `.font-tabular` (`--font-sans`) while `components.css:101` `.stat-value` uses `--font-mono`; table headers use `0.685rem` uppercase (`11px`, `components.css:421`) which is borderline illegible in high-glare Panchayat offices.
- **Destructive Actions Use `window.confirm()`:** `Sidebar.tsx:288`, `MobileDrawer.tsx:185`, `ApplicationsPage.tsx:417,737`, `CitizensPage.tsx:392`.
- **Misleading Export Action:** `ReportsPage.tsx:68-81` labels button "Excel" but executes `handleExportCSV` (`ReportsPage.tsx:71`).
- **Unused Query:** `SettingsPage.tsx:32-35` fetches `expenseCategories` without rendering any UI for managing them.

---

## 4. Component Inventory (Duplicates, One-Offs & Variants)

| Component / Pattern | Canonical File | Duplicates / Drift Found |
| :--- | :--- | :--- |
| **Modal Dialog** | `components/common/Modal.tsx` (used only in `QuickEntryModal.tsx:2`) | 10 inline `<div className="modal-backdrop open"><div className="modal-dialog">` implementations across `DashboardPage`, `ApplicationsPage`, `CitizensPage`, `DailyRojmelPage`, `TransactionsPage`, `SettingsPage`. |
| **Button** | `components/common/Button.tsx` (used only in `EmptyState.tsx`, `QuickEntryModal.tsx`) | Raw `<button className="btn ...">` in all 7 pages; `.btn-table-action` custom micro-buttons (`components.css:564`); `Button.tsx` references missing `.btn-ghost` & `.btn-lg`. |
| **Badge / Pill** | `components/common/Badge.tsx` (0 imports — unused) | `.badge` + `.badge-*` in `components.css:292-379` (pill `9999px` with dot); `.stat-pill` (`components.css:72`); `.token-pill` (`:456`); `.portal-tag` (`:536`); inline `<span>` badges (`Sidebar.tsx:172`, `TopBar.tsx:52`, `TransactionsPage.tsx:473`). |
| **Stat / KPI Card** | `components/common/StatCard.tsx` (0 imports — unused) | Raw `.stat-card` markup in `DashboardPage.tsx:211-265` and `DailyRojmelPage.tsx:280-354` (note: Rojmel Opening Balances card breaks single-value stat pattern into a 2-row key-value card). |
| **Empty State** | `components/common/EmptyState.tsx` (0 imports — unused) | Inline `<td colSpan>` text (`ApplicationsPage.tsx:298`, `CitizensPage.tsx:285`, `DailyRojmelPage.tsx:403`, `TransactionsPage.tsx:529`, `ReportsPage.tsx:257`) and `<div className="empty-state">` (`DashboardPage.tsx:427`). |
| **Segmented Control** | `.segmented-control` (`components.css:888`, `DailyRojmelPage.tsx:358`) | Hand-rolled inline flex segmented controls in `QuickEntryModal.tsx:152-230` and `TransactionsPage.tsx:693-751`. |
| **Search Input** | None shared | Hand-rolled `<div style={{position:'relative'}}><input/><svg/></div>` duplicated in `ApplicationsPage.tsx:171`, `CitizensPage.tsx:149`, `TransactionsPage.tsx:347,779`. |
| **Skeletons** | `Skeleton.tsx`, `PageSkeletons.tsx` | Inline `<tr>` `<Skeleton>` loops duplicated inside `ApplicationsPage.tsx:268`, `CitizensPage.tsx:260`, `TransactionsPage.tsx:507`, `ReportsPage.tsx:242` instead of `PageSkeletons.tsx` (let's check `PageSkeletons.tsx` coverage — `DashboardSkeleton`, `RojmelSkeleton`, `SettingsSkeleton` used; table skeletons inline). |

---

## 5. Information Architecture: Current vs. Proposed

### Current Navigation (`Sidebar.tsx:42-186`, `MobileBottomNav.tsx:12-54`)
- **4 Sidebar Groups, 7 Routes + 1 Download Link:** Overview (`Dashboard`) -> Services & Citizens (`Applications`, `Citizens & Udhar`) -> Daily Financials (`Daily Rojmel`, `Transactions Journal`) -> Reports & Admin (`Reports & Audit`, `Center Settings`, `Android App APK`).
- **Mobile Bottom Nav:** `Home`, `Work`, `[+ FAB]`, `Rojmel`, `Citizens` (leaves `Transactions`, `Reports`, `Settings` in `MobileDrawer`).
- **Issues:** (1) Dual-language parentheticals in every nav item (`Citizens & Udhar (નાગરિક ખાતાવહી)`) wrap or clip on narrow widths; (2) No unified search/command palette (`Cmd/Ctrl+K`); (3) **Prepaid Portal Wallets** live buried inside `SettingsPage.tsx:460` and are only triggered as a modal from `DashboardPage.tsx:152`, rather than surfaced clearly in Daily Financials / Overview; (4) **Mandated ₹20/Unit Govt Work Orders** (`README.md:27-30`, `ReportsPage.tsx:155`) have no dedicated filter/view entry point outside Reports.

### Proposed Information Architecture (Preserving All Routes)
Keep all existing URLs (`/dashboard`, `/work`, `/citizens`, `/rojmel`, `/transactions`, `/reports`, `/settings`, `/login`) and legacy redirects intact, while clarifying hierarchy:
1. **Primary Workspace (`Sidebar` + `Cmd/Ctrl+K` Command Bar):**
   - **Overview:** `Dashboard` (`/dashboard`) — Today's pulse, pending work queue, low-balance portal wallet alerts.
   - **Operations:** `Applications` (`/work`) — Service tokens, Govt ₹20/unit bulk orders tab/filter, receipt slip view; `Citizens & Khata` (`/citizens`) — Resident profiles, Udhar balances, WhatsApp reminders.
   - **Bookkeeping:** `Daily Rojmel` (`/rojmel`) — Opening/closing drawer tally, Aavak/Javak, Day Close & GP Remittance; `Transactions` (`/transactions`) — Searchable cash/UPI/Udhar/expense journal.
   - **Governance & System:** `Reports & Audit` (`/reports`) — 11 statutory statements, print & export; `Settings` (`/settings`) — GP profile, Portal Wallets, Service & Expense Categories, Appearance, APK.
2. **Global Utilities (TopBar / Sidebar Footer):**
   - `Cmd/Ctrl+K` Command Palette (instant jump to citizen, token, route, or quick action) replacing collision-prone single-letter shortcuts unless `Cmd/Ctrl` or non-input focus is explicitly indicated.
   - Clean English primary nav labels with optional Gujarati subtitle/tooltip or language toggle preference (eliminating noisy inline parentheticals).

---

## Open Questions

1. **Login Quick-Fill & Default Credentials (`LoginPage.tsx:7-8,395-436`):** Should pre-filled credentials and the "Fill Operator Login / Fill Shift Backup" buttons be removed in production builds (or gated behind `import.meta.env.DEV`), or are they intentionally required for demo/kiosk evaluation?
2. **Gujarati Bilingual Display Strategy:** Should Gujarati labels remain inline alongside English in headings/nav items (e.g. `Daily Rojmel (દૈનિક રોજમેળ)`), or move to a clean toggleable bilingual mode / subtle secondary caption so primary scannability stays crisp?
3. **Excel Export (`ReportsPage.tsx:68-81`):** `README.md:61` mentions `.xlsx` and `.pdf` export. Does the backend expose dedicated `/api/reports/export` endpoints for `.xlsx`/`.pdf`, or is `ReportsPage.tsx` currently limited to client-side CSV + browser Print-to-PDF? (NOT FOUND in `frontend/src/api/client.ts`).
4. **Expense Categories UI (`SettingsPage.tsx:32-35`):** `SettingsPage` queries `settings-expense-categories` but renders no UI for adding/deleting expense categories (only Work Categories at `:512-544`). Should Expense Categories management be exposed in Settings?
5. **Token Receipt Print View (`ApplicationsPage.tsx:152-154`):** Currently `printReceipt()` calls `window.print()` on the ledger table. Should Phase 3 design a dedicated printable Token Acknowledgment Receipt modal/layout (`TK-YYYYMMDD-XXXX`)?

---

## Keep / Improve / Remove List per Screen

| Screen | Keep | Improve | Remove |
| :--- | :--- | :--- | :--- |
| **Global Shell** (`AppLayout`, `Sidebar`, `TopBar`, `MobileBottomNav`, `MobileDrawer`) | Fixed desktop sidebar + sticky topbar + mobile bottom nav with center FAB; connection latency pill; `.is-native-app` APK hiding; shift countdown badge | Unify icon set to `lucide-react`; replace raw `<img>` logo with theme-aware inline SVG; add `Cmd/Ctrl+K` command palette; increase mobile topbar touch targets to `>= 44px`; replace `window.confirm` logout with styled Confirm Dialog | Inline emoji theme toggle (`☀️`/`🌙` in `ThemeContext.tsx:65`); orange glow drop-shadow on logo (`Sidebar.tsx:30`); undefined `.show-on-mobile-only` class |
| **Login** (`LoginPage.tsx`) | 2-column civic hero + operator terminal split; CapsLock detector; 8-hour shift notice; APK download card | Fix JSX `stroke-width` -> `strokeWidth`; unify icons to `lucide-react`; tone down radial grid noise; elevate contrast of dim labels | Pre-filled credentials & quick-fill credential buttons (pending Open Question #1); raw emoji alert icons (`❌`, `⏳` at `:265`) |
| **Dashboard** (`DashboardPage.tsx`) | 4 today KPI cards; 5-metric period ribbon (incl. Sec 44ADA & GP share); 7-day cash bar chart; expense breakdown; today's applications table + mobile cards; Wallet top-up modal | Adopt shared `StatCard`, `Modal`, `EmptyState`, `Badge`; add API error/retry state; fix raw hex colors to tokens; improve 7-day chart axis labels/hover tooltips; surface low-balance portal wallet warning | Duplicate inline `.modal-backdrop` markup (`:598`); inline hardcoded hex overrides (`#10b981`, `#ef4444`, `#f97316`) |
| **Applications** (`ApplicationsPage.tsx`) | Search + status + category filters; 9-column ledger table + mobile cards; New/Edit/Details modals with fee-split preview | Replace `<select>` citizen/service pickers with searchable combobox; convert clickable mobile card `<div>` to accessible interactive pattern; add dedicated printable Token Receipt view (`TK-...`); replace `window.confirm` delete; add error state | Raw emojis in cells/buttons (`📍`, `📞`, `✏️`, `🗑️`); duplicate inline modals; unguarded `window.print()` on table |
| **Citizens & Khata** (`CitizensPage.tsx`) | Search + category + "Only Pending Udhar" toggle; directory table + mobile cards; Khata settlement modal; WhatsApp reminder deep-link | Adopt shared `Modal`, `Badge`, `EmptyState`; add error state; replace `window.confirm` delete; make mobile cards keyboard-accessible; move WhatsApp action cleanly into mobile card actions too | Inline hardcoded hex colors; duplicate modal markup |
| **Daily Rojmel** (`DailyRojmelPage.tsx`) | Date selector; GP Remittance & Close Day workflows; Deficit warning & Day Closed banners; Opening/Aavak/Javak/Closing cards; dual Aavak/Javak ledger; print letterhead | **Add mobile card list inside `#card-aavak` and `#card-javak`**; fix segmented tab visibility (`md:hidden` / proper responsive class instead of undefined `.show-on-mobile-only`); adopt shared `Modal` & `EmptyState`; add error state | Broken `.show-on-mobile-only` class; duplicate inline modals |
| **Transactions** (`TransactionsPage.tsx`) | 4 type tabs (All/Receipts/Expenses/Udhar); dual-mode Receipt/Udhar modal with walk-in & Udhar presets + quick ₹ chips; Expense modal | **Unhide filter drawer toggle on desktop** (`.trans-filter-toggle-btn` currently hidden); simplify Receipt modal density & replace raw emojis in preset/method chips with `lucide-react` icons; adopt shared `Modal` & `EmptyState`; add error state | `⚠️` emoji in table amount cells (`:573,630`); `display: none` on desktop filter toggle; duplicate modal markup |
| **Reports** (`ReportsPage.tsx`) | 11 statutory statement types; 13 FY/period presets; dynamic columns + totals badge; official print letterhead & Talati/VCE dual signatures | **Add mobile report card view** (`.report-mobile-card-list` currently unrendered); clarify CSV vs Excel export behavior (Open Question #3); adopt shared `EmptyState`; add error state | Misleading "Excel" label calling CSV exporter (`:71`) unless wired to true `.xlsx` |
| **Settings** (`SettingsPage.tsx`) | GP Center Profile form; Light/Dark theme selector cards; APK card; Portal Wallets list + top-up; Service Categories | Render Expense Categories manager (`:32` already fetches it); replace `☀️`/`🌙`/`🏛️`/`🎨`/`📱` emojis with `lucide-react`; adopt shared `Modal`; add error state | Orphaned unused `expenseCategories` query (either use or remove); duplicate inline modals |
