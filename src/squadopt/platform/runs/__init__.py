"""Run identity and provenance (ADR 0011, decision 3).

`component_handoff` reads the Phase C run manifest and CSV files, verifies their byte digests
and passes their contents to the evaluation contract. ADR 0011 also places the stage journal
in this unit as the platform split continues.
"""
