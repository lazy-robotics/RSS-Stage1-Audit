"""Bilingual, offline Markdown rendering. Preserve the source language of evidence."""

from html import escape

from ..review.verdict import resolve_stage1_verdict
from ..schema import AxisReview, AxisVoteSummary, PairwiseAxisOutcome, PanelSummary, Stage1Review
from ._labels import Labels, score


def _clean(value: object) -> str:
    return escape(" ".join(str(value).splitlines()), quote=False).replace("|", r"\|")


def _signed(value: float) -> str:
    cleaned = 0.0 if abs(value) < 5e-3 else value
    return f"{cleaned:+.2f}"


def _has_multi_sample_panel(panel: PanelSummary | None) -> bool:
    if panel is None:
        return False
    votes = (
        panel.advocate_hypothesis, panel.advocate_feasibility,
        panel.skeptic_hypothesis, panel.skeptic_feasibility,
        panel.chair_hypothesis, panel.chair_feasibility,
    )
    return (
        panel.runs_per_model > 1
        or len(panel.panel_models) > 1
        or any(len(v.scores) > 1 for v in votes)
    )


def _view_label(t: Labels, view: str) -> str:
    return t("全文压力测试", "Full paper stress test") if view == "full" else t("摘录证据", "Extractive evidence")


def _sampling_label(t: Labels, panel: PanelSummary) -> str:
    n_models = len(panel.panel_models)
    if t.zh:
        return f"{n_models} 个模型 × {panel.runs_per_model} 轮" if n_models else f"{panel.runs_per_model} 轮"
    runs_txt = f"{panel.runs_per_model} {'run' if panel.runs_per_model == 1 else 'runs'}"
    if not n_models:
        return runs_txt
    return f"{n_models} {'model' if n_models == 1 else 'models'} × {runs_txt}"


def render_markdown(review: Stage1Review, lang: str = "zh") -> str:
    t = Labels(lang)
    none = t("无", "None")
    yes, no = t("是", "Yes"), t("否", "No")
    high_blockers = sum(
        r.severity == "high" and r.stage == "stage1_blocking" for r in review.scientific_risks
    )
    routine_count = sum(r.stage == "stage2_routine" for r in review.scientific_risks)
    lines = [f"# RSS 2027 Stage 1 · {_clean(review.candidate_title)}", "", f"> **{t.disclaimer}**"]

    def section(name: str) -> None:
        lines.extend(["", f"## {name}", ""])

    def row(*cells: object) -> None:
        lines.append("| " + " | ".join(_clean(c) for c in cells) + " |")

    def table(*headers: str) -> None:
        row(*headers)
        row(*["---"] * len(headers))

    def bullets(items: list[str]) -> None:
        lines.extend(f"- {_clean(item)}" for item in items or [none])

    def details(axis: AxisReview) -> None:
        lines.append(_clean(axis.justification))
        for label, values in (
            (t("证据原文", "Evidence"), axis.evidence_quotes),
            (t("反方论据", "Counterarguments"), axis.counterarguments),
            (t("分档边界说明", "Score boundary note"), [axis.why_not_higher] if axis.why_not_higher else []),
        ):
            if values:
                lines.extend(["", f"**{label}**"])
                bullets(values)

    comparisons = [s for s in (review.comparison, review.stress_test_comparison) if s]
    axes = (review.value_of_hypothesis, review.feasibility_of_conclusion)
    verdict = resolve_stage1_verdict(review)
    verdict_badge = (
        f"**{verdict.label_zh}（{verdict.label_en}）** — {verdict.summary_zh}"
        if t.zh
        else f"**{verdict.label_en}** — {verdict.summary_en}"
    )
    section(t("结论摘要", "Executive summary"))
    table(t("指标", "Measure"), t("诊断结果", "Finding"))
    row(t("Stage 1 综合评价（作者诊断）", "Stage 1 verdict (diagnostic)"), verdict_badge)
    for name, axis in zip(t.axes, axes):
        row(f"{name} [1-4]", score(axis))
    row(t("贡献赛道", "Contribution track"), review.contribution_profile.primary_type)
    row(t("角色共识与分歧", "Role agreement / disagreements"),
        t("评分及理由一致", "Ratings and reasons agree") if not review.model_disagreements
        else f"{len(review.model_disagreements)} " + t("处差异，详见下文", "differences detailed below"))
    if _has_multi_sample_panel(review.panel_summary):
        panel = review.panel_summary
        assert panel is not None

        def _votes(summary: AxisVoteSummary) -> str:
            return str(summary.scores) if summary.scores else none

        role_votes = [
            f"{t('支持方', 'Advocate')} {t('假设', 'Hyp')} {_votes(panel.advocate_hypothesis)} / "
            f"{t('可行', 'Feas')} {_votes(panel.advocate_feasibility)}",
            f"{t('质疑方', 'Skeptic')} {t('假设', 'Hyp')} {_votes(panel.skeptic_hypothesis)} / "
            f"{t('可行', 'Feas')} {_votes(panel.skeptic_feasibility)}",
            f"{t('领域主席', 'Area Chair')} {t('假设', 'Hyp')} {_votes(panel.chair_hypothesis)} / "
            f"{t('可行', 'Feas')} {_votes(panel.chair_feasibility)}",
        ]
        row(
            t("多样本评审面板", "Multi-sample review panel"),
            " · ".join([_sampling_label(t, panel), *role_votes]),
        )
    if review.listwise is not None:
        lw = review.listwise
        lw_view = _view_label(t, lw.view)
        for name, ax in zip(t.axes, (lw.hypothesis, lw.feasibility)):
            if ax.valid_permutations > 0 and ax.mean_rank is not None:
                tau = f"{ax.mean_kendall_tau:.2f}" if ax.mean_kendall_tau is not None else "N/A"
                extras: list[str] = []
                if ax.rank_percentile is not None:
                    extras.append(f"{t('同赛道百分位', 'Peer pct')} {ax.rank_percentile:.1%}")
                if ax.pl_margin is not None:
                    extras.append(f"Δ_PL {_signed(ax.pl_margin)}")
                if extras:
                    joined = " · ".join(extras)
                    head = (
                        f"{t('平均位次', 'Mean rank')} {ax.mean_rank:.2f} / {lw.n_papers}（{joined}）· "
                        if t.zh else
                        f"{t('平均位次', 'Mean rank')} {ax.mean_rank:.2f} / {lw.n_papers} ({joined}) · "
                    )
                else:
                    head = f"{t('平均位次', 'Mean rank')} {ax.mean_rank:.2f} / {lw.n_papers} · "
                finding = f"{head}{t('逐轮', 'Perms')} {ax.candidate_ranks} · Kendall τ = {tau}"
            else:
                finding = f"{t('有效轮次', 'Valid permutations')} 0 / {ax.permutations}"
            row(f"{t('同赛道多轮排序', 'Same-track listwise rank')} · {lw_view} · {name}", finding)
    for summary in comparisons:
        for name, stats in zip(t.axes, (summary.hypothesis_stats, summary.feasibility_stats)):
            row(f"{t.cohort(review, summary)} · {t.view(summary)} · {name}",
                f"{t('胜/负/平', 'W/L/T')} {stats.wins}/{stats.losses}/{stats.ties} · "
                f"{t('覆盖率', 'Coverage')} {stats.coverage:.1%} · "
                f"{t('换序翻转率', 'Swap-flip')} {summary.swap_flip_rate:.1%}")
    row(t("Stage 1 高风险硬伤 / Stage 2 常规验证", "Stage 1 high blockers / Stage 2 routine"),
        f"{high_blockers} / {routine_count}")
    row(t("前三项建议", "Top 3 recommended actions"), " / ".join(
        f"{n}. {item.required_action}" for n, item in enumerate(review.extension_charter[:3], 1)) or none)

    card = review.hypothesis_card
    section(t("假设卡片", "Hypothesis card"))
    table(t("要素", "Element"), t("内容", "Assessment"))
    row(t("核心假设", "Core hypothesis"), card.core_hypothesis)
    row(t("否证标准", "Falsification criterion"), card.falsification_criterion)
    row(t("负结果价值", "Negative-result value"), card.negative_result_value)
    row(t("影响范围", "Impact scope"), card.impact_scope)
    row(t("推广潜力", "Adoption potential"), card.adoption_potential_summary)

    if _has_multi_sample_panel(review.panel_summary):
        panel = review.panel_summary
        assert panel is not None
        section(t("多样本评审投票分布", "Multi-sample panel vote distribution"))
        models_text = ", ".join(panel.panel_models) if panel.panel_models else none
        lines.extend([
            f"{t('评审模型', 'Panel models')} ({len(panel.panel_models)}): {_clean(models_text)} · "
            f"{t('每模型轮次', 'Runs per model')}: {panel.runs_per_model}",
            "",
        ])
        table(
            t("角色", "Role"), t("评分轴", "Axis"), t("投票列表", "Votes"),
            t("中位数", "Median"), t("均值", "Mean"), t("最小–最大", "Min–Max"),
            t("一致率", "Agreement"),
        )
        panel_rows = (
            (t("支持方", "Advocate"), t.axes[0], panel.advocate_hypothesis),
            (t("支持方", "Advocate"), t.axes[1], panel.advocate_feasibility),
            (t("质疑方", "Skeptic"), t.axes[0], panel.skeptic_hypothesis),
            (t("质疑方", "Skeptic"), t.axes[1], panel.skeptic_feasibility),
            (t("领域主席", "Area Chair"), t.axes[0], panel.chair_hypothesis),
            (t("领域主席", "Area Chair"), t.axes[1], panel.chair_feasibility),
        )
        for role_label, axis_label, vote_summary in panel_rows:
            votes_cell = str(vote_summary.scores) if vote_summary.scores else none
            med_cell = f"{vote_summary.median:.2f}" if vote_summary.median is not None else "N/A"
            mean_cell = f"{vote_summary.mean:.2f}" if vote_summary.mean is not None else "N/A"
            minmax_cell = (
                f"{vote_summary.min_score}–{vote_summary.max_score}"
                if vote_summary.min_score is not None and vote_summary.max_score is not None
                else "N/A"
            )
            agree_cell = (
                f"{vote_summary.agreement_ratio:.1%}"
                if vote_summary.agreement_ratio is not None
                else "N/A"
            )
            row(role_label, axis_label, votes_cell, med_cell, mean_cell, minmax_cell, agree_cell)

    section(t("独立角色评审", "Independent role reviews"))
    role_names = {
        "Advocate": t("支持方", "Advocate"),
        "Skeptic": t("质疑方", "Skeptic"),
        "Area Chair": t("领域主席仲裁", "Area Chair"),
    }
    for role in review.role_reviews:
        name = role_names.get(role.role_name, role.role_name)
        lines.extend([f"### {_clean(name)} · {_clean(role.model)}", "", _clean(role.notes)])
        if role.key_strengths:
            lines.extend(["", t("**主要优势**", "**Key strengths**")])
            bullets(role.key_strengths)
        for name, axis in zip(t.axes, (role.value_of_hypothesis, role.feasibility_of_conclusion)):
            lines.extend(["", f"#### {name} · {score(axis)}", ""])
            details(axis)
        lines.append("")
    section(t("明确分歧与综合判断", "Explicit disagreements and synthesis"))
    bullets(review.model_disagreements)
    for name, axis in zip(t.axes, axes):
        lines.extend(["", f"### {name} · {score(axis)}", "", _clean(axis.justification)])

    section(t("科学风险与 Stage 2 验证清单", "Scientific risks and Stage 2 validation"))
    if not review.scientific_risks:
        lines.append(none)
    levels = {"high": t("高", "High"), "medium": t("中", "Medium"), "low": t("低", "Low")}
    for stage_key, stage_title in (
        ("stage1_blocking", t("Stage 1 关键硬伤（影响 Stage 1 评分）", "Stage 1 blocking risks (affect Stage 1 scores)")),
        ("stage2_routine", t("Stage 2 常规验证项（不扣 Stage 1 分，转入七周计划）", "Stage 2 routine validation (non-blocking; routed to Extension Charter)")),
    ):
        scoped = [r for r in review.scientific_risks if r.stage == stage_key]
        if scoped:
            lines.extend([f"### {stage_title}", ""])
            table(t("等级", "Severity"), t("类别", "Category"), t("风险", "Risk"),
                  t("分析", "Detail"), t("证据", "Evidence"))
            for risk in scoped:
                row(levels[risk.severity], risk.category, risk.title, risk.detail, risk.evidence_quote)
            lines.append("")
    section(t("确定性算术核查", "Deterministic arithmetic checks"))
    bullets(review.deterministic_checks)

    if review.listwise is not None:
        lw = review.listwise
        section(t("同赛道双轴多轮排序", "Same-track dual-axis listwise ranking"))
        lines.extend([
            f"view = `{lw.view}` ({_view_label(t, lw.view)}) · "
            f"{t('对照分层', 'Cohort tier')}: `{lw.cohort_tier}` · n_papers = {lw.n_papers}",
            "",
        ])
        table(
            t("评分轴", "Axis"), t("有效轮次", "Valid perms"),
            t("本稿逐轮位次", "Candidate ranks"), t("平均位次 ± 标准差", "Mean ± std"),
            t("同赛道百分位", "Peer percentile"),
            t("Plackett-Luce 优势 Δ_PL", "PL margin Δ_PL"), "90% CI",
            t("前 25% 比率", "Top-quartile rate"), "Kendall τ",
        )
        for axis_name, ax in zip(t.axes, (lw.hypothesis, lw.feasibility)):
            ranks_cell = str(ax.candidate_ranks) if ax.candidate_ranks else none
            if ax.mean_rank is not None:
                mean_std_cell = (
                    f"{ax.mean_rank:.2f} ± {ax.rank_std:.2f}"
                    if ax.rank_std is not None else f"{ax.mean_rank:.2f}"
                )
            else:
                mean_std_cell = "N/A"
            pct_cell = f"{ax.rank_percentile:.1%}" if ax.rank_percentile is not None else "N/A"
            pl_margin_cell = _signed(ax.pl_margin) if ax.pl_margin is not None else "N/A"
            ci90_cell = (
                f"[{_signed(ax.pl_margin_ci90[0])}, {_signed(ax.pl_margin_ci90[1])}]"
                if ax.pl_margin_ci90 is not None else "N/A"
            )
            top_q_cell = f"{ax.top_quartile_rate:.1%}" if ax.top_quartile_rate is not None else "N/A"
            tau_cell = f"{ax.mean_kendall_tau:.2f}" if ax.mean_kendall_tau is not None else "N/A"
            row(axis_name, f"{ax.valid_permutations}/{ax.permutations}", ranks_cell,
                mean_std_cell, pct_cell, pl_margin_cell, ci90_cell, top_q_cell, tau_cell)

        all_pids = list(dict.fromkeys([
            *lw.hypothesis.borda_order, *lw.hypothesis.per_paper_mean_rank.keys(),
            *lw.hypothesis.peer_order_by_pl, *lw.hypothesis.per_paper_theta.keys(),
            *lw.feasibility.borda_order, *lw.feasibility.per_paper_mean_rank.keys(),
            *lw.feasibility.peer_order_by_pl, *lw.feasibility.per_paper_theta.keys(),
        ]))
        if all_pids:
            hyp_map = lw.hypothesis.per_paper_mean_rank
            feas_map = lw.feasibility.per_paper_mean_rank
            hyp_theta = lw.hypothesis.per_paper_theta
            feas_theta = lw.feasibility.per_paper_theta
            has_theta = bool(hyp_theta or feas_theta)
            hyp_order = lw.hypothesis.borda_order or sorted(hyp_map, key=lambda p: (hyp_map[p], p))
            feas_order = lw.feasibility.borda_order or sorted(feas_map, key=lambda p: (feas_map[p], p))
            hyp_pos = {pid: idx for idx, pid in enumerate(hyp_order, 1)}
            feas_pos = {pid: idx for idx, pid in enumerate(feas_order, 1)}

            def _borda_key(pid: str) -> tuple[float, float, float, str]:
                vals = [m[pid] for m in (hyp_map, feas_map) if pid in m]
                combined = sum(vals) / len(vals) if vals else float("inf")
                return (combined, hyp_map.get(pid, float("inf")), feas_map.get(pid, float("inf")), pid)

            lines.extend(["", f"### {t('Borda 综合排序表', 'Compact Borda ranking table')}", ""])
            borda_headers = [
                t("综合位次", "Borda rank"), t("稿件编号", "Paper ID"),
                f"{t.axes[0]} ({t('平均位次', 'mean rank')})",
                f"{t.axes[1]} ({t('平均位次', 'mean rank')})",
            ]
            if has_theta:
                borda_headers.append(f"PL θ ({t('假设 / 可行', 'Hyp / Feas')})")
            table(*borda_headers)
            for idx, pid in enumerate(sorted(all_pids, key=_borda_key), 1):
                pid_cell = f"**{pid}** ({t('本稿', 'Candidate')})" if pid == review.candidate_id else pid
                hyp_cell = (
                    f"#{hyp_pos[pid]} ({hyp_map[pid]:.2f})" if pid in hyp_map and pid in hyp_pos
                    else (f"{hyp_map[pid]:.2f}" if pid in hyp_map else "N/A")
                )
                feas_cell = (
                    f"#{feas_pos[pid]} ({feas_map[pid]:.2f})" if pid in feas_map and pid in feas_pos
                    else (f"{feas_map[pid]:.2f}" if pid in feas_map else "N/A")
                )
                if has_theta:
                    h_th = _signed(hyp_theta[pid]) if pid in hyp_theta else "N/A"
                    f_th = _signed(feas_theta[pid]) if pid in feas_theta else "N/A"
                    row(idx, pid_cell, hyp_cell, feas_cell, f"{h_th} / {f_th}")
                else:
                    row(idx, pid_cell, hyp_cell, feas_cell)

    outcomes = {
        PairwiseAxisOutcome.A_STRONGER: t("胜", "Win"), PairwiseAxisOutcome.B_STRONGER: t("负", "Loss"),
        PairwiseAxisOutcome.EQUIVALENT: t("平", "Tie"),
        PairwiseAxisOutcome.INCOMPARABLE: t("不可比", "Incomparable"),
        PairwiseAxisOutcome.INSUFFICIENT_EVIDENCE: t("不稳定或证据不足", "Unstable or insufficient"),
        PairwiseAxisOutcome.INVALID: t("无效", "Invalid"),
    }
    for summary in comparisons:
        section(f"{t.cohort(review, summary)} {t('双向配对比较', 'bidirectional pairwise comparison')} · "
                f"{t.view(summary)}")
        tag = "full_paper_stress_test" if summary.view == "full" else "extractive"
        meta_line = f"'{tag}' · {summary.cohort_tier} · n = {summary.k_peers}"
        note = t(
            "胜负以本稿为准。A/B 中本稿为 A，B/A 中本稿为 B。换序一致性按假设、可行性排列。",
            "Outcomes are candidate-relative. The candidate is A in A/B and B in B/A. "
            "Swap consistency lists hypothesis then feasibility.",
        )
        if summary.selected_anchors:
            meta_line += f" · {t('Stage C 锚点数', 'Stage C anchors')}: {len(summary.selected_anchors)}"
            anchors_txt = _clean(", ".join(summary.selected_anchors))
            note += (
                f"Stage C 聚焦于 Plackett-Luce 筛选的锚点（{anchors_txt}）。"
                if t.zh else
                f" Stage C focused on Plackett-Luce selected anchors ({anchors_txt})."
            )
        lines.extend([meta_line, "", note, ""])
        table(t("对照稿件", "Peer"), t("赛道", "Track"), *t.axes, t("换序一致", "Swap consistent"),
              t("判定理由", "Verdict rationale"))
        for peer in summary.peer_results:
            row(peer.peer_title or peer.peer_id, peer.peer_track, outcomes[peer.hypothesis_outcome],
                outcomes[peer.feasibility_outcome],
                f"{yes if peer.hypothesis_swap_consistent else no} / {yes if peer.feasibility_swap_consistent else no}",
                peer.summary)

    section(t("七周扩展计划", "7-week Extension Charter"))
    if not review.extension_charter:
        lines.append(none)
    for n, item in enumerate(review.extension_charter, 1):
        lines.extend([f"### {n}. {_clean(item.required_action)} · {item.estimated_days} {t('天', 'days')}", ""])
        table(t("要素", "Element"), t("执行细节", "Plan"))
        for label, value in t.charter(item):
            row(label, value)
        lines.append("")

    audit = review.audit
    section(t("协议与审计记录", "Protocol and audit receipt"))
    table(t("字段", "Field"), t("记录", "Record"))
    row(t("协议及版本", "Protocol and schema"), f"{review.protocol_id} · {review.schema_version}")
    row(t("稿件编号", "Candidate ID"), review.candidate_id)
    row(t("执行模式", "Execution mode"), audit.execution_mode)
    row(t("提取有效", "Valid extraction"), yes if audit.extraction_valid else no)
    row(t("匿名化通过", "Blinding passed"), yes if audit.blinding_passed else no)
    row(t("PDF 页数", "PDF pages"), audit.candidate_page_count if audit.candidate_page_count is not None else "N/A")
    row(t("页数警告", "Page budget warning"), audit.page_budget_warning or none)
    row(t("已审计对照组", "Cohort audited"), yes if audit.cohort_audited else no)
    row(t("平均相似度", "Mean similarity"),
        "N/A" if audit.cohort_mean_similarity is None else f"{audit.cohort_mean_similarity:.4f}")
    for model in audit.models_used:
        row(f"{t('图像送达', 'Images delivered')} · {model}", yes if audit.images_delivered_by_model[model] else no)
    lines.extend(["", t("**警告**", "**Warnings**")])
    bullets(audit.warnings)
    lines.extend(["", t("**备注**", "**Notes**")])
    bullets(audit.notes)
    return "\n".join(lines) + "\n"
