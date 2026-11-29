"""Schedule importers (CSV and MS Project XML) with validation & cycle checks."""

from __future__ import annotations

import csv
import io
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import IO, Any

import networkx as nx
from django.db import transaction

from .models import Activity, Dependency, Project, WBSNode

UNIT_ALIASES = {
    "m": "m",
    "mtr": "m",
    "mtrs": "m",
    "meter": "m",
    "meters": "m",
    "rm": "m",
    "m3": "m3",
    "cum": "m3",
    "cbm": "m3",
    "cubic meter": "m3",
    "cubic meters": "m3",
    "nos": "nos",
    "no": "nos",
    "nos.": "nos",
    "unit": "nos",
    "units": "nos",
    "joints": "nos",
    "joint": "nos",
    "ls": "nos",
}

VALID_WORK_TYPES = {choice for choice, _ in Activity.WorkType.choices}


class ScheduleImportError(ValueError):
    """Raised when schedule or dependency input fails validation."""


@dataclass
class ImportResult:
    wbs_created: int = 0
    activities_created: int = 0
    activities_updated: int = 0
    dependencies_created: int = 0


def normalise_unit(raw_unit: str) -> str:
    cleaned = (raw_unit or "").strip().lower()
    if cleaned in UNIT_ALIASES:
        return UNIT_ALIASES[cleaned]
    if not cleaned:
        raise ScheduleImportError("Activity unit cannot be empty.")
    return cleaned[:10]


def _parse_date(raw: str, field_name: str) -> date:
    try:
        return date.fromisoformat(raw.strip()[:10])
    except (ValueError, AttributeError) as exc:
        raise ScheduleImportError(f"Invalid date for {field_name}: {raw!r}") from exc


def _parse_decimal(raw: Any, field_name: str) -> Decimal:
    try:
        val = Decimal(str(raw).strip())
    except (InvalidOperation, ValueError) as exc:
        raise ScheduleImportError(f"Invalid decimal for {field_name}: {raw!r}") from exc
    if val <= 0:
        raise ScheduleImportError(f"{field_name} must be > 0 (got {val}).")
    return val


def _parse_optional_int(raw: Any) -> int | None:
    if raw is None or str(raw).strip() == "":
        return None
    try:
        val = int(float(str(raw).strip()))
    except ValueError as exc:
        raise ScheduleImportError(f"Invalid integer chainage: {raw!r}") from exc
    if val < 0:
        raise ScheduleImportError(f"Chainage cannot be negative: {val}")
    return val


def _read_text_stream(file_obj: IO[Any] | str) -> str:
    if isinstance(file_obj, str):
        return file_obj
    raw = file_obj.read()
    if isinstance(raw, bytes):
        return raw.decode("utf-8-sig")
    return raw


def validate_dependency_dag(edges: list[tuple[str, str, int]]) -> None:
    """Validate that dependency edges form a DAG using networkx."""
    graph = nx.DiGraph()
    for pred, succ, lag in edges:
        if pred == succ:
            raise ScheduleImportError(f"Self-dependency detected on activity {pred}.")
        graph.add_edge(pred, succ, lag_days=lag)

    if not nx.is_directed_acyclic_graph(graph):
        cycle = nx.find_cycle(graph)
        cycle_str = " -> ".join(f"{u}->{v}" for u, v in cycle)
        raise ScheduleImportError(f"Dependency cycle detected: {cycle_str}")


@transaction.atomic
def import_schedule_csv(
    project: Project,
    schedule_file: IO[Any] | str,
    deps_file: IO[Any] | str | None = None,
    replace_existing: bool = False,
) -> ImportResult:
    """Import WBS nodes, activities, and optional FS dependencies from CSV."""
    text = _read_text_stream(schedule_file)
    reader = csv.DictReader(io.StringIO(text))
    required_cols = {
        "wbs_code",
        "wbs_name",
        "code",
        "name",
        "work_type",
        "unit",
        "planned_qty",
        "planned_start",
        "planned_finish",
    }
    if not reader.fieldnames or not required_cols.issubset(set(reader.fieldnames)):
        missing = sorted(required_cols - set(reader.fieldnames or []))
        raise ScheduleImportError(f"Missing required CSV columns: {', '.join(missing)}")

    rows = list(reader)
    if not rows:
        raise ScheduleImportError("Schedule CSV contains no activity rows.")

    if replace_existing:
        Dependency.objects.filter(predecessor__project=project).delete()
        Activity.objects.filter(project=project).delete()
        WBSNode.objects.filter(project=project).delete()

    result = ImportResult()
    wbs_cache: dict[str, WBSNode] = {
        node.code: node for node in WBSNode.objects.filter(project=project)
    }

    # First pass: create/update WBS nodes
    pending_parents: list[tuple[str, str]] = []
    for idx, row in enumerate(rows, start=2):
        wbs_code = (row.get("wbs_code") or "").strip()
        wbs_name = (row.get("wbs_name") or "").strip()
        parent_code = (row.get("parent_wbs") or "").strip()
        if not wbs_code or not wbs_name:
            raise ScheduleImportError(f"Row {idx}: wbs_code and wbs_name are required.")
        if wbs_code not in wbs_cache:
            node, created = WBSNode.objects.get_or_create(
                project=project,
                code=wbs_code,
                defaults={"name": wbs_name},
            )
            wbs_cache[wbs_code] = node
            if created:
                result.wbs_created += 1
        if parent_code:
            pending_parents.append((wbs_code, parent_code))

    for child_code, parent_code in pending_parents:
        if parent_code in wbs_cache and child_code != parent_code:
            child = wbs_cache[child_code]
            if child.parent_id != wbs_cache[parent_code].id:
                child.parent = wbs_cache[parent_code]
                child.save(update_fields=["parent"])

    # Second pass: validate and upsert activities
    activity_by_code: dict[str, Activity] = {}
    for idx, row in enumerate(rows, start=2):
        code = (row.get("code") or "").strip()
        name = (row.get("name") or "").strip()
        if not code or not name:
            raise ScheduleImportError(f"Row {idx}: activity code and name are required.")

        work_type = (row.get("work_type") or "other").strip().lower()
        if work_type not in VALID_WORK_TYPES:
            raise ScheduleImportError(f"Row {idx}: invalid work_type {work_type!r}.")

        unit = normalise_unit(row.get("unit", ""))
        planned_qty = _parse_decimal(row.get("planned_qty"), f"Row {idx} planned_qty")
        raw_weight = (row.get("weight") or "").strip()
        weight = _parse_decimal(raw_weight, f"Row {idx} weight") if raw_weight else planned_qty

        planned_start = _parse_date(row.get("planned_start", ""), f"Row {idx} planned_start")
        planned_finish = _parse_date(row.get("planned_finish", ""), f"Row {idx} planned_finish")
        if planned_finish < planned_start:
            raise ScheduleImportError(
                f"Row {idx} ({code}): planned_finish ({planned_finish}) is before planned_start ({planned_start})."
            )

        start_ch = _parse_optional_int(row.get("start_chainage_m"))
        end_ch = _parse_optional_int(row.get("end_chainage_m"))
        if start_ch is not None and end_ch is not None and end_ch < start_ch:
            raise ScheduleImportError(f"Row {idx} ({code}): end_chainage_m < start_chainage_m.")

        wbs = wbs_cache[row["wbs_code"].strip()]
        act, created = Activity.objects.update_or_create(
            project=project,
            code=code,
            defaults={
                "wbs": wbs,
                "name": name,
                "work_type": work_type,
                "unit": unit,
                "planned_qty": planned_qty,
                "weight": weight,
                "planned_start": planned_start,
                "planned_finish": planned_finish,
                "start_chainage_m": start_ch,
                "end_chainage_m": end_ch,
            },
        )
        activity_by_code[code] = act
        if created:
            result.activities_created += 1
        else:
            result.activities_updated += 1

    # Third pass: import dependencies if supplied
    if deps_file is not None:
        deps_text = _read_text_stream(deps_file)
        deps_reader = csv.DictReader(io.StringIO(deps_text))
        if not deps_reader.fieldnames or not {
            "predecessor_code",
            "successor_code",
        }.issubset(set(deps_reader.fieldnames)):
            raise ScheduleImportError(
                "Dependencies CSV must contain predecessor_code and successor_code columns."
            )

        # Include existing activities so partial dependency imports still resolve
        all_acts = {a.code: a for a in Activity.objects.filter(project=project)}
        all_acts.update(activity_by_code)

        edges: list[tuple[str, str, int]] = []
        for dep in Dependency.objects.filter(predecessor__project=project).select_related(
            "predecessor", "successor"
        ):
            edges.append((dep.predecessor.code, dep.successor.code, dep.lag_days))

        new_edges: list[tuple[str, str, int]] = []
        for idx, row in enumerate(deps_reader, start=2):
            pred_code = (row.get("predecessor_code") or "").strip()
            succ_code = (row.get("successor_code") or "").strip()
            if pred_code not in all_acts:
                raise ScheduleImportError(f"Deps row {idx}: unknown predecessor {pred_code!r}.")
            if succ_code not in all_acts:
                raise ScheduleImportError(f"Deps row {idx}: unknown successor {succ_code!r}.")
            lag_raw = (row.get("lag_days") or "0").strip()
            lag_days = int(lag_raw) if lag_raw else 0
            new_edges.append((pred_code, succ_code, lag_days))

        validate_dependency_dag(edges + new_edges)

        for pred_code, succ_code, lag_days in new_edges:
            _, created = Dependency.objects.update_or_create(
                predecessor=all_acts[pred_code],
                successor=all_acts[succ_code],
                defaults={"lag_days": lag_days},
            )
            if created:
                result.dependencies_created += 1

    return result


@transaction.atomic
def import_msproject_xml(project: Project, xml_file: IO[Any] | str) -> ImportResult:
    """Import basic tasks and FS predecessor links from an MS Project XML export."""
    xml_text = _read_text_stream(xml_file)
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        raise ScheduleImportError(f"Invalid MS Project XML: {exc}") from exc

    # Strip namespace if present
    ns = ""
    if root.tag.startswith("{"):
        ns = root.tag.split("}")[0] + "}"

    default_wbs, wbs_created = WBSNode.objects.get_or_create(
        project=project,
        code="WBS-XML",
        defaults={"name": "Imported MS Project Schedule"},
    )
    result = ImportResult(wbs_created=1 if wbs_created else 0)

    uid_to_act: dict[str, Activity] = {}
    pending_links: list[tuple[str, str, int]] = []

    for task in root.findall(f".//{ns}Task"):
        is_summary = (task.findtext(f"{ns}Summary") or "0") == "1"
        uid = (task.findtext(f"{ns}UID") or "").strip()
        name = (task.findtext(f"{ns}Name") or "").strip()
        if not uid or not name or uid == "0" or is_summary:
            continue

        start_raw = (task.findtext(f"{ns}Start") or "").strip()
        finish_raw = (task.findtext(f"{ns}Finish") or "").strip()
        if not start_raw or not finish_raw:
            continue

        planned_start = _parse_date(start_raw, f"Task {uid} Start")
        planned_finish = _parse_date(finish_raw, f"Task {uid} Finish")
        if planned_finish < planned_start:
            planned_finish = planned_start

        code = f"MSP-{uid}"
        act, created = Activity.objects.update_or_create(
            project=project,
            code=code,
            defaults={
                "wbs": default_wbs,
                "name": name[:200],
                "work_type": Activity.WorkType.OTHER,
                "unit": "m",
                "planned_qty": Decimal("100.00"),
                "weight": Decimal("100.00"),
                "planned_start": planned_start,
                "planned_finish": planned_finish,
            },
        )
        uid_to_act[uid] = act
        if created:
            result.activities_created += 1
        else:
            result.activities_updated += 1

        for link in task.findall(f"{ns}PredecessorLink"):
            pred_uid = (link.findtext(f"{ns}PredecessorUID") or "").strip()
            if pred_uid:
                pending_links.append((pred_uid, uid, 0))

    edges = [
        (uid_to_act[p].code, uid_to_act[s].code, lag)
        for p, s, lag in pending_links
        if p in uid_to_act and s in uid_to_act
    ]
    if edges:
        validate_dependency_dag(edges)
        acts_by_code = {a.code: a for a in uid_to_act.values()}
        for pred_code, succ_code, lag in edges:
            _, created = Dependency.objects.update_or_create(
                predecessor=acts_by_code[pred_code],
                successor=acts_by_code[succ_code],
                defaults={"lag_days": lag},
            )
            if created:
                result.dependencies_created += 1

    return result
