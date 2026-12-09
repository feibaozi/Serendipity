"""Compatibility wrapper for the legacy clean import path."""

from .domain_wizard import (
    SYSTEM_PROMPT,
    build_domain_wizard_messages,
    extract_yaml_from_response,
    save_domain_config,
)

__all__ = [
    "SYSTEM_PROMPT",
    "build_domain_wizard_messages",
    "extract_yaml_from_response",
    "save_domain_config",
]
