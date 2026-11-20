
"""Adapter for reusing Person 2's underwriting engine and retriever."""

import os
import sys
from contextlib import contextmanager
from pathlib import Path
from threading import RLock


PERSON2_ROOT = Path(
    r"C:\Users\naash\Downloads\inadev_internship_KT_package"
    r"\inadev_internship_KT_package\07_agentic_AI_underwriting_platform"
    r"\underwriting_platform"
)

_lock = RLock()
_engine = None
_retriever = None


@contextmanager
def _person2_environment():
    """Run Person 2 code from its original project directory."""
    if not PERSON2_ROOT.is_dir():
        raise FileNotFoundError(
            f"Person 2 project folder not found: {PERSON2_ROOT}"
        )

    original_directory = Path.cwd()

    with _lock:
        try:
            os.chdir(PERSON2_ROOT)

            project_path = str(PERSON2_ROOT)
            if project_path not in sys.path:
                sys.path.insert(0, project_path)

            yield
        finally:
            os.chdir(original_directory)


def get_underwriting_engine():
    """Load and cache Person 2's combined risk/compliance engine."""
    global _engine

    with _person2_environment():
        if _engine is None:
            from src.underwriting_engine import UnderwritingEngine

            _engine = UnderwritingEngine()

    return _engine


def get_semantic_retriever():
    """Load and cache Person 2's semantic policy retriever."""
    global _retriever

    with _person2_environment():
        if _retriever is None:
            from src.semantic_retrieval import SemanticRetriever

            _retriever = SemanticRetriever()

    return _retriever


def run_underwriting_assessment(applicant: dict):
    """Execute Person 2's risk and compliance assessment."""
    with _person2_environment():
        engine = get_underwriting_engine()
        return engine.assess(applicant)


def retrieve_policy_evidence(query: str, top_k: int = 5):
    """Retrieve policy passages using Person 2's semantic retriever."""
    with _person2_environment():
        retriever = get_semantic_retriever()
        return retriever.retrieve(query, top_k=top_k)
