"""Compile a role's ordered price operators into a review-only pilot."""
from typing import Annotated, Literal

from pydantic import Field

from app.research_lab.planning import Contract, seal
from . import research_intraday_plan


class _PairedScope(Contract):
    anchor: str
    peers: list[str] = Field(min_length=1, max_length=63)
    minimum_coverage: Annotated[float, Field(strict=True, gt=0, le=1)]


class PairedReturns(_PairedScope):
    op: Literal["paired_returns"]
    result_refs: list[str] = Field(min_length=1, max_length=8)


class OrderedPairedReturns(_PairedScope):
    op: Literal["ordered_paired_returns"]
    earlier_refs: list[str] = Field(min_length=1, max_length=8)
    later_refs: list[str] = Field(min_length=1, max_length=8)


class PeerAggregate(Contract):
    op: Literal["peer_aggregate"]
    metric: Literal["median_return_pct", "falling_share"]
    denominator: Literal["valid_pairs"]


Operation = Annotated[PairedReturns | OrderedPairedReturns | PeerAggregate, Field(discriminator="op")]


class PriceRecipe(Contract):
    operations: list[Operation] = Field(min_length=1, max_length=3)


def review_capabilities(partitions):
    if not any(row.get("reading_contract", {}).get("read_operation") == "minute_window"
               for row in partitions):
        return []
    return [dict(kind="admission_preview_only", execution_authorized=False,
                 input="Current approved minute receipt references, with their actual checked scopes.",
                 primary=["paired_returns", "ordered_paired_returns"],
                 optional=["peer_aggregate"],
                 limitations="Descriptive prices only; no causal or prediction claim. "
                             "A return requires distinct start and end closes; ordered comparisons require both windows.")]


def result_refs(recipe):
    first = recipe.operations[0]
    if isinstance(first, PairedReturns):
        return first.result_refs
    if isinstance(first, OrderedPairedReturns):
        return first.earlier_refs + first.later_refs
    return []


def preview(root, *, recipe: PriceRecipe, allowed_result_refs, **scope):
    """Bind only evidence visible to the current review, without loading row values."""
    first, *rest = recipe.operations
    if not isinstance(first, (PairedReturns, OrderedPairedReturns)):
        raise ValueError("operations[0]: a paired return operation must bind the price inputs first")
    selected = set()
    for index, step in enumerate(rest, start=1):
        if not isinstance(step, PeerAggregate) or step.metric in selected:
            raise ValueError(f"operations[{index}]: expected a new aggregate of the preceding valid pairs")
        selected.add(step.metric)
    refs = result_refs(recipe)
    if len(refs) != len(set(refs)) or set(refs) - set(allowed_result_refs):
        raise ValueError("operations[0]: price receipt is not in the current review evidence")
    try:
        params = first.model_dump(include={"anchor", "peers", "minimum_coverage"})
        if isinstance(first, PairedReturns):
            inputs = dict(paired_input=research_intraday_plan.preview(root, **scope, **params,
                                                                     result_refs=first.result_refs))
        else:
            earlier = research_intraday_plan.preview(root, **scope, **params, result_refs=first.earlier_refs)
            later = research_intraday_plan.preview(root, **scope, **params, result_refs=first.later_refs)
            if earlier["day"] != later["day"] or earlier["end_close"] >= later["start_close"]:
                raise ValueError("paired windows must be ordered and non-overlapping within one day")
            inputs = dict(ordered_inputs={"earlier": earlier, "later": later})
    except ValueError as error:
        raise ValueError(f"operations[0]: {error}") from error
    body = dict(recipe=recipe.model_dump(), **inputs, execution_authorized=False)
    return dict(body, preview_hash=seal(body))
