"""Fallback is supplied by the approved rule strategy, never invented here."""


class FallbackPolicy:
    def select(self, candidates, fallback):
        if fallback is None:
            return None
        if fallback not in candidates:
            raise ValueError("fallback must be an approved candidate")
        return candidates[candidates.index(fallback)]
