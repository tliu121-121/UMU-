"""
Coze 节点 1：ASR 转写（MiMo-V2-Omni）
==================================
入参（args.params）：
    audio_url:      String  公开可访问的音频 URL
    mimo_api_key:   String  MiMo API key
    mimo_api_base:  String  API endpoint，默认 https://api.mimo.xiaomi.com/v1

出参（return dict）：
    transcript:  Array<Object>  [{text, start_ms, end_ms, lang}]
    raw_text:    String         原始转写文本（调试用）

粘贴到 Coze「代码」节点，语言选 Python 3。
"""

import requests
import base64
import re


async def main(args):
    audio_url   = args.params['audio_url']
    api_key     = args.params['mimo_api_key']
    api_base    = (args.params.get('mimo_api_base') or 'https://api.mimo.xiaomi.com/v1').rstrip('/')
    model_name  = args.params.get('omni_model') or 'MiMo-V2-Omni'

    # 1. 下载音频
    audio_bytes = requests.get(audio_url, timeout=120).content
    if not audio_bytes:
        return {"transcript": [], "raw_text": "", "error": "下载音频失败"}

    # 检测格式
    fmt = 'wav' if audio_url.lower().endswith('.wav') else 'mp3'
    audio_b64 = base64.b64encode(audio_bytes).decode()

    # 2. 调 MiMo-V2-Omni
    payload = {
        "model": model_name,
        "messages": [{
            "role": "user",
            "content": [
                {
                    "type": "input_audio",
                    "input_audio": {"data": audio_b64, "format": fmt}
                },
                {
                    "type": "text",
                    "text": (
                        "请把这段音频转写成文字。要求：\n"
                        "1. 每句一行\n"
                        "2. 每行开头加 [开始秒.毫秒-结束秒.毫秒] 时间戳，例如 [12.3-15.6]\n"
                        "3. 保留原语种（中英混杂时不要翻译）\n"
                        "4. 不要任何额外说明，只输出转写本身"
                    )
                }
            ]
        }],
        "temperature": 0.1,
        "max_tokens": 8192,
    }

    resp = requests.post(
        f"{api_base}/chat/completions",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        json=payload,
        timeout=300,
    )
    resp.encoding = 'utf-8'

    if resp.status_code != 200:
        return {
            "transcript": [],
            "raw_text": "",
            "error": f"Omni 调用失败 {resp.status_code}: {resp.text[:300]}"
        }

    raw_text = resp.json()['choices'][0]['message']['content']

    # 3. 解析为结构化数组
    pattern = r'\[(\d+\.?\d*)\s*[-~]\s*(\d+\.?\d*)\]\s*(.+)'
    transcript = []
    for line in raw_text.split('\n'):
        line = line.strip()
        if not line:
            continue
        m = re.match(pattern, line)
        if m:
            start_s = float(m.group(1))
            end_s = float(m.group(2))
            text = m.group(3).strip()
            transcript.append({
                "text": text,
                "start_ms": int(start_s * 1000),
                "end_ms": int(end_s * 1000),
                "lang": "auto",  # 后续按需细分
            })
        else:
            # 容错：无时间戳的行也保留
            transcript.append({
                "text": line,
                "start_ms": -1,
                "end_ms": -1,
                "lang": "auto",
            })

    # 如果一条都没解析出来，把整段当一句
    if not transcript and raw_text.strip():
        transcript.append({
            "text": raw_text.strip(),
            "start_ms": 0,
            "end_ms": 0,
            "lang": "auto",
        })

    return {
        "transcript": transcript,
        "raw_text": raw_text,
    }


# ============================================================
# 备注：30 分钟音频切片方案（如 Omni 单次超时再启用）
# ============================================================
# import pydub  # Coze 可能不支持，需先验证
# audio = pydub.AudioSegment.from_file(BytesIO(audio_bytes))
# duration_ms = len(audio)
# CHUNK_MS = 10 * 60 * 1000  # 10 分钟切一片
# transcripts = []
# for start in range(0, duration_ms, CHUNK_MS):
#     chunk = audio[start:start + CHUNK_MS]
#     buf = BytesIO()
#     chunk.export(buf, format=fmt)
#     # ...调 Omni，时间戳偏移加上 start/1000
