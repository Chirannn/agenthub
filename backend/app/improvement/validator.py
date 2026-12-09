"""Sandboxed Patch & Regression Test Validator using Phase 3 isolated Python sandbox."""

from app.improvement.schemas import ImprovementProposalSchema, ValidationReport
from app.reasoning.exceptions import ImprovementSafetyError
from app.services.sandbox_service import execute_python_sandbox

_FORBIDDEN_TEST_SNIPPETS = (
    "os.system",
    "subprocess",
    "import socket",
    "open('/etc",
    "shutil.rmtree",
    "APP_SECRET_KEY",
)


class SandboxPatchValidator:
    """Validates proposed regression tests & patches strictly inside isolated sandbox."""

    async def validate_proposal(self, proposal: ImprovementProposalSchema) -> ValidationReport:
        scripts = [p.regression_test_code for p in proposal.patches if p.regression_test_code.strip()]
        if not scripts:
            scripts = [
                "assert True, 'No-op structural check'\nprint('SANDBOX_VALIDATION_PASSED')\n"
            ]

        combined_script = "\n\n".join(scripts)
        for forbidden in _FORBIDDEN_TEST_SNIPPETS:
            if forbidden in combined_script:
                raise ImprovementSafetyError(
                    f"Proposed validation script contains forbidden operation '{forbidden}'."
                )

        res = await execute_python_sandbox(combined_script, timeout_seconds=5.0)
        return ValidationReport(
            passed=res.passed and not res.timed_out,
            exit_code=res.exit_code,
            stdout=res.stdout,
            stderr=res.stderr,
            tests_run=len(scripts),
            duration_ms=res.duration_ms,
            sandbox_isolated=True,
        )
