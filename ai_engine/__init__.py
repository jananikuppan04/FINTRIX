"""FINTRIX AI Engine package.

Runs inside the existing Python FastAPI backend service and coordinates
multilingual intent extraction, evidence-grounded response generation,
and financial safety validation across English, Telugu, Hindi, and Tamil.
"""

from ai_engine.intent_parser import parse
from ai_engine.response_generator import respond

__all__ = ["parse", "respond"]
