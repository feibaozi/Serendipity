"""Synthetic resource profile over the shared grouped-window semantics."""
from typing import Annotated
from pydantic import Field
from . import table_program

ColumnName = Annotated[str, Field(pattern=r"^[A-Za-z_][A-Za-z0-9_]{0,47}$")]


class GroupTrailingWindow(table_program.GroupTrailingWindow):
    by: list[ColumnName] = Field(max_length=16, description="Group keys; an empty list uses one group.")
    window: int = Field(ge=1, le=256, description="Number of rows in the trailing window.")
    min_periods: int = Field(ge=1, le=256, description="Minimum non-null values for a result.")


def grouped_trailing_window(table, params):
    from .prototype import synthetic_budget
    return table_program.grouped_trailing_window(table, params, budget=synthetic_budget())
