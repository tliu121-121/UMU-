"""
Coze 节点 2：精准触达（字符串匹配，0 LLM 调用）
==============================================
入参（args.params）：
    transcript:  Array<Object>  来自节点 1
    keywords:    Array<String>  关键词列表

出参（return dict）：
    exact_results:  Array<Object>  每个关键词的命中详情
    exact_score:    Number        精准触达分（0-100）

设计要点（对应方案文档 §2.3 形式归一规则）：
    · 大小写归一
    · 全/半角归一（字母数字）
    · 标点忽略
    · 空格容忍
    · 繁简归一（简易映射版；如需完整支持，加 opencc-python-reimplemented）
"""

import re


# 简易繁简映射（只覆盖最常见的；完整支持需 opencc）
_SIMP_MAP = str.maketrans({
    "營": "营", "銷": "销", "顧": "顾", "戶": "户", "產": "产",
    "業": "业", "務": "务", "場": "场", "競": "竞", "爭": "争",
    "經": "经", "驗": "验", "歷": "历", "個": "个", "們": "们",
    "這": "这", "麼": "么", "樣": "样", "點": "点", "線": "线",
    "務": "务", "識": "识", "認": "认", "識": "识", "對": "对",
    "於": "于", "為": "为", "進": "进", "後": "后", "從": "从",
    "華": "华", "電": "电", "話": "话", "錢": "钱", "幣": "币",
    "資": "资", "訊": "讯", "網": "网", "絡": "络", "計": "计",
    "算": "算", "數": "数", "據": "据", "庫": "库", "處": "处",
    "確": "确", "實": "实", "現": "现", "標": "标", "誌": "志",
    "簡": "简", "體": "体", "繁": "繁", "與": "与",
    "獲": "获", "達": "达", "難": "难", "讀": "读", "寫": "写",
})


# 全角字母数字 → 半角
_FW2HW = str.maketrans(
    'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789',
    'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789',
)


_PUNCT_RE = re.compile(r'[,。、,.\?\!\:\;“”‘’\(\)\[\]\{\}\s]+')


def normalize(text: str) -> str:
    """形式归一：大小写 + 全/半角 + 繁简 + 标点 + 空格"""
    text = text.lower()
    text = text.translate(_FW2HW)
    text = text.translate(_SIMP_MAP)
    # 标点和多余空格归一为单空格
    text = _PUNCT_RE.sub(' ', text)
    return text.strip()


async def main(args):
    transcript = args.params['transcript']
    keywords = args.params['keywords']

    if not transcript or not keywords:
        return {"exact_results": [], "exact_score": 0.0}

    # 预归一化每个 transcript 段落
    norm_segments = []
    for seg in transcript:
        norm_segments.append({
            "norm_text": normalize(seg['text']),
            "orig_text": seg['text'],
            "start_ms": seg.get('start_ms', -1),
            "end_ms": seg.get('end_ms', -1),
        })

    results = []
    for kw in keywords:
        norm_kw = normalize(kw)
        if not norm_kw:
            results.append({"keyword": kw, "exact_hit": False, "hit_count": 0, "evidence": []})
            continue

        hits = []
        for seg in norm_segments:
            # 用 find 找所有出现位置
            start_idx = 0
            while True:
                pos = seg['norm_text'].find(norm_kw, start_idx)
                if pos < 0:
                    break
                hits.append({
                    "quote": seg['orig_text'][:80],  # 截断到 80 字符
                    "start_ms": seg['start_ms'],
                    "end_ms": seg['end_ms'],
                })
                start_idx = pos + max(len(norm_kw), 1)

        results.append({
            "keyword": kw,
            "exact_hit": len(hits) > 0,
            "hit_count": len(hits),
            "evidence": hits[:3],  # 只保留前 3 条证据，避免 payload 过大
        })

    hit_count = sum(1 for r in results if r['exact_hit'])
    exact_score = round(hit_count / len(keywords) * 100, 1) if keywords else 0.0

    return {
        "exact_results": results,
        "exact_score": exact_score,
    }
