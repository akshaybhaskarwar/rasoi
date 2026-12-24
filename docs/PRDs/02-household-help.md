# PRD: Household Help — Attendance, Salary & Khata

| | |
|---|---|
| **Status** | Draft — pending approval |
| **Owner** | Akshay (PM + Eng) |
| **Engineering estimate** | Phase 1: ~2.5 weeks. Phase 2: ~1 week. |
| **Last updated** | 2026-12-24 |

---

## 1. Problem

Most Indian households that use Rasoi employ one or more domestic helpers — a cook, a cleaning help, sometimes both, sometimes a driver or nanny. The money side of that relationship is tracked nowhere:

- **Leaves.** "How many chuttis did she take this month?" is answered from memory, badly. Nobody agrees.
- **Salary.** Base salary is known, but the *actual* payable amount — after excess leave and a loan installment — is recomputed from scratch on the 5th of every month, on a scrap of paper or not at all.
- **Advances and loans.** Money is given ad hoc (₹5,000 for a child's school fees) and repaid in informal installments. The outstanding balance is genuinely unknown to both sides within two months.
- **Joint households.** Whoever is home marks who came; whoever has cash pays. "I thought *you* paid her" is a real monthly event.

The cost of this is not just arithmetic. The common failure is a **dispute**: she says she came on the 14th, the family says she didn't, and there is no record either party trusts. That sours a relationship with someone who works inside your home.

Rasoi already owns the household's shared operational memory — stock, shopping, members. This is the same kind of problem with higher emotional stakes.

## 2. Goals

### Primary
- Reduce "what do I owe her this month?" from a 5-minute reconstruction to a **single screen that is already correct**.
- Daily attendance upkeep must cost **under 10 taps a month** for a helper with normal attendance.
- The outstanding loan balance is correct and visible **at all times**, with no manual maintenance.
- Every deduction is **shown as arithmetic** before payment is recorded — never a bare net figure.

### Secondary
- Give the household a per-month record credible enough to end disputes.
- Establish a money/ledger foundation (append-only, frozen snapshots) reusable for other household expenses later.

### Non-goals (Phase 1)
- Payroll or labour-law compliance, PF/ESI, tax, Form 16 — out of scope entirely, in every phase.
- Moving actual money. No UPI integration, no bank transfer. We record that cash was paid; we never hold or route it.
- GPS or biometric attendance. Explicitly rejected — see §10.
- Shareable Marathi statement for the helper (Phase 2).
- A helper who works across multiple Rasoi households sharing one profile (Phase 3).

## 3. The leave & deduction policy

This is the core of the feature, so it is specified before the flows.

### Model

Per helper:

| Field | Default | Meaning |
|---|---|---|
| `monthly_salary` | — | Base, in ₹ |
| `paid_leaves_per_month` | `4` | Quota of leaves taken with no deduction |
| `deduction_mode` | `fixed_per_day` | `fixed_per_day` or `pro_rata` |
| `deduction_per_day` | suggested | ₹ cut per chargeable leave day |
| `weekly_off` | `['sunday']` | Not working days; never consume quota |
| `salary_day` | `1` | Day of month the salary is handed over |
| `carry_forward_leaves` | `false` | Unused quota lapses at month end |

### Computation

```
working_days  = days_in_month − weekly_offs − declared_holidays
leaves_taken  = Σ (absent = 1.0, half_day = 0.5)   ← working days only
chargeable    = max(0, leaves_taken − paid_leaves_per_month)
deduction     = chargeable × per_day_rate
net_payable   = base − deduction − loan_installment + bonus + reimbursements
```

Three things must **never** consume quota: the weekly off, a declared holiday/festival, and a day the user explicitly excuses (below).

### The per-day rate is negotiated, not derived

₹6,000 ÷ 30 = ₹200/day. ÷ actual days = ₹214 in February. ÷ working days (26) = ₹231. All three are defensible and they disagree by 15%, so the app must not silently pick one.

Real households agree a flat figure up front — *"₹6,000, 4 chuttis, after that ₹200 a day."* So `fixed_per_day` is the default mode, and the field is **pre-filled with `salary ÷ working_days` as a suggestion** that the user can overwrite. The rate is rendered in plain text everywhere a deduction appears. `pro_rata` remains available for households that genuinely want it recomputed monthly.

### Attendance statuses

An earlier draft had a separate `paid_leave` status. It is redundant: the quota is what decides whether an absence is paid. Final enum:

| Status | Quota effect | Money effect |
|---|---|---|
| `absent` | 1.0 leave | Deducted once past quota |
| `half_day` | 0.5 leave | Half the day rate once past quota |
| `excused` | **none** | Never deducted |
| `holiday` | not a working day | None |

No row for a working day = **present**. The default is never written.

### `excused` is load-bearing, not a convenience

Households forgive — a sick child, a death in the family. Without an explicit way to say *"I'm not counting this one,"* users will simply **not mark the absence at all**, and then the attendance record rots and every number downstream of it is wrong. So the escape hatch is on the critical path, offered at the exact moment the quota is crossed (§5).

Excused days appear on the payslip as their own line ("1 leave excused"), so the generosity is recorded rather than hidden.

### Edge cases — decided

| Case | Decision |
|---|---|
| Unused quota at month end | **Lapses.** A rolling balance is hard to explain. `carry_forward_leaves` toggle deferred to Phase 2 for annual-allowance households. |
| Quota period vs. pay cycle | Quota and attendance follow the **calendar month**, even when `salary_day` is the 5th. People say "she took 5 chuttis this month," never "this pay cycle." `salary_day` only controls when payment is due. |
| Deduction exceeds ~50% of salary | **Stop and prompt**, do not render a payslip. Twenty absences is a resignation or an agreed unpaid month, not a deduction — auto-computing ₹1,400 net would be wrong in a way nobody notices. |
| Helper joins mid-month | **Pro-rate the quota** (joined on the 16th → 2 leaves). Otherwise half a month earns a full month's allowance. |
| Salary raised mid-history | Payslips freeze their own inputs (§5). Raising her salary in March never rewrites December. |

## 4. Information architecture

The bottom nav is full at five tabs (`NAV_ITEMS` in `frontend/src/components/BottomNavigation.js`) and this is not a primary daily destination. **No sixth tab.**

- New route `/helpers`, color **teal `#14B8A6`** — the only unclaimed slot in the existing nav palette.
- **Entry points:**
  1. A compact "Today's help" strip near the top of `HomePage`, rendered only when the household has ≥1 active helper. Avatars in a row; tap one to mark. This is the 2-second daily interaction.
  2. A tile in the existing Quick Access grid on `HomePage`.
  3. The desktop nav strip in `DualContextHeader`.

### Naming

English label is **"Household Help"**, never "Maid" — dated at best, pejorative at worst, and the app is mostly read in Marathi anyway. `मदतनीस` (mr) / `सहायक` (hi).

## 5. User flow

### Setup (once per helper)
1. `/helpers` → **Add help**. Three fields: name, what they do, monthly salary.
2. Optional second step, skippable with defaults: weekly off, salary day, **paid leaves per month (4)**, per-day deduction (pre-filled).

### Daily — the only recurring interaction
Nothing. Attendance defaults to present. The user acts only on an exception.

### Marking an absence
1. Tap the helper's avatar in the HomePage strip, or a date in her month calendar.
2. Pick `Absent` / `Half day` / `Holiday`.
3. **If this crosses the quota**, a confirm sheet appears before the write:

```
┌──────────────────────────────────────────────┐
│  5th leave this month                        │
│                                              │
│  ₹200 will be deducted from December's       │
│  salary.                                     │
│                                              │
│  [  That's fine  ]  [ Don't count this one ] │
└──────────────────────────────────────────────┘
```

"Don't count this one" writes `excused` with an optional note.

### Catch-up, not nagging
No daily prompt. If working days are unmarked on open, one compact strip: *"Mark last 3 days for Lata"* with inline date chips. Dismissible.

### Payday
1. Salary-day reminder fires 2 days before and on the day.
2. Payslip card shows the full arithmetic, in the user's language, **before** the action:
   `₹6,000 − ₹400 (2 × ₹200) − ₹1,000 loan = ₹4,600`
3. **Mark as paid** → records method (cash/UPI/other) and date, freezes the snapshot, posts to the ledger.

### Giving an advance
`Khata` → **Give advance** → amount, reason, repayment plan ("₹1,000/month × 5"). Outstanding balance updates immediately. Next payslip auto-applies the installment, with a one-tap **skip this month** that carries the balance forward untouched.

## 6. Screens

### `/helpers` — hub
Per helper, one card:

```
┌─────────────────────────────────────────────┐
│ (LA)  Lata                      ● Present   │
│       Cook · Cleaning                       │
│       ▓▓▓▓░░  2 of 4 leaves left            │
│       ₹6,000 due 5 Jan  ·  Loan ₹3,200      │
└─────────────────────────────────────────────┘
```

At 4/4 the meter line flips to a quiet amber: *Quota used — further leaves deducted at ₹200/day.* The burn-down must be visible **before** payday; discovering a ₹600 cut on the 1st is the failure mode.

### Helper detail
- **Month calendar** — a month grid. Green dot present, grey absent, half-filled half-day, neutral for weekly-off and holidays (a Sunday must never read as an absence), blue ring for excused. Tap any date to change it.
- **Payslip card** — base, days worked / expected, leaves taken vs. quota, excused count, deduction with its rate shown, loan installment, bonus, **net payable**, then `Mark as paid`.
- **Khata** — outstanding balance as the headline number, then each advance and repayment with date, reason, and plan.
- **History** — past payslips, read-only.

## 7. Data model

Household-scoped collections, following the conventions already in the repo.

### `helpers`
```python
class Helper:
    id: str
    household_id: str
    name: str
    name_local: Optional[str]
    duties: List[str]                 # ['cook', 'cleaning', 'driver', ...]
    monthly_salary: float
    salary_day: int = 1
    weekly_off: List[str] = ['sunday']
    paid_leaves_per_month: float = 4
    deduction_mode: Literal['fixed_per_day', 'pro_rata'] = 'fixed_per_day'
    deduction_per_day: Optional[float]   # suggested = salary / working_days
    carry_forward_leaves: bool = False
    phone: Optional[str]
    start_date: date
    active: bool = True
    created_at: datetime
```

### `helper_attendance` — sparse
```python
class HelperAttendance:
    id: str
    household_id: str
    helper_id: str
    date: str                         # YYYY-MM-DD
    status: Literal['absent', 'half_day', 'excused', 'holiday']
    note: Optional[str]
    marked_by: str                    # user_id — kills "I thought you marked it"
    marked_at: datetime
```

**Only exceptions are stored.** No row on a working day means present. Unique index on `(helper_id, date)`; upsert on write.

### `helper_ledger` — append-only
```python
class HelperLedgerEntry:
    id: str
    household_id: str
    helper_id: str
    type: Literal['salary', 'advance', 'repayment', 'bonus', 'reimbursement']
    amount: float
    cycle: Optional[str]              # YYYY-MM
    date: date
    method: Optional[str]             # cash | upi | other
    note: Optional[str]
    recorded_by: str
    created_at: datetime
```

Outstanding loan = `Σ advances − Σ repayments`, always computed, never stored as a mutable field. Same append-only reasoning as `backend/models/prices.py`: the rows are thin, permanent, and leave room for later features without a migration.

### `helper_payslips` — frozen snapshot
```python
class HelperPayslip:
    id: str
    household_id: str
    helper_id: str
    cycle: str                        # YYYY-MM
    # frozen inputs — so later config changes never rewrite history
    base_salary: float
    working_days: int
    leaves_taken: float
    paid_leaves_quota: float
    excused_count: float
    chargeable_leaves: float
    per_day_rate: float
    deduction: float
    loan_installment: float
    bonus: float
    net_payable: float
    status: Literal['draft', 'paid'] = 'draft'
    paid_at: Optional[datetime]
    paid_via: Optional[str]
    paid_by: Optional[str]
```

Freezing every input is the whole point. A salary raise in March must not retroactively change what December's payslip says it paid.

### API

| Endpoint | Purpose |
|---|---|
| `GET/POST/PATCH/DELETE /api/helpers` | CRUD, household-scoped |
| `PUT /api/helpers/{id}/attendance` | Upsert one date |
| `POST /api/helpers/{id}/attendance/bulk` | Catch-up marking |
| `GET /api/helpers/{id}/month/{YYYY-MM}` | Calendar + quota state |
| `GET /api/helpers/{id}/payslip/{cycle}` | Computed draft |
| `POST /api/helpers/{id}/payslip/{cycle}/pay` | Freeze + post to ledger |
| `GET/POST /api/helpers/{id}/ledger` | Khata entries, outstanding balance |

## 8. Engineering breakdown

| Sub-task | Effort |
|---|---|
| `helpers` model + CRUD routes | 1 day |
| Attendance endpoints (upsert, bulk, month fetch) | 1 day |
| Payslip computation engine (quota, rate modes, cap, mid-month pro-rate) | 1.5 days |
| Ledger + outstanding balance + installment application | 1 day |
| Frontend: `/helpers` hub + add-help flow | 1.5 days |
| Frontend: month calendar + mark sheet + quota-crossing confirm | 2 days |
| Frontend: payslip card + mark-as-paid | 1.5 days |
| Frontend: khata screen | 1 day |
| HomePage "Today's help" strip + Quick Access tile + route/nav wiring | 0.5 day |
| Localization: all new labels in `getLabel` (en/hi/mr) | 0.5 day |
| **About page: new feature entry in all 3 languages** (§11) | 0.5 day |
| Salary-day reminders | 0.5 day |
| QA, edge cases, error UX | 1.5 days |
| **Total Phase 1** | **~14.5 working days (~2.5 weeks)** |

> Revises the ~1.5-week figure given verbally before the deduction policy moved into Phase 1. The payslip engine, the quota-crossing UX, and the khata are not trimmable without gutting the feature.

### Phase 2 (~1 week)
- Shareable monthly statement in Marathi/Hindi (WhatsApp text or PNG) the helper can actually see — the trust differentiator, since most disputes are "I *did* come that day."
- `carry_forward_leaves` for annual-allowance households.
- Festival bonus prompts, wired into the existing `AdminFestivalManager` (a Diwali bonus suggestion is a natural tie-in).

### Phase 3
- Yearly summary: total paid, leaves, bonus history.
- One helper across multiple Rasoi households (she works in three flats in the building).

## 9. Success metrics

| Metric | Phase 1 target | Source |
|---|---|---|
| Working days marked within 48h | ≥ 85% | server-side |
| Households with ≥1 helper completing a full payslip cycle | ≥ 60% within 60 days | server-side |
| Median taps per helper per month (attendance upkeep) | ≤ 10 | telemetry |
| Payslips paid without editing the computed net | ≥ 80% | server-side — a low number means the math doesn't match reality |
| Advances recorded with a repayment plan | ≥ 70% | server-side |

The fourth metric is the real one. If users routinely override the net payable, the policy model is wrong and no amount of UI polish fixes it.

## 10. Risks and mitigations

| Risk | Likelihood | Mitigation |
|---|---|---|
| User marks absences for a month, then stops — stale data silently produces a wrong payslip | **High** | Payslip refuses to finalise with >5 unmarked working days; shows a catch-up strip instead. |
| Deduction math is correct but the household disagrees with it | Med | Every figure on the payslip is editable before `Mark as paid`; the override is stored in the frozen snapshot with a note. |
| Feature reads as surveillance of an employee | Med | No GPS, no biometrics, no photo check-in, ever. Default-present framing, `excused` on the critical path, and the Phase 2 statement is *for* the helper. This is a khata, not a time clock. |
| Household members double-mark or contradict each other | Med | Upsert on `(helper_id, date)` — last write wins, `marked_by` recorded and shown on the date. |
| Money data in a pantry app raises privacy expectations we don't meet | Med | Household-scoped like inventory; no export outside the household in Phase 1; no third-party processing of any ledger row. |
| Scope creep into general household expense tracking | **High** | Explicitly out of scope. The ledger schema is reusable later, but no UI for it in this PRD. |

## 11. Definition of done

A feature is not shipped until the **About page is updated**. `frontend/src/pages/AboutPage.js` is the user-facing feature guide, and it currently documents six features; shipping a seventh without an entry leaves the page quietly wrong.

For this feature that means:
- A new entry in the `features` array (~line 359) with id `household-help`, the `Users`-family icon, teal `#14B8A6`, and `bg-teal-50`.
- A `features.householdHelp` block — `description` plus 4 `steps` of `{ title, description, example }` — added to **all three** language objects (`en` ~line 63, `hi` ~line 174, `mr` ~line 284). Examples should be concrete and Indian, matching the existing voice ("Example: Lata took 5 leaves in December — ₹200 deducted for the 5th").
- Any new label used elsewhere in the feature added to all three sections of `getLabel` in `frontend/src/contexts/LanguageContext.js`.

Plus: `npm run build` clean in `frontend/` (without `CI=true`, which promotes pre-existing eslint warnings to errors).

## 12. Open questions

| Question | Decision |
|---|---|
| Default paid leaves | **4/month**, configurable |
| Per-day rate basis | `fixed_per_day`, pre-filled from `salary ÷ working_days`, user-editable |
| Unused quota | Lapses monthly; carry-forward deferred to Phase 2 |
| Quota period | Calendar month, decoupled from `salary_day` |
| Do excused days consume quota? | **No.** "Not counting this one" means exactly that |
| Separate `paid_leave` status | Dropped — redundant once a quota exists |
| Half-day quota cost | 0.5 leave, half the day rate |
| Mid-month joiner | Quota pro-rated |
| Deduction >50% of salary | Blocks the payslip, prompts instead |
| Sixth bottom-nav tab | No — `/helpers` with three entry points |
| Shareable statement for the helper | Phase 2, and still the piece I'm least sure earns its cost |
| Multiple households per helper | Phase 3 |

## 13. Sign-off

Reviewer approves by replying "PRD approved". Then:

1. Backend models + CRUD + attendance (days 1–3).
2. Payslip engine + ledger (days 4–6).
3. Frontend hub, calendar, payslip, khata (days 7–12).
4. HomePage strip, localization, About page entry, reminders (days 13–14).
5. QA and owner-account dogfooding before any broader rollout (day 15+).
