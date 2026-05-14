"""
Coze 节点 3：语义提及（MiMo-V2.5-Pro 分批批处理）
================================================
入参（args.params）：
    transcript:     Array<Object>  来自节点 1
    keywords:       Array<String>  关键词列表
    mimo_api_key:   String
    mimo_api_base:  String  默认 https://api.mimo.xiaomi.com/v1

出参（return dict）：
    semantic_results:  Array<Object>  每个关键词的语义判定
    semantic_score:    Number         语义提及分（0-100）

设计要点：
    · 1M 上下文一次塞入全文，无需切块召回
    · 100 关键词分 5 批 × 20，避免单次指令遵循下降
    · 严格 JSON Schema 输出 + 容错解析
    · 跨语言原生支持（prompt 中明示）
    · 词级独立判定（不混用其他关键词的证据）
"""

import requests
import json


BATCH_SIZE = 20


def build_prompt(transcript_text: str, batch_keywords: list, batch_idx: int, total_batches: int) -> str:
    return f"""你是企业语音内容质检助手。下面给出语音转写全文（含时间戳）和一组关键词。
对每个关键词，独立判定其同义、近义、缩写、扩写、口语化表达是否在语音中出现。

判定约束（重要）：
1. 词级独立：每个关键词独立判定，不要把多个关键词的证据混用
2. 跨语言友好：关键词为中文、语音段为英文（或反之），等价语义视为命中
3. 字面命中也算语义命中（即语义提及是字面触达的超集）
4. evidence 字段填命中的原文片段（保留原语种）和时间戳
5. 严格 JSON 输出：不要任何额外文字、不要 markdown 代码块包裹

语音转写（含 [start-end 秒] 时间戳）：
---
{transcript_text}
---

关键词批次 {batch_idx + 1}/{total_batches}（共 {len(batch_keywords)} 个）：
{json.dumps(batch_keywords, ensure_ascii=False)}

请按以下 JSON 格式输出（results 数组顺序与关键词输入顺序一致）：
{{
  "results": [
    {{
      "keyword": "原关键词",
      "is_mentioned": true,
      "evidence": [
        {{"quote": "命中的原文片段", "start_ms": 12345, "end_ms": 13456}}
      ]
    }}
  ]
}}"""


def parse_response(raw: str) -> dict:
    """容错解析 LLM 输出的 JSON"""
    raw = raw.strip()
    # 去 markdown 代码块包裹
    if raw.startswith("```"):
        parts = raw.split("```")
        if len(parts) >= 2:
            raw = parts[1]
            if raw.startswith("json"):
                raw = raw[4:]
            raw = raw.strip()
    # 查第一个 { 到最后一个 } 之间内容
    start = raw.find('{')
    end = raw.rfind('}')
    if start >= 0 and end > start:
        raw = raw[start:end+1]
    return json.loads(raw)


async def main(args):
    transcript = args.params['transcript']
    keywords = args.params['keywords']
    api_key = args.params['mimo_api_key']
    api_base = (args.params.get('mimo_api_base') or 'https://api.mimo.xiaomi.com/v1').rstrip('/')
    model_name = args.params.get('pro_model') or 'MiMo-V2.5-Pro'

    if not transcript or not keywords:
        return {"semantic_results": [], "semantic_score": 0.0}

    # 1. 拼接全文（含时间戳标记）
    transcript_text = "\n".join([
        f"[{seg['start_ms']/1000:.1f}-{seg['end_ms']/1000:.1f}s] {seg['text']}"
        for seg in transcript
        if seg.get('start_ms', -1) >= 0
    ])
    # 如全部无时间戳，退化为纯文本拼接
    if not transcript_text.strip():
        transcript_text = "\n".join([seg['text'] for seg in transcript])

    # 2. 关键词分批
    batches = [keywords[i:i+BATCH_SIZE] for i in range(0, len(keywords), BATCH_SIZE)]

    all_results = []
    keyword_to_result = {}

    for batch_idx, batch in enumerate(batches):
        prompt = build_prompt(transcript_text, batch, batch_idx, len(batches))

        try:
            resp = requests.post(
                f"{api_base}/chat/completions",
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": model_name,
                    "messages": [{"role": "user", "content": prompt}],
                    "temperature": 0.1,
                    "max_tokens": 4096,
                },
                timeout=180,
            )
            resp.encoding = 'utf-8'

            if resp.status_code != 200:
                # 本批失败：占位填空
                for kw in batch:
                    keyword_to_result[kw] = {"keyword": kw, "is_mentioned": False, "evidence": [],
                                            "_error": f"批{batch_idx+1}失败 {resp.status_code}"}
                continue

            raw = resp.json()['choices'][0]['message']['content']
            parsed = parse_response(raw)
            for item in parsed.get('results', []):
                keyword_to_result[item.get('keyword', '')] = {
                    "keyword": item.get('keyword', ''),
                    "is_mentioned": bool(item.get('is_mentioned', False)),
                    "evidence": (item.get('evidence') or [])[:3],
                }
        except Exception as e:
            for kw in batch:
                keyword_to_result[kw] = {"keyword": kw, "is_mentioned": False, "evidence": [],
                                        "_error": f"批{batch_idx+1}异常: {str(e)[:100]}"}

    # 按输入顺序回填（防止 LLM 调整顺序）
    for kw in keywords:
        if kw in keyword_to_result:
            all_results.append(keyword_to_result[kw])
        else:
            # LLM 没返回这个关键词：兜底
            all_results.append({"keyword": kw, "is_mentioned": False, "evidence": [],
                              "_error": "LLM 未返回该关键词"})

    hit_count = sum(1 for r in all_results if r['is_mentioned'])
    semantic_score = round(hit_count / len(keywords) * 100, 1) if keywords else 0.0

    return {
        "semantic_results": all_results,
        "semantic_score": semantic_score,
    }
