"""prompt-clash: find contradicting instructions inside an AI agent's system prompt."""

from .core import Finding, Report, Statement, analyze, parse_prompt

__version__ = "0.1.0"
__all__ = ["Finding", "Report", "Statement", "analyze", "parse_prompt", "__version__"]
