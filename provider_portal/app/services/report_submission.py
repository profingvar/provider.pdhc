from datetime import datetime, timezone
from ..models import ProviderTask, TaskAuditLog, SubmissionReceipt
from ..extensions import db
from ..errors import APIError


class ReportSubmissionService:

    @staticmethod
    def submit(receipt_token, provider_guid, provider_payload, notes=None,
               receipt_message=None, final=True):
        """Submit a provider report.

        #1112 — the care system is the authority on whether a report is
        accepted. This method therefore pushes upstream FIRST and only
        records/advances the task if the push is accepted:

        - A rejection (e.g. a missing obligatory measurement) raises an
          APIError that reaches the provider instead of being swallowed, and
          the task is NOT marked complete — so a failed report leaves the task
          submittable rather than silently locked with nothing delivered.
        - ``final`` controls the care-plan lifecycle. A final report closes the
          task (and, upstream, completes the ServiceRequest); an interim report
          (``final=False``) is sent as ``in-progress`` — the gateway stores its
          observations without demanding every obligatory concept — and the
          task stays open so the provider can report again on the same plan.
        """
        task = ProviderTask.query.filter_by(
            receipt_token=receipt_token, provider_guid=provider_guid
        ).first()
        if not task:
            raise APIError('Task not found', code='TASK_NOT_FOUND', status_code=404)

        # Idempotency: a byte-identical payload already submitted is a no-op.
        payload_hash = SubmissionReceipt.hash_payload(provider_payload)
        existing = SubmissionReceipt.query.filter_by(
            receipt_token=receipt_token, payload_hash=payload_hash
        ).first()
        if existing:
            return task, existing  # idempotent

        if task.status == 'completed':
            raise APIError(
                'Task already completed',
                code='CONFLICT',
                status_code=409,
            )

        if task.status not in ('dispatched', 'acknowledged', 'in_progress'):
            raise APIError(
                f'Cannot submit report for task in status: {task.status}',
                code='CONFLICT',
                status_code=409,
            )

        # ── Push upstream FIRST ──────────────────────────────────────────
        # push_status raises an APIError if the care system rejects the report
        # (and that propagates to the caller, who surfaces it to the provider);
        # it returns normally when the report is accepted or when the task is
        # purely local (no upstream request to push to).
        gateway_status = 'completed' if final else 'in-progress'
        from .status_callback import StatusCallbackService
        StatusCallbackService.push_status(
            receipt_token, provider_guid, gateway_status,
            report_payload=provider_payload,
        )

        # ── Accepted — now record it locally ─────────────────────────────
        if final:
            task.status = 'completed'
            task.completed_at = datetime.now(timezone.utc)
        else:
            task.status = 'in_progress'

        receipt = SubmissionReceipt(
            receipt_token=receipt_token,
            provider_guid=provider_guid,
            status='submitted' if final else 'interim',
            message=receipt_message or (
                'Report submitted successfully' if final
                else 'Interim report submitted'),
            payload_hash=payload_hash,
        )
        db.session.add(receipt)

        audit = TaskAuditLog(
            receipt_token=receipt_token,
            provider_guid=provider_guid,
            action='report' if final else 'interim_report',
            payload_snapshot={
                'provider_payload_hash': payload_hash,
                'notes': notes,
                'final': final,
            },
        )
        db.session.add(audit)
        db.session.commit()

        return task, receipt
