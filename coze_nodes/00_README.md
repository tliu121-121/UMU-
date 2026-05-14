# Coze 工作流节点配置指南

> 本目录下每个 `.py` 文件对应 Coze 工作流的一个代码节点。
> 在 Coze 中操作流程：拖入「代码」节点 → 切换到 Python → 粘贴文件内容 → 按下方说明配置入参/出参 → 连线。

## 1. 工作流总览

```
[开始]
   │ audio_url (String)
   │ keywords (Array<String>)
   ▼
[01_asr_omni]            ← 调 MiMo-V2-Omni 做 ASR
   │ transcript (Array<Object>)
   │ raw_text (String)
   ▼
   ┌──────┴──────┐
   ▼             ▼
[02_exact_     [03_semantic_
  match]         match]
   │              │
   │ exact_       │ semantic_
   │ results      │ results
   │ exact_       │ semantic_
   │ score        │ score
   ▼              ▼
   └──────┬──────┘
          ▼
[04_aggregate_report]   ← 合并 + 评分 + 生成 Markdown 报告
   │ score_summary
   │ keyword_results
   │ report_markdown
   ▼
[结束]
```

## 2. 「开始」节点配置

入参定义：

| 参数名 | 类型 | 必填 | 默认值 | 说明 |
|---|---|---|---|---|
| `audio_url` | String | ✅ | — | 公开可访问的音频 URL（http/https）|
| `keywords` | Array<String> | ✅ | — | 关键词列表，≤100 个，每个 ≤10 字 |
| `mimo_api_key` | String | ✅ | — | 你的 MiMo API key（演示时也可在 Coze Bot 环境变量中预置）|
| `mimo_api_base` | String | ⬜ | `https://api.mimo.xiaomi.com/v1` | API endpoint |

> 💡 **生产化时**：把 `mimo_api_key` 改为 Coze Bot 环境变量，工作流入参中移除该字段。Day 3 演示阶段直接当入参传更方便。

## 3. 「结束」节点配置

出参定义：

| 字段名 | 类型 | 说明 |
|---|---|---|
| `score_summary` | Object | `{exact, semantic, final}` 三类分数 |
| `keyword_results` | Array<Object> | 每个关键词的双轨判定 + 证据 |
| `report_markdown` | String | 完整 Markdown 报告（含 base64 图表）|
| `transcript` | String | ASR 转写文本（带时间戳，调试用）|

## 4. 节点详细配置

### 节点 1：`01_asr_omni`

| 配置项 | 值 |
|---|---|
| 节点名 | `asr_omni` |
| 入参 | `audio_url`（引用 开始节点）、`mimo_api_key`、`mimo_api_base` |
| 出参 | `transcript`（Array<Object>）、`raw_text`（String）|
| 超时 | 300 秒 |

### 节点 2：`02_exact_match`

| 配置项 | 值 |
|---|---|
| 节点名 | `exact_match` |
| 入参 | `transcript`（引用 节点1）、`keywords`（引用 开始）|
| 出参 | `exact_results`（Array<Object>）、`exact_score`（Number）|
| 超时 | 30 秒 |

### 节点 3：`03_semantic_match`

| 配置项 | 值 |
|---|---|
| 节点名 | `semantic_match` |
| 入参 | `transcript`（引用 节点1）、`keywords`（引用 开始）、`mimo_api_key`、`mimo_api_base` |
| 出参 | `semantic_results`（Array<Object>）、`semantic_score`（Number）|
| 超时 | 300 秒 |

### 节点 4：`04_aggregate_report`

| 配置项 | 值 |
|---|---|
| 节点名 | `aggregate_report` |
| 入参 | `exact_results`、`exact_score`、`semantic_results`、`semantic_score`、`transcript`、`keywords` |
| 出参 | `score_summary`、`keyword_results`、`report_markdown` |
| 超时 | 60 秒 |

## 5. 连线规则

1. 开始 → `asr_omni`（传 audio_url 等）
2. `asr_omni` → `exact_match`（传 transcript）
3. `asr_omni` → `semantic_match`（传 transcript）
4. `exact_match` → `aggregate_report`
5. `semantic_match` → `aggregate_report`
6. `aggregate_report` → 结束

## 6. 常见坑

| 坑 | 现象 | 解决 |
|---|---|---|
| `args.bot.env` 不存在 | 节点运行报 AttributeError | 改用 args.params 接收 API key |
| `response_format: json_object` 不支持 | 422 错误 | 删除该字段，用 prompt 强制 JSON 输出 + 容错解析 |
| Omni `audio_url` 字段名不对 | "未识别的字段" | 改用 `input_audio` 或 `audio`，参考 API 文档 |
| Coze 代码节点不支持 matplotlib | ImportError | 把 04 节点的图表改为 Markdown 表格 + emoji 进度条（备用版见 04 文件末尾注释）|
| 30 min 音频单次调用超时 | timeout | 在 01 节点加切片逻辑（已注释在代码中）|
| 中文乱码 | 输出 ??? | 节点编码统一 UTF-8，requests 加 `resp.encoding='utf-8'` |

## 7. 测试顺序

1. 节点 0（开始）→ 节点 1（ASR）→ 用试运行验证 transcript 输出
2. 节点 1 + 节点 2（exact）→ 验证精准触达
3. 节点 1 + 节点 3（semantic）→ 验证语义提及
4. 节点 1 + 节点 2 + 节点 3 + 节点 4 → 完整跑通
5. 复杂 Demo 测试 → 中英混杂 + 100 关键词

每个里程碑都**导出工作流 JSON 备份** → 保存到 `checkpoints/`。
