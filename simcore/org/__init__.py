"""Organisation (plan 2.2; 0.2 and 0.4): units, memberships, hiring plans, org facts per
person, morale nudges and the span, manager-quality and mentoring formulas (0.2, lifted from
PT's `ptk/sim/org/` models and formulas), and the org's machinery (0.4, lifted from PT's
`ptk/sim/firmorg/`): its state changes and general rules (`actions`), the reporting lines and
their terms (`rules`), the nudges' month (`phase`), delegated hiring (`delegates`), seats as
game data with their score and effect (`seats`, `seat_models`), holders acting under
authority (`authority`), pitches (`pitches`) and the quarter's reports and committee
(`reports`). Each game supplies its seats, acts, rules, pitch kinds and hiring through the
interfaces these modules declare.
"""
