"""Coverage of one model across all pools in a single inventory scan."""
from dataclasses import dataclass, field


@dataclass
class ScanReport:
    scope: str
    status: str = 'incomplete'
    expected: int | None = None
    observed: set[str] = field(default_factory=set)
    limits: set[str] = field(default_factory=set)

    def finish(self):
        if self.limits:
            self.status = ', '.join(sorted(self.limits))
        elif self.observed:
            self.status = 'complete'
        else:
            self.status = 'confirmed empty'

    @property
    def can_count_misses(self):
        return self.scope == 'used' and self.status in ('complete', 'confirmed empty')

    def summary(self):
        count = str(len(self.observed))
        if self.expected is not None:
            count += f'/{self.expected}'
        return f'{self.status} ({count})'
