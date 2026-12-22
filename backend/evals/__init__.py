"""Deterministic evaluation scripts for Twiggy Genie.

Why a package: the Layer-1 guardrail runner and its trap table must be importable
as `evals.layer1_guardrails` (a module run) and their case table must be shared
with the pytest suite, so plain scripts would duplicate both.
"""
