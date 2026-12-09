"""Controlled Self-Improvement Manager enforcing validation, approval, deployment, and rollback."""

from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.improvement.analyzer import ExecutionDataAnalyzer
from app.improvement.patcher import SafePatchGenerator
from app.improvement.schemas import (
    ApprovalRecordItem,
    CreateProposalRequest,
    ImprovementProposalSchema,
    ProposedPatchItem,
    ValidationReport,
)
from app.improvement.validator import SandboxPatchValidator
from app.models.phase7 import (
    ChangeApproval,
    ChangeValidation,
    ImprovementProposal,
    ProposedCodeChange,
)
from app.reasoning.exceptions import ImprovementSafetyError
from app.services.audit_service import record_audit_event


class SelfImprovementManager:
    """Manages evidence-based improvement proposals, sandbox validation, approvals, deploy, and rollback."""

    def __init__(
        self,
        *,
        analyzer: ExecutionDataAnalyzer | None = None,
        patcher: SafePatchGenerator | None = None,
        validator: SandboxPatchValidator | None = None,
    ) -> None:
        self.analyzer = analyzer or ExecutionDataAnalyzer()
        self.patcher = patcher or SafePatchGenerator()
        self.validator = validator or SandboxPatchValidator()
        self._proposals: dict[str, ImprovementProposalSchema] = {}
        self._deployment_snapshots: dict[str, dict[str, Any]] = {}

    def reset(self) -> None:
        self._proposals.clear()
        self._deployment_snapshots.clear()

    async def analyze_and_propose(
        self,
        *,
        user_id: str | None = None,
        session: AsyncSession | None = None,
    ) -> list[ImprovementProposalSchema]:
        findings = await self.analyzer.detect_problems()
        created: list[ImprovementProposalSchema] = []
        existing_titles = {p.title for p in self._proposals.values() if p.approval_status == "pending"}
        for finding in findings:
            if finding["title"][:200] in existing_titles:
                continue
            proposal = self.patcher.build_proposal_from_finding(finding)
            self._proposals[proposal.change_id] = proposal
            await self._persist_proposal(proposal, user_id=user_id, session=session)
            created.append(proposal)
        return created

    async def create_proposal(
        self,
        request: CreateProposalRequest,
        *,
        user_id: str | None = None,
        session: AsyncSession | None = None,
    ) -> ImprovementProposalSchema:
        patches: list[ProposedPatchItem] = []
        affected: list[str] = []
        if request.affected_file:
            resolved = self.patcher.assert_safe_target_path(request.affected_file)
            affected.append(request.affected_file)
            patches.append(
                ProposedPatchItem(
                    file_path=request.affected_file,
                    change_type="patch",
                    unified_diff=request.unified_diff,
                    original_checksum=self.patcher.checksum_file(resolved),
                    regression_test_code=request.regression_test_code,
                )
            )
        elif request.regression_test_code:
            patches.append(
                ProposedPatchItem(
                    file_path="sandbox_regression_check.py",
                    change_type="regression_test",
                    unified_diff=request.unified_diff,
                    regression_test_code=request.regression_test_code,
                )
            )

        proposal = ImprovementProposalSchema(
            title=request.title,
            category=request.category,
            problem_description=request.problem_description,
            evidence=request.evidence,
            proposed_modification=request.proposed_modification,
            expected_benefit=request.expected_benefit,
            affected_components=affected,
            risk_level=request.risk_level,
            rollback_plan=f"Restore previous state for {', '.join(affected) or 'configuration'}.",
            patches=patches,
        )
        self._proposals[proposal.change_id] = proposal
        await self._persist_proposal(proposal, user_id=user_id, session=session)
        return proposal

    def list_proposals(self) -> list[ImprovementProposalSchema]:
        items = list(self._proposals.values())
        items.sort(key=lambda p: p.created_at, reverse=True)
        return items

    def get_proposal(self, change_id: str) -> ImprovementProposalSchema | None:
        return self._proposals.get(change_id)

    async def validate_proposal(
        self,
        change_id: str,
        *,
        actor_user_id: str | None = None,
        session: AsyncSession | None = None,
    ) -> ImprovementProposalSchema:
        proposal = self._proposals.get(change_id)
        if proposal is None:
            raise ImprovementSafetyError(f"Improvement proposal '{change_id}' not found.")

        for p in proposal.patches:
            if p.file_path != "sandbox_regression_check.py":
                self.patcher.assert_safe_target_path(p.file_path)

        report: ValidationReport = await self.validator.validate_proposal(proposal)
        proposal.validation = report
        proposal.test_status = "passed" if report.passed else "failed"
        proposal.updated_at = datetime.now(timezone.utc).isoformat()

        await self._persist_validation(change_id, report, session=session)
        await record_audit_event(
            session,
            action="improvement.validated",
            resource_type="improvement_proposal",
            resource_id=change_id,
            user_id=self._to_uuid(actor_user_id),
            status="success" if report.passed else "failed",
            details={"passed": report.passed, "tests_run": report.tests_run},
        )
        return proposal

    async def approve_proposal(
        self,
        change_id: str,
        *,
        decided_by_user_id: str | None,
        comment: str | None = None,
        session: AsyncSession | None = None,
    ) -> ImprovementProposalSchema:
        proposal = self._proposals.get(change_id)
        if proposal is None:
            raise ImprovementSafetyError(f"Improvement proposal '{change_id}' not found.")
        if proposal.test_status != "passed":
            raise ImprovementSafetyError(
                "Proposal cannot be approved before passing isolated sandbox validation."
            )

        now_iso = datetime.now(timezone.utc).isoformat()
        proposal.approval_status = "approved"
        proposal.approval = ApprovalRecordItem(
            decision="approved",
            decided_by_user_id=decided_by_user_id,
            comment=comment,
            decided_at=now_iso,
        )
        proposal.updated_at = now_iso

        await self._persist_approval(change_id, proposal.approval, session=session)
        await record_audit_event(
            session,
            action="improvement.approved",
            resource_type="improvement_proposal",
            resource_id=change_id,
            user_id=self._to_uuid(decided_by_user_id),
            details={"comment": comment},
        )
        return proposal

    async def reject_proposal(
        self,
        change_id: str,
        *,
        decided_by_user_id: str | None,
        comment: str | None = None,
        session: AsyncSession | None = None,
    ) -> ImprovementProposalSchema:
        proposal = self._proposals.get(change_id)
        if proposal is None:
            raise ImprovementSafetyError(f"Improvement proposal '{change_id}' not found.")

        now_iso = datetime.now(timezone.utc).isoformat()
        proposal.approval_status = "rejected"
        proposal.approval = ApprovalRecordItem(
            decision="rejected",
            decided_by_user_id=decided_by_user_id,
            comment=comment,
            decided_at=now_iso,
        )
        proposal.updated_at = now_iso

        await self._persist_approval(change_id, proposal.approval, session=session)
        await record_audit_event(
            session,
            action="improvement.rejected",
            resource_type="improvement_proposal",
            resource_id=change_id,
            user_id=self._to_uuid(decided_by_user_id),
            details={"comment": comment},
        )
        return proposal

    async def deploy_change(
        self,
        change_id: str,
        *,
        deployed_by_user_id: str | None,
        comment: str | None = None,
        session: AsyncSession | None = None,
    ) -> ImprovementProposalSchema:
        """Controlled deployment gate: requires passed sandbox validation AND explicit admin approval."""
        proposal = self._proposals.get(change_id)
        if proposal is None:
            raise ImprovementSafetyError(f"Change '{change_id}' not found.")
        if proposal.test_status != "passed":
            raise ImprovementSafetyError("Cannot deploy unvalidated change; sandbox validation must pass first.")
        if proposal.approval_status != "approved":
            raise ImprovementSafetyError("Cannot deploy unapproved change; explicit administrator approval is required.")

        # Record pre-deployment rollback snapshot (never directly overwrite protected files)
        self._deployment_snapshots[change_id] = {
            "previous_deployment_status": proposal.deployment_status,
            "checksums": {p.file_path: p.original_checksum for p in proposal.patches},
            "deployed_by": deployed_by_user_id,
            "deployed_at": datetime.now(timezone.utc).isoformat(),
            "comment": comment,
        }
        proposal.deployment_status = "deployed"
        proposal.updated_at = datetime.now(timezone.utc).isoformat()

        await self._update_deployment_status(change_id, "deployed", session=session)
        await record_audit_event(
            session,
            action="change.deployed",
            resource_type="improvement_proposal",
            resource_id=change_id,
            user_id=self._to_uuid(deployed_by_user_id),
            details={"comment": comment, "affected_components": proposal.affected_components},
        )
        return proposal

    async def rollback_change(
        self,
        change_id: str,
        *,
        rolled_back_by_user_id: str | None,
        comment: str | None = None,
        session: AsyncSession | None = None,
    ) -> ImprovementProposalSchema:
        proposal = self._proposals.get(change_id)
        if proposal is None:
            raise ImprovementSafetyError(f"Change '{change_id}' not found.")
        if proposal.deployment_status != "deployed":
            raise ImprovementSafetyError(f"Change '{change_id}' is not currently deployed.")

        proposal.deployment_status = "rolled_back"
        proposal.updated_at = datetime.now(timezone.utc).isoformat()
        await self._update_deployment_status(change_id, "rolled_back", session=session)
        await record_audit_event(
            session,
            action="change.rolled_back",
            resource_type="improvement_proposal",
            resource_id=change_id,
            user_id=self._to_uuid(rolled_back_by_user_id),
            details={"comment": comment, "snapshot": self._deployment_snapshots.get(change_id, {})},
        )
        return proposal

    @staticmethod
    def _to_uuid(val: str | None) -> UUID | None:
        if not val:
            return None
        try:
            return UUID(str(val))
        except ValueError:
            return None

    async def _persist_proposal(
        self,
        proposal: ImprovementProposalSchema,
        *,
        user_id: str | None,
        session: AsyncSession | None,
    ) -> None:
        if session is None:
            return
        try:
            row = ImprovementProposal(
                change_id=proposal.change_id,
                user_id=self._to_uuid(user_id),
                title=proposal.title,
                category=proposal.category,
                problem_description=proposal.problem_description,
                evidence=proposal.evidence,
                proposed_modification=proposal.proposed_modification,
                expected_benefit=proposal.expected_benefit,
                affected_components=proposal.affected_components,
                risk_level=proposal.risk_level,
                rollback_plan=proposal.rollback_plan,
                test_status=proposal.test_status,
                approval_status=proposal.approval_status,
                deployment_status=proposal.deployment_status,
            )
            session.add(row)
            await session.flush()
            for p in proposal.patches:
                session.add(
                    ProposedCodeChange(
                        proposal_id=row.id,
                        file_path=p.file_path,
                        change_type=p.change_type,
                        unified_diff=p.unified_diff,
                        original_checksum=p.original_checksum,
                        regression_test_code=p.regression_test_code,
                    )
                )
            await session.commit()
        except Exception:
            try:
                await session.rollback()
            except Exception:
                pass

    async def _persist_validation(
        self,
        change_id: str,
        report: ValidationReport,
        *,
        session: AsyncSession | None,
    ) -> None:
        if session is None:
            return
        try:
            row = (
                await session.execute(
                    select(ImprovementProposal).where(ImprovementProposal.change_id == change_id)
                )
            ).scalar_one_or_none()
            if row is None:
                return
            row.test_status = "passed" if report.passed else "failed"
            session.add(
                ChangeValidation(
                    proposal_id=row.id,
                    passed=report.passed,
                    exit_code=report.exit_code,
                    stdout=report.stdout,
                    stderr=report.stderr,
                    tests_run=report.tests_run,
                    duration_ms=report.duration_ms,
                    sandbox_isolated=report.sandbox_isolated,
                )
            )
            await session.commit()
        except Exception:
            try:
                await session.rollback()
            except Exception:
                pass

    async def _persist_approval(
        self,
        change_id: str,
        approval: ApprovalRecordItem,
        *,
        session: AsyncSession | None,
    ) -> None:
        if session is None:
            return
        try:
            row = (
                await session.execute(
                    select(ImprovementProposal).where(ImprovementProposal.change_id == change_id)
                )
            ).scalar_one_or_none()
            if row is None:
                return
            row.approval_status = approval.decision
            session.add(
                ChangeApproval(
                    proposal_id=row.id,
                    decided_by_user_id=self._to_uuid(approval.decided_by_user_id),
                    decision=approval.decision,
                    comment=approval.comment,
                    decided_at=datetime.now(timezone.utc),
                )
            )
            await session.commit()
        except Exception:
            try:
                await session.rollback()
            except Exception:
                pass

    async def _update_deployment_status(
        self,
        change_id: str,
        status_val: str,
        *,
        session: AsyncSession | None,
    ) -> None:
        if session is None:
            return
        try:
            row = (
                await session.execute(
                    select(ImprovementProposal).where(ImprovementProposal.change_id == change_id)
                )
            ).scalar_one_or_none()
            if row is None:
                return
            row.deployment_status = status_val
            await session.commit()
        except Exception:
            try:
                await session.rollback()
            except Exception:
                pass


self_improvement_manager = SelfImprovementManager()
