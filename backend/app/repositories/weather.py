from __future__ import annotations

from datetime import datetime

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.models import ForecastRun, ForecastValue, WeatherGrid


class WeatherRepository:
    def __init__(self, session: Session):
        self.session = session

    def grids(self) -> list[WeatherGrid]:
        return list(self.session.scalars(select(WeatherGrid)).all())

    def ready_runs(self) -> list[ForecastRun]:
        statement = (
            select(ForecastRun)
            .where(ForecastRun.status == "ready")
            .order_by(ForecastRun.run_time.desc(), ForecastRun.created_at.desc())
        )
        return list(self.session.scalars(statement).all())

    def values_for_run(
        self, run_id: str, grid_id: str, start: datetime, end: datetime
    ) -> list[ForecastValue]:
        """Return values that may be relevant to a requested time window.

        Instantaneous values are selected by ``valid_time``. Accumulations are
        selected by interval overlap so the context service can explicitly
        reject a partial overlap instead of silently treating it as a value for
        the whole requested period.
        """
        statement = (
            select(ForecastValue)
            .where(
                ForecastValue.run_id == run_id,
                ForecastValue.grid_id == grid_id,
                or_(
                    and_(
                        ForecastValue.interval_start == ForecastValue.interval_end,
                        ForecastValue.valid_time >= start,
                        ForecastValue.valid_time <= end,
                    ),
                    and_(
                        ForecastValue.interval_start < end,
                        ForecastValue.interval_end > start,
                    ),
                ),
            )
            .order_by(ForecastValue.valid_time, ForecastValue.target)
        )
        return list(self.session.scalars(statement).all())
