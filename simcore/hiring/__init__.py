"""Hiring (plan 2.2; 0.2): searches, candidates, offers, per-person monthly state and a pay
policy, with the pure formulas for offers, morale and resignations.

Lifted from PT's `ptk/sim/hiring/models.py` and `formulas.py` (PT-M19b), behaviour unchanged.
The phases that run searches, payroll and departures stay each game's for 0.2: they read the
game's pay scales, channels and markets (docs/adoption.md, "Cut to 0.3").
"""
