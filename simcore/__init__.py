"""sim-core: the shared, pure simulation kernel for Reece's management games (SC-0001).

`simcore` is pure: it never imports `simcore_db`, `simcore_llm`, `simcore_testing` or any
game, never reads the clock, the network or the filesystem, and draws randomness only from
`simcore.kernel.rng.RngFactory`.
"""

__version__ = "0.4.1"
