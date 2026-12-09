"""Operational failures cannot become research conclusions or role rejections."""


class PlatformExecutionBlocked(RuntimeError):
    """Keep the original task and receipt for a deterministic platform repair."""

    CODES = frozenset({
        'role_preflight_invalid', 'role_receipt_binding_invalid', 'role_execution_failed',
        'owner_step_binding_invalid', 'owner_application_failed',
    })

    def __init__(self, code):
        if code not in self.CODES:
            raise ValueError('unknown platform execution diagnostic')
        self.code = code
        super().__init__(code)

    def diagnostic(self):
        return dict(category='platform_execution', code=self.code, responsible='platform',
                    resume_when='platform_evidence_valid')


class RoleContractRejected(ValueError):
    """The paid role chose an invalid response shape, evidence or research contract."""

    def __init__(self, message, *, path=(), rule='contract_rule'):
        self.path = list(path)
        self.rule = rule
        super().__init__(message)



def role_receipt_boundary(operation):
    """Only explicit author errors cross a receipt/application boundary as rejections."""
    from functools import wraps

    @wraps(operation)
    def checked(*args, **kwargs):
        from .method_validation import MethodEvidenceError
        try:
            return operation(*args, **kwargs)
        except (PlatformExecutionBlocked, RoleContractRejected, MethodEvidenceError):
            raise
        except Exception as error:
            raise PlatformExecutionBlocked('role_receipt_binding_invalid') from error
    return checked
