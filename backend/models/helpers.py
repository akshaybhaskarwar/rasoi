"""
Household help models for Rasoi-Sync — attendance, salary and khata.

See docs/PRDs/02-household-help.md for the approved policy. Three ideas drive
the whole schema:

1. **Attendance is stored sparsely.** Only exceptions get a row. No row on a
   working day means she came. A household with normal attendance writes two
   or three rows a month instead of thirty, which is the only reason the daily
   upkeep is cheap enough to actually happen.

2. **Money rows are append-only.** `helper_ledger` is never updated or
   deleted; the outstanding loan balance is always recomputed from the rows.
   Same reasoning as models/prices.py — a mutable balance field drifts, and
   the drift is invisible and permanent.

3. **Payslips freeze their own inputs.** Every number that fed the
   computation is copied onto the payslip at payment time, so raising her
   salary in March cannot rewrite what December says it paid.
"""
from pydantic import BaseModel, Field, ConfigDict
from typing import List, Optional, Dict, Any
from datetime import datetime, timezone, date
from calendar import monthrange
import uuid


# ============ CONSTANTS ============

# Attendance statuses. An earlier draft also had `paid_leave`; it was dropped
# because the quota is what decides whether an absence is paid, which made the
# status redundant and let the two disagree.
#
#   absent    1.0 leave  — deducted once the quota is spent
#   half_day  0.5 leave  — half the day rate once the quota is spent
#   excused   0 leaves   — never deducted, never consumes quota
#   holiday   not a working day at all
ATTENDANCE_STATUSES = {"absent", "half_day", "excused", "holiday"}

# How much quota each status consumes. `excused` is deliberately 0: "don't
# count this one" has to mean exactly that, or users stop marking absences and
# the record rots.
LEAVE_WEIGHTS = {"absent": 1.0, "half_day": 0.5, "excused": 0.0, "holiday": 0.0}

DEDUCTION_MODES = {"fixed_per_day", "pro_rata"}

LEDGER_TYPES = {"salary", "advance", "repayment", "bonus", "reimbursement"}

# Entries that move money TO the helper outside of salary, and the ones that
# come back. Outstanding loan = advances − repayments.
LEDGER_SIGNS = {"advance": +1, "repayment": -1}

PAYMENT_METHODS = {"cash", "upi", "other"}

WEEKDAY_NAMES = [
    "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"
]

# Beyond this share of base salary a deduction stops being a deduction.
# Twenty absences is a resignation or an agreed unpaid month, and quietly
# computing a ₹1,400 net is wrong in a way nobody notices. The payslip is
# flagged for review instead of finalised.
DEDUCTION_REVIEW_THRESHOLD = 0.50

# A payslip computed over a month nobody confirmed is a guess. Past this many
# unconfirmed working days the UI shows the catch-up strip instead of a net
# figure. See `attendance_confirmed_through` on Helper.
MAX_UNCONFIRMED_WORKING_DAYS = 5


# ============ MODELS ============

class Helper(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    household_id: str
    name: str
    name_local: Optional[str] = None       # as written in Devanagari, if given
    duties: List[str] = []                 # cook | cleaning | driver | nanny | other
    photo_url: Optional[str] = None
    phone: Optional[str] = None

    monthly_salary: float
    salary_day: int = 1                    # day of month the salary is handed over

    # Leave policy. The default of 4 paid leaves is the household norm this
    # feature was built around; past it, deduction starts.
    paid_leaves_per_month: float = 4.0
    deduction_mode: str = "fixed_per_day"  # fixed_per_day | pro_rata
    # ₹ per chargeable leave day. Left None until set; callers fall back to
    # suggested_per_day_rate(). Households negotiate this figure up front
    # ("₹6,000, 4 chuttis, then ₹200 a day") rather than deriving it, so the
    # stored number is theirs and the app never silently picks a divisor.
    deduction_per_day: Optional[float] = None
    carry_forward_leaves: bool = False     # unused quota lapses at month end

    weekly_off: List[str] = ["sunday"]     # never working days, never consume quota

    start_date: Optional[str] = None       # YYYY-MM-DD — drives quota pro-ration
    end_date: Optional[str] = None         # YYYY-MM-DD — set when she stops
    active: bool = True

    # Last date the household has actually accounted for. Advanced when days
    # are marked or when the catch-up strip is cleared with "all present".
    #
    # The sparse model cannot otherwise tell "she came" from "nobody looked":
    # both are the absence of a row. Without this field the payslip has no way
    # to know it is computing over a month that was never reviewed, which is
    # the feature's most likely silent failure.
    attendance_confirmed_through: Optional[str] = None  # YYYY-MM-DD

    created_by: Optional[str] = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class HelperCreate(BaseModel):
    """Add-help form. Only three fields are required; the rest have defaults
    the optional second step can override."""
    name: str
    duties: List[str] = []
    monthly_salary: float
    name_local: Optional[str] = None
    phone: Optional[str] = None
    salary_day: int = 1
    paid_leaves_per_month: float = 4.0
    deduction_mode: str = "fixed_per_day"
    deduction_per_day: Optional[float] = None
    weekly_off: List[str] = ["sunday"]
    start_date: Optional[str] = None


class HelperUpdate(BaseModel):
    """PATCH body — every field optional, only what's sent is written."""
    name: Optional[str] = None
    name_local: Optional[str] = None
    duties: Optional[List[str]] = None
    photo_url: Optional[str] = None
    phone: Optional[str] = None
    monthly_salary: Optional[float] = None
    salary_day: Optional[int] = None
    paid_leaves_per_month: Optional[float] = None
    deduction_mode: Optional[str] = None
    deduction_per_day: Optional[float] = None
    carry_forward_leaves: Optional[bool] = None
    weekly_off: Optional[List[str]] = None
    end_date: Optional[str] = None
    active: Optional[bool] = None


class HelperAttendance(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    household_id: str
    helper_id: str
    date: str                              # YYYY-MM-DD
    status: str                            # see ATTENDANCE_STATUSES
    note: Optional[str] = None
    # Who recorded it. Shown on the date in the calendar, because in a joint
    # household "I thought you marked it" is a real monthly event.
    marked_by: Optional[str] = None
    marked_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class AttendanceMark(BaseModel):
    """Upsert body for one date."""
    date: str
    status: str
    note: Optional[str] = None


class AttendanceBulkMark(BaseModel):
    """Catch-up marking. `confirm_through` clears the remaining days in the
    range as present by advancing attendance_confirmed_through, without
    writing a row for each of them."""
    marks: List[AttendanceMark] = []
    confirm_through: Optional[str] = None  # YYYY-MM-DD


class HelperLedgerEntry(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    household_id: str
    helper_id: str
    type: str                              # see LEDGER_TYPES
    amount: float
    cycle: Optional[str] = None            # YYYY-MM, for salary/bonus rows
    date: str = Field(default_factory=lambda: date.today().isoformat())
    method: Optional[str] = None           # cash | upi | other
    note: Optional[str] = None             # "daughter's school fees"
    # Repayment plan, on `advance` rows only: "₹1,000/month × 5". The payslip
    # reads installment_amount to pre-fill the month's deduction; the count is
    # for display, since the real stopping condition is the balance hitting 0.
    installment_amount: Optional[float] = None
    installment_count: Optional[int] = None
    recorded_by: Optional[str] = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class LedgerEntryCreate(BaseModel):
    type: str
    amount: float
    date: Optional[str] = None
    method: Optional[str] = None
    note: Optional[str] = None
    installment_amount: Optional[float] = None
    installment_count: Optional[int] = None


class HelperPayslip(BaseModel):
    """A month's pay, with every input frozen onto it.

    The snapshot is the point: `base_salary`, `per_day_rate` and
    `paid_leaves_quota` are copied here rather than read from the helper, so
    changing her salary or leave policy later cannot rewrite a month that was
    already paid.
    """
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    household_id: str
    helper_id: str
    cycle: str                             # YYYY-MM

    base_salary: float
    working_days: int
    leaves_taken: float
    paid_leaves_quota: float
    excused_count: float
    chargeable_leaves: float
    per_day_rate: float
    deduction: float
    loan_installment: float = 0.0
    bonus: float = 0.0
    reimbursements: float = 0.0
    net_payable: float

    status: str = "draft"                  # draft | paid
    paid_at: Optional[datetime] = None
    paid_via: Optional[str] = None
    paid_by: Optional[str] = None
    # Set when the household overrode the computed net. Kept with the
    # computed figure so the override is visible rather than silent.
    override_note: Optional[str] = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class PayslipPayRequest(BaseModel):
    method: str = "cash"
    # Omit to pay the computed net. Sending a different figure records an
    # override rather than quietly changing the computation.
    amount: Optional[float] = None
    # The household can skip a loan installment for one month; the balance
    # carries forward untouched.
    skip_loan_installment: bool = False
    bonus: float = 0.0
    override_note: Optional[str] = None


# ============ HELPERS ============

def month_dates(cycle: str) -> List[date]:
    """Every calendar date in a YYYY-MM cycle."""
    year, month = (int(p) for p in cycle.split("-")[:2])
    days = monthrange(year, month)[1]
    return [date(year, month, d) for d in range(1, days + 1)]


def _parse_iso(value: Optional[str]) -> Optional[date]:
    if not value:
        return None
    try:
        return date.fromisoformat(value[:10])
    except (TypeError, ValueError):
        return None


def is_working_day(day: date, weekly_off: List[str], holidays: set) -> bool:
    """A day she is expected to come.

    Weekly offs and declared holidays are not working days, so neither can
    consume leave quota — a Sunday must never read as an absence.
    """
    if day.isoformat() in holidays:
        return False
    return WEEKDAY_NAMES[day.weekday()] not in {w.lower() for w in (weekly_off or [])}


def working_days_in_month(
    cycle: str,
    weekly_off: List[str],
    holidays: Optional[set] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
) -> int:
    """Working days in a cycle, bounded by her joining and leaving dates.

    A helper who joined on the 16th has no working days before the 16th, so
    those cannot be counted against her.
    """
    holidays = holidays or set()
    joined = _parse_iso(start_date)
    left = _parse_iso(end_date)
    count = 0
    for day in month_dates(cycle):
        if joined and day < joined:
            continue
        if left and day > left:
            continue
        if is_working_day(day, weekly_off, holidays):
            count += 1
    return count


def holiday_dates(attendance_rows: List[Dict[str, Any]]) -> set:
    """Dates the household declared a holiday, from the attendance rows."""
    return {
        r.get("date") for r in attendance_rows
        if r.get("status") == "holiday" and r.get("date")
    }


def prorated_quota(
    cycle: str,
    quota: float,
    weekly_off: List[str],
    holidays: Optional[set] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
) -> float:
    """Leave quota scaled to the part of the month she actually worked.

    Joining on the 16th earns roughly half the allowance, not all of it.
    Rounded to the nearest half-leave so it stays commensurable with
    half-days. A full month returns the quota unchanged.
    """
    full = working_days_in_month(cycle, weekly_off, holidays)
    if full <= 0:
        return 0.0
    served = working_days_in_month(
        cycle, weekly_off, holidays, start_date=start_date, end_date=end_date
    )
    if served >= full:
        return float(quota)
    return round(quota * served / full * 2) / 2


def count_leaves(
    attendance_rows: List[Dict[str, Any]],
    weekly_off: List[str],
    holidays: Optional[set] = None,
) -> Dict[str, float]:
    """Tally leave from the exception rows.

    Rows falling on a non-working day are ignored outright: marking a Sunday
    absent is meaningless and must not cost anything.
    """
    holidays = holidays or set()
    taken = 0.0
    excused = 0.0
    for row in attendance_rows:
        day = _parse_iso(row.get("date"))
        status = row.get("status")
        if day is None or status not in ATTENDANCE_STATUSES:
            continue
        if not is_working_day(day, weekly_off, holidays):
            continue
        if status == "excused":
            excused += 1.0
        else:
            taken += LEAVE_WEIGHTS.get(status, 0.0)
    return {"leaves_taken": taken, "excused_count": excused}


def suggested_per_day_rate(monthly_salary: float, working_days: int) -> float:
    """What to pre-fill the deduction field with.

    A suggestion only. ₹6,000 over 30 days is ₹200, over working days ₹231 —
    both defensible, 15% apart, which is exactly why the app must not pick one
    on the household's behalf.
    """
    if working_days <= 0:
        return 0.0
    return round(monthly_salary / working_days, 2)


def resolve_per_day_rate(helper: Dict[str, Any], working_days: int) -> float:
    """The rate this helper's deductions are actually charged at."""
    salary = float(helper.get("monthly_salary") or 0)
    if helper.get("deduction_mode") == "pro_rata":
        return suggested_per_day_rate(salary, working_days)
    stored = helper.get("deduction_per_day")
    if stored is None:
        return suggested_per_day_rate(salary, working_days)
    try:
        return float(stored)
    except (TypeError, ValueError):
        return suggested_per_day_rate(salary, working_days)


def outstanding_balance(ledger_rows: List[Dict[str, Any]]) -> float:
    """Loan still owed: advances minus repayments, always recomputed.

    Never stored. A mutable balance field drifts the moment any write path
    forgets to update it, and the error is permanent and invisible.
    """
    total = 0.0
    for row in ledger_rows:
        sign = LEDGER_SIGNS.get(row.get("type"))
        if not sign:
            continue
        try:
            total += sign * float(row.get("amount") or 0)
        except (TypeError, ValueError):
            continue
    return round(max(0.0, total), 2)


def due_installment(ledger_rows: List[Dict[str, Any]]) -> float:
    """This month's loan repayment, capped by what is still owed.

    Sums the agreed installment across advances that are still outstanding,
    then clamps to the balance so the last installment collects the remainder
    and not a rupee more.
    """
    balance = outstanding_balance(ledger_rows)
    if balance <= 0:
        return 0.0
    planned = 0.0
    for row in ledger_rows:
        if row.get("type") != "advance":
            continue
        try:
            planned += float(row.get("installment_amount") or 0)
        except (TypeError, ValueError):
            continue
    return round(min(planned, balance), 2) if planned > 0 else 0.0


def unconfirmed_working_days(
    cycle: str,
    helper: Dict[str, Any],
    attendance_rows: List[Dict[str, Any]],
    holidays: Optional[set] = None,
    today: Optional[date] = None,
) -> int:
    """Working days in the cycle that nobody has accounted for.

    A day counts as accounted for if it carries an exception row or falls on
    or before `attendance_confirmed_through`. Future days are not counted —
    the month is allowed to be incomplete while it is still running.
    """
    holidays = holidays or set()
    today = today or date.today()
    confirmed = _parse_iso(helper.get("attendance_confirmed_through"))
    marked = {r.get("date") for r in attendance_rows if r.get("date")}
    joined = _parse_iso(helper.get("start_date"))
    left = _parse_iso(helper.get("end_date"))

    count = 0
    for day in month_dates(cycle):
        if day > today:
            continue
        if joined and day < joined:
            continue
        if left and day > left:
            continue
        if not is_working_day(day, helper.get("weekly_off") or [], holidays):
            continue
        if confirmed and day <= confirmed:
            continue
        if day.isoformat() in marked:
            continue
        count += 1
    return count


def compute_payslip(
    helper: Dict[str, Any],
    cycle: str,
    attendance_rows: List[Dict[str, Any]],
    ledger_rows: List[Dict[str, Any]],
    *,
    skip_loan_installment: bool = False,
    bonus: float = 0.0,
    today: Optional[date] = None,
) -> Dict[str, Any]:
    """Derive a draft payslip for one cycle.

    Returns the frozen-snapshot fields plus the flags the UI needs to decide
    whether it may show a net figure at all. Nothing here is written; the
    caller persists the snapshot only when the household marks it paid.
    """
    weekly_off = helper.get("weekly_off") or []
    holidays = holiday_dates(attendance_rows)

    working_days = working_days_in_month(
        cycle,
        weekly_off,
        holidays,
        start_date=helper.get("start_date"),
        end_date=helper.get("end_date"),
    )

    quota = prorated_quota(
        cycle,
        float(helper.get("paid_leaves_per_month") or 0),
        weekly_off,
        holidays,
        start_date=helper.get("start_date"),
        end_date=helper.get("end_date"),
    )

    tally = count_leaves(attendance_rows, weekly_off, holidays)
    leaves_taken = tally["leaves_taken"]
    chargeable = max(0.0, leaves_taken - quota)

    rate = resolve_per_day_rate(helper, working_days)
    deduction = round(chargeable * rate, 2)

    installment = 0.0 if skip_loan_installment else due_installment(ledger_rows)

    # Bonuses and reimbursements already posted to the ledger for this cycle,
    # plus anything passed in for this payment.
    posted_bonus = 0.0
    reimbursements = 0.0
    for row in ledger_rows:
        if row.get("cycle") != cycle:
            continue
        try:
            amount = float(row.get("amount") or 0)
        except (TypeError, ValueError):
            continue
        if row.get("type") == "bonus":
            posted_bonus += amount
        elif row.get("type") == "reimbursement":
            reimbursements += amount

    base = float(helper.get("monthly_salary") or 0)
    total_bonus = round(posted_bonus + float(bonus or 0), 2)
    net = round(base - deduction - installment + total_bonus + reimbursements, 2)

    full_working_days = working_days_in_month(cycle, weekly_off, holidays)
    unconfirmed = unconfirmed_working_days(
        cycle, helper, attendance_rows, holidays, today=today
    )

    return {
        "cycle": cycle,
        "base_salary": base,
        "working_days": working_days,
        "leaves_taken": leaves_taken,
        "paid_leaves_quota": quota,
        "excused_count": tally["excused_count"],
        "chargeable_leaves": chargeable,
        "per_day_rate": rate,
        "deduction": deduction,
        "loan_installment": installment,
        "bonus": total_bonus,
        "reimbursements": round(reimbursements, 2),
        "net_payable": net,
        # --- flags, not persisted on the snapshot ---
        # Deduction is implausibly large: show the arithmetic and ask, don't
        # finalise.
        "requires_review": bool(base > 0 and deduction > base * DEDUCTION_REVIEW_THRESHOLD),
        # The month was never reviewed; the UI shows catch-up instead of a net.
        "unconfirmed_working_days": unconfirmed,
        "needs_catch_up": unconfirmed > MAX_UNCONFIRMED_WORKING_DAYS,
        # She joined or left mid-cycle, so the base salary covers only part of
        # the month. Quota is pro-rated; the salary deliberately is not.
        "partial_month": working_days < full_working_days,
        "outstanding_loan": outstanding_balance(ledger_rows),
    }
