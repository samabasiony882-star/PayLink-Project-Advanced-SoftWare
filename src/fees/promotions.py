from dataclasses import dataclass
from datetime import datetime


@dataclass
class Promotion:

    name: str
    start_date: datetime
    end_date: datetime
    active: bool = True

    def is_active(self, current_time: datetime) -> bool:

        if not self.active:
            return False

        return self.start_date <= current_time <= self.end_date