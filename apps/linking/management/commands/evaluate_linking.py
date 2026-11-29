"""Evaluate linking engine accuracy and baseline ablation on labelled_updates.json."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from apps.linking.embeddings import embeddings_available
from apps.linking.extraction import extract_fields
from apps.linking.scoring import decide_link
from apps.linking.service import rank_for_update
from apps.schedule.models import Project


@dataclass
class EvalMetrics:
    label: str
    total: int
    top1_acc: float
    top3_acc: float
    auto_count: int
    auto_precision: float
    review_rate: float


def evaluate_config(
    project_id: int,
    items: list[dict],
    label: str,
    *,
    use_filters: bool,
    use_unit_chainage: bool,
    include_tfidf: bool,
    use_llm: bool,
    use_embeddings: bool = False,
) -> EvalMetrics:
    top1_hits = 0
    top3_hits = 0
    auto_total = 0
    auto_correct = 0

    auto_thresh = getattr(settings, "LINK_AUTO_SCORE_THRESHOLD", 0.85)
    margin_thresh = getattr(settings, "LINK_AUTO_MARGIN_THRESHOLD", 0.15)

    for item in items:
        raw_text = item["raw_text"]
        report_date = date.fromisoformat(item["report_date"])
        expected_code = item["expected_code"]

        extracted = extract_fields(raw_text, use_llm=use_llm)
        ranked = rank_for_update(
            project_id=project_id,
            raw_text=raw_text,
            report_date=report_date,
            extracted=extracted,
            use_filters=use_filters,
            include_tfidf=include_tfidf,
            use_unit_chainage=use_unit_chainage,
            ignore_completion=True,
            use_embeddings=use_embeddings,
        )

        top_codes = [c.activity.code for c in ranked[:3]]
        if top_codes and top_codes[0] == expected_code:
            top1_hits += 1
        if expected_code in top_codes:
            top3_hits += 1

        auto_ok, top_cand = decide_link(
            ranked,
            auto_threshold=auto_thresh,
            margin_threshold=margin_thresh,
        )
        if auto_ok and top_cand is not None:
            auto_total += 1
            if top_cand.activity.code == expected_code:
                auto_correct += 1

    total = max(1, len(items))
    review_count = len(items) - auto_total
    return EvalMetrics(
        label=label,
        total=len(items),
        top1_acc=round(100.0 * top1_hits / total, 1),
        top3_acc=round(100.0 * top3_hits / total, 1),
        auto_count=auto_total,
        auto_precision=round(100.0 * auto_correct / auto_total, 1) if auto_total else 0.0,
        review_rate=round(100.0 * review_count / total, 1),
    )


class Command(BaseCommand):
    help = "Evaluate linking accuracy and ablation baselines on labelled_updates.json."

    def add_arguments(self, parser):
        parser.add_argument(
            "--split",
            choices=["dev", "test", "all"],
            default="all",
            help="Which split of labelled_updates.json to evaluate.",
        )
        parser.add_argument(
            "--dataset",
            default=str(Path(settings.BASE_DIR) / "data" / "labelled_updates.json"),
            help="Path to labelled_updates.json.",
        )
        parser.add_argument(
            "--use-llm",
            action="store_true",
            help="Use LLM extraction if LLM_API_KEY is configured (default: regex).",
        )
        parser.add_argument(
            "--with-embeddings",
            action="store_true",
            help="Also evaluate optional sentence-transformers baseline if installed.",
        )

    def handle(self, *args, **options):
        project = Project.objects.first()
        if not project:
            raise CommandError("No project found in database. Run `python manage.py seed_demo` first.")

        dataset_path = Path(options["dataset"])
        if not dataset_path.exists():
            raise CommandError(f"Dataset not found: {dataset_path}")

        data = json.loads(dataset_path.read_text(encoding="utf-8"))
        split = options["split"]
        items = data if split == "all" else [d for d in data if d.get("split") == split]
        if not items:
            raise CommandError(f"No items found for split={split!r}")

        configs = [
            ("1. Fuzzy text only", False, False, False, False),
            ("2. + Candidate filters", True, False, False, False),
            ("3. + Unit & chainage scoring", True, True, False, False),
            ("4. + TF-IDF semantic (full)", True, True, True, False),
        ]
        if options["with_embeddings"]:
            if embeddings_available():
                configs.append(("5. + Sentence embeddings", True, True, True, True))
            else:
                self.stdout.write(
                    self.style.WARNING(
                        "sentence-transformers is not installed; skipping embeddings row."
                    )
                )

        self.stdout.write(
            self.style.MIGRATE_HEADING(
                f"\nLinking Evaluation (split={split}, n={len(items)}, project={project.name})"
            )
        )
        header = f"{'Configuration':<30} | {'Top-1':>7} | {'Top-3':>7} | {'Auto Prec':>9} | {'Review':>7}"
        self.stdout.write(header)
        self.stdout.write("-" * len(header))

        for label, use_filters, use_uc, use_tfidf, use_emb in configs:
            m = evaluate_config(
                project.id,
                items,
                label,
                use_filters=use_filters,
                use_unit_chainage=use_uc,
                include_tfidf=use_tfidf,
                use_llm=options["use_llm"],
                use_embeddings=use_emb,
            )
            self.stdout.write(
                f"{m.label:<30} | {m.top1_acc:>6.1f}% | {m.top3_acc:>6.1f}% | "
                f"{m.auto_precision:>8.1f}% | {m.review_rate:>6.1f}%"
            )
        self.stdout.write("")
