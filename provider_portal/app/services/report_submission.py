from datetime import datetime, timezone
from ..models import ProviderTask, TaskAuditLog, SubmissionReceipt
from ..extensions import db
from ..errors import APIError
from . import clinical_note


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

        # T-0015: Clinical Notes are validated (1..1024 characters) and tied to
        # the CarePlan here, so the web form and the API obey the same rule.
        provider_payload = clinical_note.prepare_report(
            provider_payload, receipt_token, provider_guid)

        # Idempotency: a byte-identical payload already submitted is a no-op.
        payload_hash = SubmissionReceipt.hash_payload(provider_payload)
        existing = SubmissionReceipt.query.filter_by(
            receipt_token=receipt_token, payload_hash=payload_hash
        ).first()
        if existing:
            return task, ReportSubmissionService._resend_unsaved_notes(
                task, existing, provider_payload)  # idempotent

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
        try:
            result = StatusCallbackService.push_status(
                receipt_token, provider_guid, gateway_status,
                report_payload=provider_payload,
            )
        except APIError as e:
            if e.code == 'SCOPE_VIOLATION' and clinical_note.names_a_note(e.details):
                clinical_note.log_outcome(clinical_note.NOT_PERMITTED, receipt_token,
                                          provider_guid, False)
                db.session.commit()
                raise APIError(clinical_note.REPORT_REFUSED, code='SCOPE_VIOLATION',
                               status_code=403) from e
            raise
        # Gateway saves the rest of a report and only lists what it dropped.
        # That is never full success: it is said here and kept on the task.
        rejected = result.get('observations_rejected') if isinstance(result, dict) else None
        rejected = rejected if isinstance(rejected, list) else []
        lost_notes = clinical_note.refused_notes(rejected, provider_payload)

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
        if rejected:
            receipt.status = 'partial'
            others = len(rejected) - len(lost_notes)
            receipt.message = '. '.join(filter(None, [
                receipt_message,
                clinical_note.PARTLY_SAVED if lost_notes else None,
                f'{others} other value(s) in the report were NOT saved'
                if others and lost_notes else None,
                f'Only part of the report was saved: {others} value(s) were NOT saved'
                if others and not lost_notes else None]))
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
        observations = (provider_payload.get('observations')
                        if isinstance(provider_payload, dict) else None) or []
        if not lost_notes and any(isinstance(o, dict) and 'note_header' in o
                                  for o in observations):
            audit.payload_snapshot = {
                **audit.payload_snapshot, 'note_permitted': True,
                'contract_guid': clinical_note._contract_guid(receipt_token, provider_guid)}
        db.session.add(audit)
        # For this response only: (audit row, observation) per note not saved.
        receipt.notes_not_saved = [
            (clinical_note.log_refused(receipt_token, provider_guid, obs, payload_hash), obs)
            for obs in lost_notes]
        db.session.commit()

        return task, receipt

    @staticmethod
    def _resend_unsaved_notes(task, receipt, provider_payload):
        """The same report again. Nothing is sent, unless its Clinical Note was
        refused the first time: that note is tried again, so a repeat can
        neither hide the refusal nor miss an updated contract."""
        left, first_receipt = [], receipt
        for refusal in clinical_note.unsaved_notes(task.receipt_token, task.provider_guid):
            first = refusal.payload_snapshot
            if first.get('payload_hash') != first_receipt.payload_hash:
                continue
            obs = next((o for o in provider_payload['observations']
                        if o.get('transaction_guid') == first.get('transaction_guid')
                        and o.get('recorded_at') in (None, first.get('recorded_at'))), None)
            if obs is None:
                continue
            try:
                saved = clinical_note.resend_refused(
                    refusal, obs.get('value'), obs.get('note_header'))
            except APIError as e:
                if e.code != 'SCOPE_VIOLATION':
                    raise
                left.append((refusal, obs))
            else:
                receipt = saved
        if left:
            receipt = first_receipt
        receipt.notes_not_saved = left
        return receipt
