"""Hiring (plan 2.2; 0.2, 0.4): searches, candidates, offers, per-person monthly state and a pay
policy, with the pure formulas for offers, morale and resignations (0.2), and the phases and
actions that run them (0.4, SC-0015).

Lifted from PT's `ptk/sim/hiring/models.py` and `formulas.py` (PT-M19b) and
`ptk/sim/recruitment/` (PT-M19, SC-2c), behaviour unchanged. The phases and actions read the
game's pay scales, places, markets, standing and intake calendar through the game's
`RecruitingContext` (`simcore.hiring.context`), and its state through `HiringHolder`.
"""
