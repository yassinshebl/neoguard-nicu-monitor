"""
NeoGuard Sepsis Advisory Control Logic
======================================

Translates the continuous sepsis-risk prediction percentage and
physiological threshold violations into clinical warnings and actions.
"""

import math
from typing import Optional, List, Dict, Any
from backend.neoguard_config import NeoGuardConfig


class SepsisAdvisoryManager:
    """
    Evaluates sepsis prediction results against central configuration thresholds
    to generate clinical advisory alerts and actionable recommendations.
    """

    def __init__(self, config: NeoGuardConfig):
        self._cfg = config

    def get_advisory(
        self,
        score_percentage: Optional[float],
        main_contributors: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        """
        Generates a clinical advisory alert based on the sepsis risk score percentage.

        Args:
            score_percentage: Sepsis prediction percentage (0.0 to 100.0).
            main_contributors: List of physiological features triggering the score.
        """
        contributors = main_contributors or []

        # Handle missing or invalid prediction data
        if (
            score_percentage is None
            or math.isnan(score_percentage)
            or score_percentage < 0.0
        ):
            return {
                "risk_level": "Unknown",
                "percentage": None,
                "severity": "Normal",
                "clinical_recommendation": (
                    "Sepsis assessment data is currently unavailable. "
                    "Ensure vitals are logging correctly."
                ),
                "main_contributors": [],
                "caregiver_action_required": False,
                "requires_immediate_attention": False,
                "advisory_msg": "Sepsis risk assessment unavailable due to missing data.",
            }

        pct = float(score_percentage)

        # Classify risk level using config thresholds
        if pct >= 80.0:
            risk_level = "Critical"
            severity = "Critical"
            rec = (
                "CRITICAL ALERT: High risk of shock or severe organ dysfunction. "
                "Immediate medical intervention required."
            )
            caregiver_action_required = True
            requires_immediate_attention = True
            advisory_msg = "CRITICAL: Sepsis Risk exceeds critical limit!"

        elif pct >= self._cfg.SEPSIS_HIGH_THRESHOLD_PCT:  # default 60.0
            risk_level = "High"
            severity = "High"
            rec = (
                "Urgent clinical review requested. "
                "Assess for early signs of sepsis or pneumonia."
            )
            caregiver_action_required = True
            requires_immediate_attention = False
            advisory_msg = "HIGH: Elevated sepsis risk. Request medical review."

        elif pct >= self._cfg.SEPSIS_MEDIUM_THRESHOLD_PCT:  # default 30.0
            risk_level = "Moderate"
            severity = "Warning"
            rec = (
                "Increase frequency of clinical observations. "
                "Notify bedside nurse."
            )
            caregiver_action_required = False
            requires_immediate_attention = False
            advisory_msg = "WARNING: Moderate sepsis risk. Monitor closely."

        else:
            risk_level = "Low"
            severity = "Normal"
            rec = "Routine nursing care. Keep monitoring patient vitals."
            caregiver_action_required = False
            requires_immediate_attention = False
            advisory_msg = "Stable: Sepsis risk is low."

        return {
            "risk_level": risk_level,
            "percentage": round(pct, 1),
            "severity": severity,
            "clinical_recommendation": rec,
            "main_contributors": contributors,
            "caregiver_action_required": caregiver_action_required,
            "requires_immediate_attention": requires_immediate_attention,
            "advisory_msg": advisory_msg,
        }
