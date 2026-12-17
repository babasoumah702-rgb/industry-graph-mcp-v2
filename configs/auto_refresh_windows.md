# 自动定期重新爬取（默认半个月 / 15 天）与 Windows 任务计划接入指南

本系统支持**用户自选预设**、**自定义天数/小时数**，并在未指定间隔时**默认每 15 天（半个月）自动重新爬取并更新图谱**。

---

## 一、在命令行 / MCP 中配置更新周期

1. **查看当前所有重爬计划**：
   ```powershell
   cd c:\Users\LYRX\Desktop\Huawei_ICT_EvoAsset_Workspace\industry_graph_mcp_v2
   $env:INDUSTRY_GRAPH_MCP_HOME = "D:\industry-graph-mcp"
   .\.venv\Scripts\python.exe -m industry_graph_mcp refresh --list
   ```

2. **使用默认半个月（15 天）周期新增计划**：
   ```powershell
   .\.venv\Scripts\python.exe -m industry_graph_mcp refresh --set --region "深圳" --industry "低空经济"
   ```

3. **自定义周期（如每 7 天 / 每 10 天 / 每 30 天 / 或自定义小时）**：
   ```powershell
   .\.venv\Scripts\python.exe -m industry_graph_mcp refresh --set --region "深圳" --industry "低空经济" --days 10
   ```

4. **立即执行已到期的重爬任务（或强跑指定 scope）**：
   ```powershell
   .\.venv\Scripts\python.exe -m industry_graph_mcp refresh --run-due
   # 或指定立即重爬某作用域：
   .\.venv\Scripts\python.exe -m industry_graph_mcp refresh --force-scope "深圳_低空经济"
   ```

---

## 二、Windows 任务计划程序（schtasks）每日自动巡检到期任务

由于 `stdio` MCP 仅随桌面端对话唤起而运行，建议在 Windows 中注册一条每日轻量化巡检任务（仅当到达设定日期如每 15 天时才真正触发爬取，其余天数毫秒级退出）：

```powershell
$py = "c:\Users\LYRX\Desktop\Huawei_ICT_EvoAsset_Workspace\industry_graph_mcp_v2\.venv\Scripts\python.exe"
schtasks /Create /TN "IndustryGraphNexus_AutoRefresh" /TR "`"$py`" -m industry_graph_mcp refresh --run-due" /SC DAILY /ST 03:00 /F
```

如需独立常驻后台守护进程，也可直接运行：

```powershell
.\.venv\Scripts\python.exe -m industry_graph_mcp refresh --daemon --poll-seconds 3600
```
