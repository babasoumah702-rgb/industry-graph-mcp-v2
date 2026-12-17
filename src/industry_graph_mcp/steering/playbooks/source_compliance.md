# 公开信源合规与反爬断路规范（Source Compliance Policy）

本 MCP 严格遵循**合法公开信息检索原则**，主动放弃需登录认证、收费商业库及反爬门控页面的直接抓取：

## 一、明确禁抓域名（No-Fetch Domains）

对以下商业征信或高防验证站点，内置连接器 `OpenWebConnector.fetch` 与工具 `fetch_document` **强制返回 `skipped_policy`（零网络请求）**，主模型也不得尝试自行爬取：

- `qcc.com`（企查查）
- `tianyancha.com`（天眼查）
- `aiqicha.baidu.com` / `xin.baidu.com`（爱企查）
- `qixin.com`（启信宝）
- `gsxt.gov.cn`（国家企业信用信息公示系统）
- `creditchina.gov.cn`（信用中国）
- `zxgk.court.gov.cn` / `wenshu.court.gov.cn`（中国执行信息公开网/裁判文书网）

**合法使用边界**：允许通过公开搜索引擎（360 搜索、Bing CN、DDGS）读取上述页面在公开索引中的**标题与搜索摘要**用于实体线索发现与初步交叉比对，并诚实标注来源为搜索摘要而非官方接口直连。

## 二、熔断保护与严禁绕过原则

1. **绝不绕过验证码/访问控制**：遇到重定向至 `captcha` / `verify` / `ds_svcp` / `antispider`、HTTP `403/412/429` 或页面正文含人机验证提示时，`EngineGuard` 立即对该引擎/域名开启 **900 秒冷却熔断**，停止一切请求与重试。
2. **禁止滥用代理渲染规避拦截**：只有当目标网页（如政府门户 JS 列表页）返回 `HTTP 200` 且未触发验证码、仅因前端 SPA 渲染导致直连正文为空时，才允许使用 `r.jina.ai` 读取；任何 4xx 或验证码页面**严格禁止**交由 `r.jina.ai` 绕过。
3. **如实汇报缺口**：若某轮调研中特定引擎或政府子域名被熔断，主模型必须通过 `search_engine_health()` 获取快照，并在最终交付中如实披露受影响信源范围。
