"""Custom exception hierarchy for strict CONTRACT.md validation errors."""

from __future__ import annotations

from typing import Optional


class ContractValidationError(ValueError):
    """
    Raised when a JSON payload or CSV file violates elevator-contract.schema.json
    or structural CSV formatting requirements in CONTRACT.md.

    Input:
        message (str): Human-readable description of the schema/format violation.
        field_path (Optional[str]): Optional JSON path or CSV row reference.
    Output:
        ContractValidationError: Exception instance with structured context.
    """

    def __init__(
        self,
        message: str,
        field_path: Optional[str] = None,
    ) -> None:
        """
        Initialize a ContractValidationError with an optional field path.

        Input:
            message (str): Human-readable error message.
            field_path (Optional[str]): Path to the invalid field or CSV line.
        Output:
            None.
        """
        self.field_path: Optional[str] = field_path
        full_message = f"[{field_path}] {message}" if field_path else message
        super().__init__(full_message)


class SemanticRuleError(ContractValidationError):
    """
    Raised when a schema-valid payload violates one of the 8 semantic rules
    defined in CONTRACT.md Section 13.

    Input:
        message (str): Human-readable description of the semantic violation.
        rule_number (int): Section 13 rule number (1 through 8).
        field_path (Optional[str]): Optional JSON path or CSV row reference.
    Output:
        SemanticRuleError: Exception instance tagging the violated Section-13 rule.
    """

    def __init__(
        self,
        message: str,
        rule_number: int,
        field_path: Optional[str] = None,
    ) -> None:
        """
        Initialize a SemanticRuleError citing the exact Section-13 rule number.

        Input:
            message (str): Description of the semantic violation.
            rule_number (int): Section-13 rule number (1-8).
            field_path (Optional[str]): Optional field or row path.
        Output:
            None.
        """
        self.rule_number: int = rule_number
        prefix = f"Section 13 Rule #{rule_number}: {message}"
        super().__init__(message=prefix, field_path=field_path)
