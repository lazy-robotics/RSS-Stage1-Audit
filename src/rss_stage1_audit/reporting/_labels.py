"""Report terminology shared by the offline renderers."""

from ..schema import AxisReview, CharterItem, ComparisonSummary, Stage1Review


class Labels:
    def __init__(self, lang: str):
        if lang not in ("zh", "en"):
            raise ValueError("Expected zh or en")
        self.zh = lang == "zh"

    def __call__(self, zh: str, en: str) -> str:
        return zh if self.zh else en

    @property
    def disclaimer(self) -> str:
        return self("仅供作者自查，非 RSS 官方评审。未计算未经校准的录用概率。",
                    "Author diagnostic only. Not an official RSS review. No uncalibrated acceptance probability is computed.")

    @property
    def axes(self) -> tuple[str, str]:
        return self("假设价值", "Value of Hypothesis"), self("结论可行性", "Feasibility of Conclusion")

    def cohort(self, review: Stage1Review, summary: ComparisonSummary) -> str:
        track = review.contribution_profile.primary_type
        same = track != "unknown" and all(p.peer_track == track for p in summary.peer_results)
        return self("同赛道", "Same-track") if same else self("跨赛道", "Mixed-track")

    def view(self, summary: ComparisonSummary) -> str:
        if summary.view == "full":
            return self("全文压力测试", "Full paper stress test")
        return self("摘录证据", "Extractive evidence")

    def charter(self, item: CharterItem) -> list[tuple[str, str]]:
        return [
            (self("关联假设", "Hypothesis"), item.hypothesis_link),
            (self("科学风险", "Scientific risk"), item.scientific_risk),
            (self("动机", "Motivation"), item.motivation),
            (self("控制变量", "Controlled variables"), ", ".join(item.controlled_variables)),
            (self("测量方法", "Measurement"), item.measurement),
            (self("支持假设", "Positive interpretation"), item.positive_interpretation),
            (self("否证假设", "Negative interpretation"), item.negative_interpretation),
            (self("无法判定", "Inconclusive condition"), item.inconclusive_condition),
            (self("备选方案", "Fallback plan"), item.fallback_plan),
        ]


def score(axis: AxisReview) -> str:
    return f"{axis.score}/4 · {axis.label}" if axis.score is not None else axis.status
