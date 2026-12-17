# 网页端 / 远程 Streamable-HTTP 接入指南（增值功能）

> 说明：您的核心需求已通过**本机客户端 `stdio` 模式**全面覆盖；本节提供带 Bearer Token 鉴权的 **Streamable-HTTP** 增值服务，供 **ChatGPT 网页端（Developer Mode Connectors）** 或远程 Kimi Code CLI 等网页/云端入口使用。**本模式仅完成本机 HTTP 鉴权单元/ASGI 验证，尚未在公网隧道或网页端实测远程连接。**

---

## 一、本机启动带鉴权的 Streamable-HTTP 服务

```powershell
cd c:\Users\LYRX\Desktop\Huawei_ICT_EvoAsset_Workspace\industry_graph_mcp_v2
$env:INDUSTRY_GRAPH_MCP_HOME = "D:\industry-graph-mcp"
$env:IGRAPH_HTTP_TOKEN = "请替换为至少32位随机密钥"
.\.venv\Scripts\python.exe -m industry_graph_mcp serve --transport streamable-http --host 127.0.0.1 --port 8810 --token-env IGRAPH_HTTP_TOKEN
```

*(安全强制约束：若 `--host` 非 `127.0.0.1 / localhost` 且环境变量 `IGRAPH_HTTP_TOKEN` 为空，服务会出于安全原因拒绝启动。)*

## 二、通过 HTTPS 暴露 `/mcp` 端点

任选其一：
1. **临时本机 HTTPS 隧道**（例如 Cloudflare Tunnel 或 ngrok）：
   ```powershell
   cloudflared tunnel --url http://127.0.0.1:8810
   ```
   获得的公开路径即为 `https://<随机域名>.trycloudflare.com/mcp`。
2. **自有云服务器反代**（如阿里云 ECS + Nginx/Caddy HTTPS）：部署仓库并反代至 `https://mcp.yourdomain.com/mcp`。

## 三、ChatGPT 网页端 / 远程客户端配置

- **ChatGPT 网页端（开发者模式 / Connectors）**：在设置中开启 Developer Mode → 添加 Custom Connector（MCP），URL 填 `https://<你的HTTPS域名>/mcp`，Authentication 选 Bearer Token 并填入 `$env:IGRAPH_HTTP_TOKEN`。
- **远程 Kimi Code CLI**：
  ```bash
  kimi mcp add --transport http industry-graph https://<你的HTTPS域名>/mcp --header "Authorization: Bearer 你的密钥"
  ```

## 四、安全红线

1. 暴露公网时**必须设置高强度随机 `IGRAPH_HTTP_TOKEN`** 并强制走 **HTTPS**。
2. 切勿将含真实 Token 的启动脚本或 `.env` 文件提交到 Git 仓库。
