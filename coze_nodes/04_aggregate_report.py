"""
Coze 节点 4：评分汇总 + Markdown 报告（含 base64 图表）
=====================================================
入参（args.params）：
    exact_results:      Array<Object>
    exact_score:        Number
    semantic_results:   Array<Object>
    semantic_score:     Number
    transcript:         Array<Object>  （供时间戳热力图用）
    keywords:           Array<String>

出参（return dict）：
    score_summary:    Object  {exact, semantic, final}
    keyword_results:  Array<Object>  合并后的双轨结果
    report_markdown:  String  完整 Markdown 报告

设计要点：
    · matplotlib 生成饼图 + 命中矩阵柱状图，base64 内嵌
    · 综合分公式：精准 × 0.4 + 语义 × 0.6
    · 自动生成"改进建议"段落（基于未命中和仅语义命中）
    · 如 Coze 代码节点不支持 matplotlib，启用文件末尾的「无图版」main_text_only
"""

import io
import base64


# ============== 主入口（含图表）==============
async def main(args):
    return await _main_impl(args, with_chart=True)


# ============== 备用入口（无图表，纯 Markdown 表格）==============
async def main_text_only(args):
    return await _main_impl(args, with_chart=False)


async def _main_impl(args, with_chart: bool):
    exact_results = args.params.get('exact_results') or []
    exact_score = float(args.params.get('exact_score') or 0)
    semantic_results = args.params.get('semantic_results') or []
    semantic_score = float(args.params.get('semantic_score') or 0)
    keywords = args.params.get('keywords') or []

    # 1. 合并双轨结果
    exact_map = {r['keyword']: r for r in exact_results}
    semantic_map = {r['keyword']: r for r in semantic_results}

    combined = []
    for kw in keywords:
        e = exact_map.get(kw, {})
        s = semantic_map.get(kw, {})
        exact_hit = bool(e.get('exact_hit'))
        semantic_hit = bool(s.get('is_mentioned'))

        if exact_hit and semantic_hit:
            status, emoji = "双轨命中", "🟢"
        elif semantic_hit and not exact_hit:
            status, emoji = "仅语义命中", "🔵"
        elif exact_hit and not semantic_hit:
            status, emoji = "仅精准命中", "🟡"
        else:
            status, emoji = "双轨未命中", "⚫"

        # 取最佳证据：优先语义证据，其次精准证据
        evidence = (s.get('evidence') or [])[:1] or (e.get('evidence') or [])[:1]
        ev_str = "—"
        if evidence:
            ev = evidence[0]
            quote = ev.get('quote', '')[:40]
            t_sec = (ev.get('start_ms') or 0) / 1000
            ev_str = f'"{quote}" [{int(t_sec//60):02d}:{int(t_sec%60):02d}]'

        combined.append({
            "keyword": kw,
            "exact_hit": exact_hit,
            "semantic_hit": semantic_hit,
            "status": f"{emoji} {status}",
            "evidence_display": ev_str,
            "evidence_raw": evidence,
        })

    # 2. 综合分
    final_score = round(exact_score * 0.4 + semantic_score * 0.6, 1)

    # 3. 命中分布统计
    both = sum(1 for c in combined if c['exact_hit'] and c['semantic_hit'])
    only_sem = sum(1 for c in combined if c['semantic_hit'] and not c['exact_hit'])
    only_exact = sum(1 for c in combined if c['exact_hit'] and not c['semantic_hit'])
    none = sum(1 for c in combined if not c['exact_hit'] and not c['semantic_hit'])

    # 4. 生成图表（如启用）
    pie_md = ""
    matrix_md = ""
    if with_chart:
        try:
            pie_md = _gen_pie_chart(both, only_sem, only_exact, none)
            matrix_md = _gen_matrix_chart(combined)
        except Exception as e:
            pie_md = f"\n> ⚠️ 图表生成失败：{e}（已退化为表格展示）\n"

    # 5. 拼 Markdown 报告
    md = f"""# 语音关键词覆盖度分析报告

## 📊 综合得分

| 指标 | 分数 | 命中 |
|---|---|---|
| **精准触达分** | **{exact_score} / 100** | {sum(1 for c in combined if c['exact_hit'])} / {len(keywords)} |
| **语义提及分** | **{semantic_score} / 100** | {sum(1 for c in combined if c['semantic_hit'])} / {len(keywords)} |
| **综合分** | **🎯 {final_score} / 100** | — |

> 综合分公式：精准 × 0.4 + 语义 × 0.6 = {exact_score} × 0.4 + {semantic_score} × 0.6 = **{final_score}**

## 🥧 命中分布

| 类别 | 数量 | 占比 |
|---|---|---|
| 🟢 双轨命中 | {both} | {round(both/len(keywords)*100, 1) if keywords else 0}% |
| 🔵 仅语义命中 | {only_sem} | {round(only_sem/len(keywords)*100, 1) if keywords else 0}% |
| 🟡 仅精准命中 | {only_exact} | {round(only_exact/len(keywords)*100, 1) if keywords else 0}% |
| ⚫ 双轨未命中 | {none} | {round(none/len(keywords)*100, 1) if keywords else 0}% |

{pie_md}

## 🎯 关键词命中矩阵

{matrix_md}

| 关键词 | 精准 | 语义 | 状态 | 证据片段 |
|---|---|---|---|---|
"""
    for c in combined:
        md += f"| {c['keyword']} | {'✅' if c['exact_hit'] else '❌'} | {'✅' if c['semantic_hit'] else '❌'} | {c['status']} | {c['evidence_display']} |\n"

    # 6. 改进建议
    not_hit = [c['keyword'] for c in combined if not c['exact_hit'] and not c['semantic_hit']]
    only_sem_kws = [c['keyword'] for c in combined if c['semantic_hit'] and not c['exact_hit']]

    md += "\n## 🔍 改进建议\n\n"
    if not_hit:
        md += f"- **{'、'.join(not_hit[:5])}** 双轨未命中——可能整段语音未涉及该话题，建议回放对应片段复盘\n"
    if only_sem_kws:
        md += f"- **{'、'.join(only_sem_kws[:5])}** 仅语义命中——讲了概念但没说原词，合规话术建议显式提及\n"
    if not not_hit and not only_sem_kws:
        md += "- ✨ 所有关键词均双轨命中，本次覆盖度极佳！\n"

    md += "\n---\n*由 UMU 关键词覆盖度分析工作流自动生成 · Powered by MiMo-V2.5-Pro + MiMo-V2-Omni*\n"

    return {
        "score_summary": {
            "exact": exact_score,
            "semantic": semantic_score,
            "final": final_score,
        },
        "keyword_results": combined,
        "report_markdown": md,
    }


def _gen_pie_chart(both, only_sem, only_exact, none) -> str:
    """生成饼图，返回 markdown 内嵌"""
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    # 中文字体（Coze 容器可能无中文字体，退化为英文标签）
    labels_zh = ['双轨命中', '仅语义命中', '仅精准命中', '未命中']
    labels_en = ['Both', 'Semantic Only', 'Exact Only', 'None']
    sizes = [both, only_sem, only_exact, none]
    if sum(sizes) == 0:
        return ""

    fig, ax = plt.subplots(figsize=(5, 4))
    ax.pie(sizes, labels=labels_en, autopct='%1.1f%%',
           colors=['#4CAF50', '#2196F3', '#FFC107', '#9E9E9E'],
           startangle=90)
    ax.set_title('Keyword Hit Distribution')

    buf = io.BytesIO()
    plt.savefig(buf, format='png', dpi=100, bbox_inches='tight')
    plt.close(fig)
    b64 = base64.b64encode(buf.getvalue()).decode()
    return f"\n![命中分布](data:image/png;base64,{b64})\n"


def _gen_matrix_chart(combined) -> str:
    """生成命中矩阵柱状图"""
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt

    if not combined:
        return ""

    n = len(combined)
    fig, ax = plt.subplots(figsize=(8, max(3, n * 0.25)))
    y_pos = list(range(n))
    exact_vals = [1 if c['exact_hit'] else 0 for c in combined]
    sem_vals = [1 if c['semantic_hit'] else 0 for c in combined]

    ax.barh([y - 0.2 for y in y_pos], exact_vals, height=0.4,
            color='#FFC107', label='Exact Match', alpha=0.85)
    ax.barh([y + 0.2 for y in y_pos], sem_vals, height=0.4,
            color='#2196F3', label='Semantic Match', alpha=0.85)
    ax.set_yticks(y_pos)
    # 用 ASCII-safe 标签避免中文字体问题
    ax.set_yticklabels([c['keyword'] for c in combined], fontsize=8)
    ax.set_xlim(0, 1.3)
    ax.set_xticks([0, 1])
    ax.set_xticklabels(['Miss', 'Hit'])
    ax.legend(loc='lower right')
    ax.set_title('Keyword Hit Matrix')
    ax.invert_yaxis()

    buf = io.BytesIO()
    plt.savefig(buf, format='png', dpi=100, bbox_inches='tight')
    plt.close(fig)
    b64 = base64.b64encode(buf.getvalue()).decode()
    return f"\n![命中矩阵](data:image/png;base64,{b64})\n"
