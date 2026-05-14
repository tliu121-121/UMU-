"""
V2 彩蛋节点：MiMo-V2-Omni 直接吃音频判定语义提及（跳过 ASR）
============================================================
独立工作流（不嵌入主工作流），用于 demo 时与 V1 路线做对比演示。

入参（args.params）：
    audio_url:      String  短音频 URL（≤2 分钟，避免超时）
    keywords:       Array<String>  关键词列表（≤10 个，避免指令遵循下降）
    mimo_api_key:   String
    mimo_api_base:  String

出参（return dict）：
    omni_direct_results:  Array<Object>  每个关键词的判定 + 证据描述
    raw_response:         String  原始 LLM 输出（调试用）

设计要点：
    · 直接把音频喂给 Omni，让它"听"完音频后判定
    · 利用语调、停顿、重音等 ASR 转写丢失的信息
    · 对销售场景"是否真正强调到"这一点判得更准
"""

import requests
import base64
import json


async def main(args):
    audio_url = args.params['audio_url']
    keywords = args.params['keywords']
    api_key = args.params['mimo_api_key']
    api_base = (args.params.get('mimo_api_base') or 'https://api.mimo.xiaomi.com/v1').rstrip('/')
    model_name = args.params.get('omni_model') or 'MiMo-V2-Omni'

    if len(keywords) > 15:
        return {
            "omni_direct_results": [],
            "raw_response": "",
            "error": "V2 彩蛋限 ≤15 个关键词，请缩减后再跑（避免指令遵循下降）"
        }

    audio_bytes = requests.get(audio_url, timeout=120).content
    fmt = 'wav' if audio_url.lower().endswith('.wav') else 'mp3'
    audio_b64 = base64.b64encode(audio_bytes).decode()

    prompt = f"""你将听到一段企业销售/培训音频。请判断下列关键词的同义、近义、缩写、扩写、口语化表达是否在音频中被提及。

特别注意（这是你相比文本判定的优势）：
- 利用语调、重音、停顿信息——如果说话人对某个概念明显强调（停顿、加重音、提高音量），更应视为"语义提及"
- 如果某概念只是一笔带过、含糊提及，应保守判定
- 跨语言友好：中英文等价语义视为命中

关键词列表：
{json.dumps(keywords, ensure_ascii=False)}

请输出严格 JSON：
{{
  "results": [
    {{
      "keyword": "原关键词",
      "is_mentioned": true,
      "emphasis_level": "high|medium|low|none",
      "evidence_summary": "简短描述：在什么语境/语调下提及"
    }}
  ]
}}"""

    resp = requests.post(
        f"{api_base}/chat/completions",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        json={
            "model": model_name,
            "messages": [{
                "role": "user",
                "content": [
                    {"type": "input_audio", "input_audio": {"data": audio_b64, "format": fmt}},
                    {"type": "text", "text": prompt},
                ],
            }],
            "temperature": 0.1,
            "max_tokens": 2048,
        },
        timeout=300,
    )
    resp.encoding = 'utf-8'

    if resp.status_code != 200:
        return {
            "omni_direct_results": [],
            "raw_response": "",
            "error": f"Omni 调用失败 {resp.status_code}: {resp.text[:300]}",
        }

    raw = resp.json()['choices'][0]['message']['content']

    # 容错解析
    raw_strip = raw.strip()
    if raw_strip.startswith("```"):
        parts = raw_strip.split("```")
        if len(parts) >= 2:
            raw_strip = parts[1]
            if raw_strip.startswith("json"):
                raw_strip = raw_strip[4:]
            raw_strip = raw_strip.strip()
    start = raw_strip.find('{')
    end = raw_strip.rfind('}')
    if start >= 0 and end > start:
        raw_strip = raw_strip[start:end+1]

    try:
        parsed = json.loads(raw_strip)
        results = parsed.get('results', [])
    except Exception as e:
        return {
            "omni_direct_results": [],
            "raw_response": raw,
            "error": f"JSON 解析失败：{e}",
        }

    return {
        "omni_direct_results": results,
        "raw_response": raw,
    }
