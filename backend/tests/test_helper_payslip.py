"""
Household help — payslip computation tests.

Unlike the other suites here, these need no running server and no database:
the payslip engine in models/helpers.py is pure functions over plain dicts.
That is deliberate. This is the only money math in Rasoi, it cannot be
verified by poking the deployed app without first paying someone the wrong
amount, and the full stack does not run on the dev machine.

December 2025 is the fixture month throughout: 31 days, 4 Sundays
(7/14/21/28), so 27 working days with Sundays off.
"""
from datetime import date

from models.helpers import (
    compute_payslip,
    count_leaves,
    due_installment,
    outstanding_balance,
    prorated_quota,
    resolve_per_day_rate,
    suggested_per_day_rate,
    unconfirmed_working_days,
    working_days_in_month,
)

CYCLE = "2025-12"
AFTER = date(2026, 1, 1)      # month closed, so nothing is "still running"

# Lata: ₹6,000, 4 paid leaves, ₹200/day after that, Sundays off.
# The PRD's worked example.
LATA = {
    "monthly_salary": 6000.0,
    "paid_leaves_per_month": 4.0,
    "deduction_mode": "fixed_per_day",
    "deduction_per_day": 200.0,
    "weekly_off": ["sunday"],
    "start_date": "2024-01-01",
    "attendance_confirmed_through": "2025-12-31",
}


def absences(*days, status="absent"):
    return [{"date": f"{CYCLE}-{d:02d}", "status": status} for d in days]


class TestWorkingDays:
    def test_sundays_are_not_working_days(self):
        assert working_days_in_month(CYCLE, ["sunday"]) == 27

    def test_two_weekly_offs(self):
        assert working_days_in_month(CYCLE, ["saturday", "sunday"]) == 23

    def test_no_weekly_off(self):
        assert working_days_in_month(CYCLE, []) == 31

    def test_declared_holiday_removes_a_working_day(self):
        assert working_days_in_month(CYCLE, ["sunday"], {"2025-12-25"}) == 26

    def test_holiday_on_a_sunday_is_not_double_counted(self):
        # 2025-12-28 is a Sunday; it was already excluded.
        assert working_days_in_month(CYCLE, ["sunday"], {"2025-12-28"}) == 27

    def test_joining_mid_month_shortens_the_month(self):
        assert working_days_in_month(CYCLE, ["sunday"], start_date="2025-12-16") == 14

    def test_leaving_mid_month_shortens_the_month(self):
        assert working_days_in_month(CYCLE, ["sunday"], end_date="2025-12-15") == 13


class TestLeaveTally:
    def test_absent_is_one_leave(self):
        assert count_leaves(absences(1, 2), ["sunday"])["leaves_taken"] == 2.0

    def test_half_day_is_half_a_leave(self):
        tally = count_leaves(absences(1, status="half_day"), ["sunday"])
        assert tally["leaves_taken"] == 0.5

    def test_absence_on_a_weekly_off_costs_nothing(self):
        # 2025-12-07 is a Sunday. Marking it absent is meaningless and must
        # never consume quota — the bug that would make every Sunday a leave.
        assert count_leaves(absences(7), ["sunday"])["leaves_taken"] == 0.0

    def test_excused_never_consumes_quota(self):
        tally = count_leaves(absences(1, status="excused"), ["sunday"])
        assert tally["leaves_taken"] == 0.0
        assert tally["excused_count"] == 1.0

    def test_unknown_status_is_ignored(self):
        assert count_leaves(
            [{"date": "2025-12-01", "status": "paid_leave"}], ["sunday"]
        )["leaves_taken"] == 0.0


class TestQuota:
    def test_full_month_gets_the_whole_quota(self):
        assert prorated_quota(CYCLE, 4.0, ["sunday"], start_date="2024-01-01") == 4.0

    def test_joining_on_the_sixteenth_halves_the_quota(self):
        # 14 of 27 working days served -> 4 * 14/27 = 2.07 -> 2.0
        assert prorated_quota(CYCLE, 4.0, ["sunday"], start_date="2025-12-16") == 2.0

    def test_quota_rounds_to_half_leaves(self):
        # Kept commensurable with half-days; never a 2.07-leave allowance.
        quota = prorated_quota(CYCLE, 4.0, ["sunday"], start_date="2025-12-10")
        assert quota * 2 == int(quota * 2)


class TestPerDayRate:
    def test_stored_rate_wins_in_fixed_mode(self):
        assert resolve_per_day_rate(LATA, 27) == 200.0

    def test_pro_rata_derives_from_working_days(self):
        helper = {**LATA, "deduction_mode": "pro_rata", "deduction_per_day": None}
        assert resolve_per_day_rate(helper, 27) == round(6000 / 27, 2)

    def test_missing_rate_falls_back_to_the_suggestion(self):
        helper = {**LATA, "deduction_per_day": None}
        assert resolve_per_day_rate(helper, 27) == suggested_per_day_rate(6000.0, 27)

    def test_zero_working_days_does_not_divide_by_zero(self):
        assert suggested_per_day_rate(6000.0, 0) == 0.0


class TestKhata:
    def test_balance_is_advances_minus_repayments(self):
        rows = [
            {"type": "advance", "amount": 5000.0},
            {"type": "repayment", "amount": 1000.0},
        ]
        assert outstanding_balance(rows) == 4000.0

    def test_salary_and_bonus_rows_do_not_affect_the_loan(self):
        rows = [
            {"type": "advance", "amount": 5000.0},
            {"type": "salary", "amount": 6000.0},
            {"type": "bonus", "amount": 2000.0},
        ]
        assert outstanding_balance(rows) == 5000.0

    def test_balance_never_goes_negative(self):
        rows = [
            {"type": "advance", "amount": 1000.0},
            {"type": "repayment", "amount": 1500.0},
        ]
        assert outstanding_balance(rows) == 0.0

    def test_last_installment_clamps_to_what_is_owed(self):
        # Plan says ₹1,000/month but only ₹300 is left. Collecting the full
        # ₹1,000 would overcharge her by ₹700.
        rows = [
            {"type": "advance", "amount": 5000.0, "installment_amount": 1000.0},
            {"type": "repayment", "amount": 4700.0},
        ]
        assert due_installment(rows) == 300.0

    def test_no_installment_once_repaid(self):
        rows = [
            {"type": "advance", "amount": 5000.0, "installment_amount": 1000.0},
            {"type": "repayment", "amount": 5000.0},
        ]
        assert due_installment(rows) == 0.0

    def test_advance_without_a_plan_collects_nothing_automatically(self):
        rows = [{"type": "advance", "amount": 5000.0}]
        assert due_installment(rows) == 0.0
        assert outstanding_balance(rows) == 5000.0


class TestPayslip:
    def test_clean_month_pays_the_base_salary(self):
        slip = compute_payslip(LATA, CYCLE, [], [], today=AFTER)
        assert slip["net_payable"] == 6000.0
        assert slip["deduction"] == 0.0

    def test_leaves_within_quota_are_free(self):
        slip = compute_payslip(LATA, CYCLE, absences(1, 2, 3, 4), [], today=AFTER)
        assert slip["leaves_taken"] == 4.0
        assert slip["chargeable_leaves"] == 0.0
        assert slip["net_payable"] == 6000.0

    def test_the_fifth_leave_starts_the_deduction(self):
        slip = compute_payslip(LATA, CYCLE, absences(1, 2, 3, 4, 5), [], today=AFTER)
        assert slip["chargeable_leaves"] == 1.0
        assert slip["deduction"] == 200.0
        assert slip["net_payable"] == 5800.0

    def test_prd_worked_example(self):
        """₹6,000 − ₹400 (2 × ₹200) − ₹1,000 loan = ₹4,600."""
        att = absences(1, 2, 3, 4, 5, 8)
        led = [{"type": "advance", "amount": 5000.0, "installment_amount": 1000.0}]
        slip = compute_payslip(LATA, CYCLE, att, led, today=AFTER)
        assert slip["working_days"] == 27
        assert slip["chargeable_leaves"] == 2.0
        assert slip["deduction"] == 400.0
        assert slip["loan_installment"] == 1000.0
        assert slip["net_payable"] == 4600.0

    def test_half_day_past_quota_costs_half_the_rate(self):
        att = absences(1, 2, 3, 4, 5, 8) + absences(9, status="half_day")
        slip = compute_payslip(LATA, CYCLE, att, [], today=AFTER)
        assert slip["chargeable_leaves"] == 2.5
        assert slip["deduction"] == 500.0

    def test_excused_leave_is_not_deducted(self):
        att = absences(1, 2, 3, 4, 5, 8) + absences(9, status="excused")
        slip = compute_payslip(LATA, CYCLE, att, [], today=AFTER)
        assert slip["deduction"] == 400.0        # unchanged by the excused day
        assert slip["excused_count"] == 1.0

    def test_skipping_an_installment_leaves_the_balance_alone(self):
        led = [{"type": "advance", "amount": 5000.0, "installment_amount": 1000.0}]
        slip = compute_payslip(
            LATA, CYCLE, [], led, skip_loan_installment=True, today=AFTER
        )
        assert slip["loan_installment"] == 0.0
        assert slip["outstanding_loan"] == 5000.0
        assert slip["net_payable"] == 6000.0

    def test_bonus_adds_to_the_net(self):
        slip = compute_payslip(LATA, CYCLE, [], [], bonus=1000.0, today=AFTER)
        assert slip["net_payable"] == 7000.0

    def test_bonus_already_posted_to_the_ledger_is_counted_once(self):
        led = [{"type": "bonus", "amount": 2000.0, "cycle": CYCLE}]
        slip = compute_payslip(LATA, CYCLE, [], led, today=AFTER)
        assert slip["bonus"] == 2000.0
        assert slip["net_payable"] == 8000.0

    def test_ledger_rows_from_another_cycle_are_ignored(self):
        led = [{"type": "bonus", "amount": 2000.0, "cycle": "2025-11"}]
        slip = compute_payslip(LATA, CYCLE, [], led, today=AFTER)
        assert slip["bonus"] == 0.0
        assert slip["net_payable"] == 6000.0

    def test_declared_holiday_is_free_and_shortens_the_month(self):
        att = [
            {"date": "2025-12-25", "status": "holiday"},
            {"date": "2025-12-25", "status": "absent"},
        ]
        slip = compute_payslip(LATA, CYCLE, att, [], today=AFTER)
        assert slip["working_days"] == 26
        assert slip["leaves_taken"] == 0.0
        assert slip["net_payable"] == 6000.0


class TestGuards:
    def test_implausible_deduction_is_flagged_for_review(self):
        # 20 absences is a resignation or an agreed unpaid month, not a
        # deduction. The payslip must ask rather than quietly pay ₹2,800.
        att = absences(*[d for d in range(1, 26) if date(2025, 12, d).weekday() != 6][:20])
        slip = compute_payslip(LATA, CYCLE, att, [], today=AFTER)
        assert slip["requires_review"] is True

    def test_normal_deduction_is_not_flagged(self):
        slip = compute_payslip(LATA, CYCLE, absences(1, 2, 3, 4, 5, 8), [], today=AFTER)
        assert slip["requires_review"] is False

    def test_unreviewed_month_asks_for_catch_up(self):
        helper = {**LATA, "attendance_confirmed_through": None}
        slip = compute_payslip(helper, CYCLE, [], [], today=AFTER)
        assert slip["unconfirmed_working_days"] == 27
        assert slip["needs_catch_up"] is True

    def test_a_running_month_is_allowed_to_be_incomplete(self):
        # On Dec 3 only the first two working days are behind us; that is not
        # a neglected month.
        helper = {**LATA, "attendance_confirmed_through": None}
        slip = compute_payslip(helper, CYCLE, [], [], today=date(2025, 12, 3))
        assert slip["needs_catch_up"] is False

    def test_confirmation_clears_the_catch_up_prompt(self):
        assert unconfirmed_working_days(CYCLE, LATA, [], today=AFTER) == 0

    def test_marked_days_count_as_accounted_for(self):
        helper = {**LATA, "attendance_confirmed_through": "2025-12-20"}
        att = absences(22, 23)
        # Working days after the 20th: 22-27 and 29-31 (21st and 28th are
        # Sundays). The 22nd and 23rd carry rows, leaving seven unaccounted.
        # The 25th is among them — a date is only a holiday once the
        # household declares one, and nothing declared it here.
        assert unconfirmed_working_days(CYCLE, helper, att, today=AFTER) == 7

    def test_partial_month_is_flagged_so_salary_can_be_questioned(self):
        helper = {**LATA, "start_date": "2025-12-16"}
        slip = compute_payslip(helper, CYCLE, [], [], today=AFTER)
        assert slip["partial_month"] is True
        assert slip["paid_leaves_quota"] == 2.0
        # Quota is pro-rated; base salary deliberately is not. See PRD §12.
        assert slip["net_payable"] == 6000.0
