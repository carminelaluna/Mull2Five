"""Un periodo, con la stessa regola per manifestazioni e circuiti."""
from __future__ import annotations

from datetime import date

from fastapi import HTTPException


def check_period(starts_on: date | None, ends_on: date | None) -> None:
    """Un periodo che finisce prima di cominciare non ha una lettura legittima:
    qui si blocca, non si avvisa."""
    if starts_on and ends_on and ends_on < starts_on:
        raise HTTPException(status_code=422, detail="La data di fine è prima di quella di inizio")
