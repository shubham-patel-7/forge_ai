"""LLM orchestration only (ADR 0008). Built in M8.

Nothing outside this package may import it, and it is the only package allowed to
import an LLM client. The rest of the app must work with it switched off (rule 2).
"""
