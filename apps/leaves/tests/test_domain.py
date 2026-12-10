import unittest
from datetime import date

from apps.leaves.domain import (
    ApprovalAction,
    ApprovalStage,
    BalanceEffect,
    DecisionChoice,
    InvalidDateRangeError,
    InvalidTransitionError,
    LeaveKind,
    LeaveStatus,
    NotificationEvent,
    count_requested_days,
    resolve_cancellation,
    resolve_decision,
)


class LeaveDomainDaysTests(unittest.TestCase):
    def test_vacation_counts_weekdays_and_excludes_holidays(self):
        # Lunes 14 a domingo 20 de diciembre de 2026: 5 hábiles, menos 1 festivo = 4.
        days = count_requested_days(
            LeaveKind.VACATION,
            date(2026, 12, 14),
            date(2026, 12, 20),
            holidays={date(2026, 12, 16)},
        )
        self.assertEqual(days, 4)

    def test_vacation_includes_explicitly_scheduled_weekend_shift(self):
        # Sábado 19 y domingo 20 con turno programado el sábado = 1 día.
        days = count_requested_days(
            LeaveKind.VACATION,
            date(2026, 12, 19),
            date(2026, 12, 20),
            scheduled_dates={date(2026, 12, 19)},
        )
        self.assertEqual(days, 1)

    def test_vacation_rejects_weekend_only_without_shift(self):
        with self.assertRaises(InvalidDateRangeError):
            count_requested_days(LeaveKind.VACATION, date(2026, 12, 19), date(2026, 12, 20))

    def test_permit_counts_calendar_days_including_weekends(self):
        days = count_requested_days(LeaveKind.PERMIT, date(2026, 12, 19), date(2026, 12, 20))
        self.assertEqual(days, 2)

    def test_rejects_inverted_dates_and_excessive_range(self):
        with self.assertRaises(InvalidDateRangeError):
            count_requested_days(LeaveKind.VACATION, date(2026, 12, 20), date(2026, 12, 14))
        with self.assertRaises(InvalidDateRangeError):
            count_requested_days(LeaveKind.PERMIT, date(2026, 1, 1), date(2026, 4, 1))


class LeaveWorkflowTransitionTests(unittest.TestCase):
    def test_vacation_approval_chain_and_balance_effects(self):
        manager_step = resolve_decision(
            LeaveStatus.PENDING_MANAGER, DecisionChoice.APPROVE, kind=LeaveKind.VACATION
        )
        self.assertEqual(manager_step.next_status, LeaveStatus.PENDING_DIRECTOR)
        self.assertEqual(manager_step.stage, ApprovalStage.MANAGER)
        self.assertEqual(manager_step.action, ApprovalAction.MANAGER_APPROVED)
        self.assertEqual(manager_step.balance_effect, BalanceEffect.NONE)
        self.assertIsNone(manager_step.notification_event)

        director_step = resolve_decision(
            LeaveStatus.PENDING_DIRECTOR, DecisionChoice.APPROVE, kind=LeaveKind.VACATION
        )
        self.assertEqual(director_step.next_status, LeaveStatus.APPROVED)
        self.assertEqual(director_step.stage, ApprovalStage.DIRECTOR)
        self.assertEqual(director_step.action, ApprovalAction.DIRECTOR_APPROVED)
        self.assertEqual(director_step.balance_effect, BalanceEffect.CONSUME)
        self.assertEqual(director_step.notification_event, NotificationEvent.APPROVED)

    def test_permit_never_mutates_balance_but_notifies_hr_on_approval(self):
        director_step = resolve_decision(
            LeaveStatus.PENDING_DIRECTOR, DecisionChoice.APPROVE, kind=LeaveKind.PERMIT
        )
        self.assertEqual(director_step.balance_effect, BalanceEffect.NONE)
        self.assertEqual(director_step.notification_event, NotificationEvent.APPROVED)

    def test_rejection_releases_vacation_reservation(self):
        for status in (LeaveStatus.PENDING_MANAGER, LeaveStatus.PENDING_DIRECTOR):
            outcome = resolve_decision(status, DecisionChoice.REJECT, kind=LeaveKind.VACATION)
            self.assertEqual(outcome.next_status, LeaveStatus.REJECTED)
            self.assertEqual(outcome.balance_effect, BalanceEffect.RELEASE)
            self.assertIsNone(outcome.notification_event)

    def test_cancellation_releases_pending_and_refunds_approved(self):
        pending_cancel = resolve_cancellation(
            LeaveStatus.PENDING_DIRECTOR,
            kind=LeaveKind.VACATION,
            stage=ApprovalStage.EMPLOYEE,
        )
        self.assertEqual(pending_cancel.balance_effect, BalanceEffect.RELEASE)
        self.assertIsNone(pending_cancel.notification_event)

        approved_cancel = resolve_cancellation(
            LeaveStatus.APPROVED,
            kind=LeaveKind.VACATION,
            stage=ApprovalStage.EMPLOYEE,
        )
        self.assertEqual(approved_cancel.balance_effect, BalanceEffect.REFUND)
        self.assertEqual(approved_cancel.notification_event, NotificationEvent.CANCELLED)

    def test_finalized_states_cannot_transition(self):
        with self.assertRaises(InvalidTransitionError):
            resolve_decision(LeaveStatus.APPROVED, DecisionChoice.REJECT, kind=LeaveKind.VACATION)
        with self.assertRaises(InvalidTransitionError):
            resolve_cancellation(
                LeaveStatus.CANCELLED,
                kind=LeaveKind.VACATION,
                stage=ApprovalStage.HR,
            )
