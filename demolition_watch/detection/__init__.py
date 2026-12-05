"""Detection: turn application evidence into an explained assessment."""

from demolition_watch.detection.engine import assess, candidate_queue
from demolition_watch.detection.signals import classify, text_signals

__all__ = ["assess", "candidate_queue", "classify", "text_signals"]
