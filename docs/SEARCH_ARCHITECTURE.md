# 公网检索架构与中小微高召回设计（Search Architecture）

本系统**不依赖企查查/天眼查 API**，聚焦于在合规公开互联网条件下最大化中国中小微（SMB）企业的召回率、精度与可溯源性。

## 一、三引擎协同矩阵与运算符路由

| 引擎 | 强项场景 | 路由与分页 | 实测限制 |
| :--- | :--- | :--- | :--- |
| **`ddgs`** | 支持 `site:gov.cn`、`filetype:pdf/xls` 政务名录与公告精准检索 | 含 `site:` 或 `filetype:` 时**独占路由** | 无本地深分页控制 |
| **`so360`（360搜索）** | 中文中小微企业名称、水滴/工商公开摘要卡片、`其他人还搜了` 企业联想词 | `pn=page` 翻页；解析 `data-mdurl` 还原目标站URL；`1.2s+jitter` 节流 | 高频可能触发安全校验 |
| **`bing`（必应中国）** | 本地产品长尾词、行业协会与新闻榜单 | `first=(page-1)*10+1` 翻页；`0.8s+jitter` 节流 | **实测忽略 `site:`**，不可用于单域限定 |
| *可选商业搜索 API* | 若配置 `BOCHA_API_KEY` 或 `TAVILY_API_KEY` 自动并入 | JSON API 并发补盲 | 默认关闭，非必需 |

## 二、7 通道发现与滚雪球扩召回

1. `product_longtail`：长尾细分产品词 + 核心城市区县扇出（破除搜索前 10 条仅见龙头的限制）。
2. `credit_snippet`：**只读** 360 / Bing 返回的注册资本、成立时间、小微标签摘要，不抓商业站页面。
3. `gov_roster`：`site:gov.cn` 定位专精特新中小企业、创新型中小企业、高企公示、补贴资助 **PDF / XLS / XLSX / DOCX** 并用 `document_parser.py` 批量提取名单。
4. `tender`：政府采购/招投标中标成交中小微供应商。
5. `association_expo`：产业协会会员录、展会参展商与产业园入驻名单。
6. `jobs`：线上招聘页片段发现有实际在营用工需求的小微企业。
7. `patent`：专利申请人检索挖掘研发型小微企业。

首轮命中后，利用 `expand_lexicon_from_corpus` 提取企业名周围高频 2–6 字细分术语执行多轮滚雪球扩展，并通过 `canonical_key` 合并 `"深圳市XX有限公司"` 与 `"XX(深圳)有限公司"` 别名。

## 三、反爬熔断与合规红线（EngineGuard & No-Fetch）

1. **严格禁抓域名（`_NO_FETCH_DOMAINS`）**：`qcc.com`、`tianyancha.com`、`aiqicha.baidu.com`、`xin.baidu.com`、`qixin.com`、`gsxt.gov.cn`、`creditchina.gov.cn`、`zxgk.court.gov.cn`、`wenshu.court.gov.cn`。对上述域名，`fetch` 与 `fetch_document` **直接返回 `skipped_policy`**，零网络请求。
2. **900 秒自动熔断**：任何引擎或域名出现 `403 / 412 / 429`、重定向至 `captcha|verify|ds_svcp|antispider` 或页面含验证码提示，立即熔断 900 秒，**绝不尝试绕过验证码、绝不切代理、绝不将 4xx 交给 `r.jina.ai` 绕过**。
3. **透明审计输出**：每轮运行把每次查询的通道、命中数、新增数与熔断状态写入 `query_log.jsonl`，并在 `search_engine_health` 中如实呈报。
