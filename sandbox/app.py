"""Sandbox app — funcoes simples para o agente exercitar."""

from __future__ import annotations


def greet(name: str) -> str:
    name = (name or "").strip() or "world"
    return f"hello, {name}"


def word_count(text: str) -> int:
    return len([w for w in (text or "").split() if w])


def mean(nums: list[float]) -> float:
    if not nums:
        raise ValueError("empty")
    return sum(nums) / len(nums)
