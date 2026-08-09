# Antigravity Guide — TradingBot Next.js UI Redesign

## Objective

Redesign the existing functional Next.js TradingBot dashboard to match the supplied **light-mode reference image**:

`a_clean_white_light_gray_fintech_trading_dashboard.png`

The goal is a **sharp-edged, minimal, professional, monochrome/light fintech trading terminal**.

**Do not rebuild the application from scratch.** Preserve all existing functionality, APIs, WebSockets, business logic, routing, state management, authentication, charts, order execution, and data handling.

The reference image defines the **visual design**. The existing application defines the **functionality and data behavior**.

---

# 1. First: Analyze the Existing Project

Before modifying anything:

1. Inspect the entire Next.js project.
2. Identify:
   - App Router / Pages Router
   - Main dashboard page
   - Layout components
   - Sidebar
   - Header
   - Market components
   - Portfolio cards
   - Chart components
   - Order form
   - Add Funds form
   - System Health components
   - Order Book
   - Theme implementation
   - Global CSS/Tailwind configuration
   - Component library, if any
3. Identify existing:
   - API integrations
   - WebSocket connections
   - Trading logic
   - State management
   - Authentication
   - Chart libraries
4. Do **not** modify backend/API/business logic unless absolutely necessary for UI compatibility.

Create a component mapping similar to:

```text
Current Application
│
├── Sidebar
├── Header
├── Portfolio
│   ├── Market List
│   ├── Balance
│   ├── Invested
│   ├── Profit
│   └── Portfolio Value
│
├── PnL
├── Trading Chart
├── Order Book
│
└── Right Panel
    ├── Manual Order
    └── Add Funds
```

Then map existing components onto the target design.

---

# 2. Overall Design Direction

The new UI should look like a **professional institutional trading terminal**, not a typical SaaS dashboard.

Use:

- White background
- Very light gray surfaces
- Black/dark charcoal text
- Thin gray borders
- Sharp rectangular cards
- Minimal/no rounded corners
- High information density
- Strong typography hierarchy
- Subtle shadows only where necessary
- Minimal decoration
- No gradients
- No glassmorphism
- No excessive animations
- No purple/blue dashboard aesthetic

The generated reference image is the primary visual target.

---

# 3. Color System

Create a centralized theme system.

Recommended values:

```css
--background: #ffffff;
--surface: #ffffff;
--surface-secondary: #f7f7f7;
--surface-tertiary: #f2f2f2;

--border: #dedede;
--border-strong: #c8c8c8;

--text-primary: #111111;
--text-secondary: #555555;
--text-muted: #888888;

--black: #000000;
--white: #ffffff;

--success: #16a34a;
--danger: #ef4444;
```

Use semantic variables such as:

```css
--color-bg
--color-surface
--color-border
--color-text
--color-muted
--color-success
--color-danger
```

Do not scatter colors throughout individual components.

---

# 4. IMPORTANT — Preserve Trading Graph Colors

The UI should be monochrome/light mode, **but trading graph colors must remain semantically meaningful**.

## Green

Use green for:

- Positive price movement
- Positive PnL
- Buy-side/positive depth
- Positive percentage changes
- Bullish graph segments

Recommended:

```css
--chart-green: #16a34a;
```

## Red

Use red for:

- Negative price movement
- Negative PnL
- Sell-side/negative depth
- Negative percentage changes
- Bearish graph segments

Recommended:

```css
--chart-red: #ef4444;
```

Do **not** convert trading chart red/green into grayscale.

Example:

```text
BTC   -0.04%   → RED
ETH   +0.10%   → GREEN
BNB   +1.55%   → GREEN
SOL   +3.36%   → GREEN
XRP   +1.98%   → GREEN
```

Preserve the application's existing logic for determining positive/negative states.

---

# 5. Overall Layout

Use a three-part desktop structure:

```text
Sidebar | Main Dashboard | Right Trading Panel
```

Recommended proportions:

```text
Sidebar: ~220px
Main content: flexible
Right panel: ~330px
```

Conceptually:

```text
┌──────────────────────────────────────────────────────────────┐
│ Sidebar │ Header / Global Controls                           │
│         ├─────────────────────────────────────────────────────┤
│         │                                                     │
│         │ Portfolio                              Manual Order │
│         │                                                     │
│         │ Markets      Balance   Invested Profit Value       │
│         │                                                     │
│         │ System       PnL Cards                              │
│         │ Health                                                │
│         │             Trading Chart                           │
│         │                                                     │
│         │             Order Book                              │
└──────────────────────────────────────────────────────────────┘
```

---

# 6. Sidebar Redesign

Create a minimal white navigation rail.

Structure:

```text
┌─────────────────────┐
│ 〽 TradingBot       │
├─────────────────────┤
│ ▦ Dashboard         │
│ ∿ Positions         │
│ ◴ History           │
│ ↗ Performance       │
│ ♧ Alerts            │
│ ▣ Wallet            │
│ ▤ Reports           │
│ ⚙ Settings          │
│                     │
│                     │
│ ↪ Log Out           │
│                     │
│ ┌─────────────────┐ │
│ │ System Status   │ │
│ │ ● Connected     │ │
│ └─────────────────┘ │
└─────────────────────┘
```

Styling:

- White background
- Right border
- No gradient
- No rounded sidebar container
- Thin borders
- Black icons
- Dark active state

Active Dashboard:

```css
background: #111111;
color: #ffffff;
```

Inactive items:

```css
background: transparent;
color: #333333;
```

---

# 7. Header

Keep the header minimal.

Include the existing controls:

```text
USD INR EUR   │   ⏸   KILL SWITCH   ↻  ☼  ♧  TB
```

Preserve their existing functionality.

Currency selector:

```text
┌─────┬─────┬─────┐
│ USD │ INR │ EUR │
└─────┴─────┴─────┘
```

Selected:

```css
background: #111111;
color: white;
```

Unselected:

```css
background: white;
color: #555555;
```

---

# 8. Portfolio Header

Main title:

```text
Portfolio
```

Use large, bold, black typography.

Avoid excessive decorative icons.

---

# 9. Market Panel

Each market should be a sharp rectangular row:

```text
┌─────────────────────────────────────────┐
│ ◉  BTC              mini chart   $65,042│
│    USDT                         -0.04%  │
└─────────────────────────────────────────┘
```

Each row contains:

- Asset icon
- Symbol
- Pair
- Mini sparkline
- Price
- Percentage change

Negative:

```text
price change → red
sparkline → red
```

Positive:

```text
price change → green
sparkline → green
```

Do not use colored card backgrounds.

---

# 10. Portfolio Statistic Cards

Use sharp-edged cards for:

- Available Balance
- Total Invested
- Total Profit
- Portfolio Value

Example:

```text
┌────────────────────┐
│ AVAILABLE BALANCE  │
│                    │
│ USD                │
│ 2,500.00           │
└────────────────────┘
```

CSS direction:

```css
border: 1px solid #dedede;
border-radius: 0;
background: #ffffff;
```

Avoid:

- gradients
- colored card backgrounds
- heavy shadows
- rounded pills

---

# 11. PnL Cards

Place below portfolio statistics:

```text
┌──────────────┐
│ DAILY PNL    │
│ +USD 0.00    │
└──────────────┘

┌──────────────┐
│ WEEKLY PNL   │
│ +USD 0.00    │
└──────────────┘

┌──────────────┐
│ MONTHLY PNL  │
│ +USD 0.00    │
└──────────────┘
```

Positive values remain green.

Negative values remain red.

---

# 12. Asset Tabs

Use minimal rectangular tabs:

```text
┌─────┐ ┌─────┐ ┌─────┐ ┌─────┐ ┌─────┐
│ BTC │ │ ETH │ │ BNB │ │ SOL │ │ XRP │
└─────┘ └─────┘ └─────┘ └─────┘ └─────┘
```

Selected:

```css
background: #111111;
color: #ffffff;
```

Unselected:

```css
background: #ffffff;
border: 1px solid #dddddd;
```

---

# 13. Main Price Chart

Use a clean rectangular chart container:

```text
┌────────────────────────────────────────────────────┐
│ ZEC/USDT PRICE CHART                               │
│                                                    │
│                    Indicators ▼   15m  1H  1D  1W│
│                                                    │
│       price                                        │
│        │         ╱╲                                │
│        │    ╱───╯  ╲___                            │
│        │___╯            ╲___╱                      │
│                                                    │
│             volume                                 │
└────────────────────────────────────────────────────┘
```

Preserve the existing chart library and functionality.

Only update:

- chart container
- axes
- grid
- labels
- tooltip
- controls
- background

Chart background:

```text
#ffffff
```

Grid:

```text
#eeeeee
```

Preserve semantic chart colors.

---

# 14. Chart Controls

Use:

```text
Indicators ▼    15 Min    1 Hour    1 Day    1 Week
```

Selected control:

```css
background: #111111;
color: #ffffff;
```

Avoid rounded pill controls.

---

# 15. Order Book

Keep the existing Order Book data and functionality.

Visually:

```text
┌────────────────────────────────────────────┐
│ ORDER BOOK DEPTH                           │
├────────────────────────────────────────────┤
│                                            │
│             /\                             │
│           /    \                           │
│        __/      \__                        │
│                                            │
└────────────────────────────────────────────┘
```

Use red and green appropriately for sell/buy depth.

Preserve:

- real-time data
- WebSocket updates
- tooltips
- calculations

Only change presentation.

---

# 16. Manual Order Panel

Place the manual order form in a clean right-side panel.

Structure:

```text
┌─────────────────────────────┐
│ ✈ MANUAL ORDER              │
│                             │
│ ┌───────────┬─────────────┐ │
│ │ BUY       │ SELL        │ │
│ └───────────┴─────────────┘ │
│                             │
│ SYMBOL                      │
│ ┌─────────────────────────┐ │
│ │ BTC/USDT              ▼ │ │
│ └─────────────────────────┘ │
│                             │
│ AMOUNT (CRYPTO)             │
│ ┌─────────────────────────┐ │
│ │ 0.01                    │ │
│ └─────────────────────────┘ │
│                             │
│ ┌─────────────────────────┐ │
│ │      EXECUTE BUY        │ │
│ └─────────────────────────┘ │
└─────────────────────────────┘
```

Buy:

```css
background: #16a34a;
color: white;
```

Sell:

```css
background: #ef4444;
color: white;
```

Do not use gradients.

---

# 17. Add Funds

Place below Manual Order.

Structure:

```text
┌─────────────────────────────┐
│ ADD FUNDS                   │
│                             │
│ Currency                    │
│ ┌─────────────────────────┐ │
│ │ USD                   ▼ │ │
│ └─────────────────────────┘ │
│                             │
│ Amount                      │
│ ┌─────────────────────────┐ │
│ │ 2500                    │ │
│ └─────────────────────────┘ │
│                             │
│ □ Clear existing history    │
│                             │
│ ┌─────────────────────────┐ │
│ │       Add Funds →       │ │
│ └─────────────────────────┘ │
│                             │
│ ✓ Added 2500.00 to USD      │
│   balance                   │
└─────────────────────────────┘
```

Use black for the primary Add Funds button.

Success messages can remain green.

---

# 18. Inputs

All inputs should become sharp and minimal:

```css
border: 1px solid #d8d8d8;
border-radius: 0;
background: #ffffff;
color: #111111;
```

Focus:

```css
border-color: #111111;
outline: none;
```

Avoid large rounded inputs.

---

# 19. Buttons

Primary:

```text
BLACK BACKGROUND
WHITE TEXT
```

Buy:

```text
GREEN BACKGROUND
WHITE TEXT
```

Sell:

```text
RED BACKGROUND
WHITE TEXT
```

Secondary:

```text
WHITE BACKGROUND
BLACK TEXT
GRAY BORDER
```

No gradients or excessive shadows.

---

# 20. System Health

Redesign System Health as compact technical status cards.

Example:

```text
┌─────────────────────────────────────┐
│ DATABASE                       ●    │
│ OK                                 │
│ 1ms latency                        │
└─────────────────────────────────────┘
```

Statuses:

```text
Connected / Healthy → green
Warning             → amber
Error               → red
```

Do not change health-check logic.

---

# 21. Typography

Use a clean modern sans-serif, preferably Inter or the project's existing equivalent.

Suggested hierarchy:

```text
Page title:      32px / 700
Section heading: 15–16px / 600
Card label:      11–12px / 500
Primary value:   20–24px / 700
Body:            13–14px / 400
```

The application should feel technical and professional.

---

# 22. Borders and Radius

This is critical.

Move away from rounded-card aesthetics.

Prefer:

```css
border-radius: 0px;
```

for:

- cards
- inputs
- buttons
- panels
- tabs

If absolutely necessary:

```css
border-radius: 2px;
```

Avoid:

```text
rounded-xl
rounded-2xl
rounded-full
```

except for genuinely circular icons or avatars.

---

# 23. Spacing

Use a consistent spacing system:

```text
4px
8px
12px
16px
20px
24px
32px
```

Cards should have enough whitespace without becoming excessively large.

---

# 24. Responsive Design

## Desktop

```text
Sidebar | Main Dashboard | Trading Panel
```

## Tablet

Collapse or narrow the sidebar and reduce right-panel width.

## Mobile

Stack:

```text
Header
↓
Portfolio Stats
↓
Markets
↓
PnL
↓
Chart
↓
Order Book
↓
Manual Order
↓
Add Funds
```

Do not allow horizontal overflow.

---

# 25. Dark Mode

If the existing application already supports dark mode, **do not remove it**.

Use semantic theme variables:

```css
[data-theme="light"] {
    --bg: #ffffff;
    --surface: #ffffff;
    --text: #111111;
    --border: #dddddd;
}

[data-theme="dark"] {
    --bg: #000000;
    --surface: #0b0b0b;
    --text: #ffffff;
    --border: #2a2a2a;
}
```

The existing theme toggle must continue working.

---

# 26. Icons

Use the existing icon library if available.

If using Lucide, suitable icons include:

```text
LayoutDashboard
Activity
History
TrendingUp
Bell
Wallet
FileText
Settings
LogOut
Send
Database
Radio
Server
Sun
RefreshCw
```

Icons should be:

- monochrome
- thin
- consistent
- approximately 16–18px

Use color primarily for meaningful status indicators.

---

# 27. Preserve Existing Functionality

Do not break:

## Trading

- Buy
- Sell
- Order execution
- Amount validation
- Symbol selection
- Balance checks

## Market Data

- Live prices
- Price changes
- WebSocket updates
- Market selection

## Charts

- Timeframe selection
- Indicators
- Data updates
- Tooltips
- Zooming, if currently available

## Portfolio

- Balance
- Invested amount
- Profit
- Portfolio value
- Daily PnL
- Weekly PnL
- Monthly PnL

## System

- Database status
- WebSocket status
- Exchange feed status

## Funds

- Add Funds
- Currency selection
- Amount
- Clear history
- Balance updates

## Navigation

Every existing route must continue working.

---

# 28. Component Architecture

If the project is already componentized, preserve its architecture.

If refactoring is needed, a possible structure is:

```text
components/
├── layout/
│   ├── Sidebar.tsx
│   └── Header.tsx
│
├── portfolio/
│   ├── PortfolioStats.tsx
│   ├── PnLCards.tsx
│   ├── MarketList.tsx
│   └── MarketRow.tsx
│
├── trading/
│   ├── PriceChart.tsx
│   ├── OrderBook.tsx
│   ├── ManualOrder.tsx
│   └── AddFunds.tsx
│
├── system/
│   └── SystemHealth.tsx
│
└── ui/
    ├── Card.tsx
    ├── Button.tsx
    ├── Input.tsx
    └── Tabs.tsx
```

Do not create unnecessary abstraction.

---

# 29. CSS / Tailwind Strategy

If using Tailwind:

- Create reusable design tokens.
- Prefer semantic utility classes.
- Avoid excessive arbitrary color values.
- Avoid duplicating the same visual styles across components.

If using CSS Modules, follow the existing architecture.

**Do not migrate Tailwind → CSS or CSS → Tailwind unless absolutely necessary.**

---

# 30. Animations

Keep animations restrained.

Allowed:

- chart updates
- loading states
- dropdown transitions
- sidebar collapse
- notifications

Avoid:

- floating cards
- glowing borders
- neon effects
- excessive hover animations
- gradient animations

---

# 31. Visual Comparison Checklist

Compare the implemented UI against the supplied reference image.

## Layout

- Is sidebar width similar?
- Is right order panel aligned?
- Is chart positioned correctly?
- Is order book below the chart?
- Are cards aligned?

## Visual Language

- White/light-gray background?
- Thin gray borders?
- Sharp edges?
- Minimal shadows?
- Black typography?
- No purple/blue gradients?

## Trading Semantics

- Green = positive
- Red = negative
- Chart colors preserved

## Density

The target should feel:

> **clean + technical + minimal + professional + information dense**

Not:

> colorful + rounded + SaaS-like + decorative

---

# 32. Do Not Change These

Unless required for UI compatibility, do not change:

```text
API endpoints
Database schema
Authentication
Trading algorithms
WebSocket architecture
Backend services
Business logic
Data models
Environment variables
Existing routes
Trading calculations
```

This is primarily a frontend visual redesign.

---

# 33. Implementation Process

Follow this order.

## Phase 1 — Audit

Inspect the existing application.

## Phase 2 — Design System

Implement:

```text
colors
typography
borders
spacing
buttons
inputs
cards
tabs
```

## Phase 3 — Layout

Implement:

```text
sidebar
header
main grid
right trading panel
```

## Phase 4 — Dashboard Components

Update:

```text
markets
portfolio cards
PnL
system health
```

## Phase 5 — Trading Components

Update:

```text
price chart
chart controls
order book
manual order
add funds
```

## Phase 6 — Responsive

Test:

```text
1440px+
1024px
768px
390px
```

## Phase 7 — Regression Test

Verify every existing interaction.

---

# 34. Final Acceptance Criteria

The redesign is complete only when:

- [ ] UI visually resembles the supplied reference
- [ ] Light mode is the primary design
- [ ] Background is white/light gray
- [ ] Cards have sharp edges
- [ ] Borders are thin and subtle
- [ ] Typography is black/dark gray
- [ ] No purple/blue gradients remain
- [ ] Green/red trading semantics remain
- [ ] Price charts continue working
- [ ] WebSocket data continues updating
- [ ] Buy/Sell works
- [ ] Add Funds works
- [ ] Portfolio calculations remain unchanged
- [ ] Navigation remains functional
- [ ] Existing API integrations remain intact
- [ ] Dark mode, if currently supported, still works
- [ ] Responsive layout works
- [ ] No console errors
- [ ] No TypeScript errors
- [ ] No hydration errors
- [ ] No broken imports
- [ ] No unnecessary dependencies added

---

# 35. Recommended Antigravity Workflow

Do not give the agent the instruction to immediately rewrite the whole dashboard.

## Step 1 — Audit Prompt

Use:

> Before changing any code, audit the current Next.js project and produce a component-by-component migration plan for converting the existing UI to the attached TradingBot light-mode reference. Do not modify files yet. Identify which existing components should be restyled, which should be rearranged, and which functionality must be preserved. Pay particular attention to the chart, WebSocket market data, order execution, portfolio state, and add-funds functionality.

Review the resulting plan.

## Step 2 — Implementation Prompt

Then use:

> Proceed with the implementation according to the approved migration plan. Implement the redesign incrementally. After each major section, verify that existing functionality has not been broken. Do not replace live data with hardcoded screenshot values. Use the attached reference image as the visual source of truth.

---

# 36. Most Important Instruction

**Do not interpret this as a request to create a static screenshot or mockup.**

Transform the **existing functional Next.js application** into a production-quality implementation of the supplied reference design.

The reference image defines the **visual design**.

The existing application defines the **functionality and data behavior**.

**Existing functionality wins whenever there is a conflict with the image.**

Do not replace live data with hardcoded screenshot values.

Use the existing live data, state, API, and WebSocket connections.

The final result should look like the reference image while remaining a fully functional TradingBot application.
