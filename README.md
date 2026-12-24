# PCL 坐标追踪（今日人品 · 千万别点）

把 PCL「更多 → 百宝箱」里的两个按钮改造成坐标采集工具，并把坐标实时画到网页地图上。

- **百宝箱 → 今日人品**（标题不变）：打开配置页（选截屏区域 / 用户 ID / 新建或载入已保存配置 / 保存）
- **百宝箱 → 千万别点**：开启 / 关闭坐标采集（开启后按钮显示「千万别点 · 采集中」）
- 采集：在 PCL 进程内 GDI 截取固定区域 → 模板匹配识别 MC 两种字体（默认 `ascii.png` 与 Unicode `Unifont`）的 `x, y, z` → HTTP POST 到后端
- 后端：FastAPI + WebSocket + SQLite；网页用 Leaflet（`CRS.Simple`，与 squaremap 相同的坐标换算）
- 网页地图完整移植了原 squaremap 网页的叠加层：控制核心（区块）、国家名称、城市列表/图标、前哨站、地形、资源、出生点、世界边界，可勾选开关

## 端口

- 需要公网放行：**TCP 44566**（华为云安全组 → 入方向 → 允许 `0.0.0.0/0` 访问 44566）
- 服务器本机 `ufw` 已放行 44566；44567 仅监听 `127.0.0.1`（uvicorn），**不需要**对外开放
- 访问地址：`http://120.46.205.192:44566/`
- 别人直接下载安装包：`http://120.46.205.192:44566/downloads/pcl-coord-tracker.zip`

## 网页地图（前端）

- 瓦片：`/tiles/minecraft_overworld/{z}/{x}_{y}.png`（512px，zoom 0~3，额外放大 2 级），nginx 给 5 分钟缓存
- 坐标换算：`toLatLng(x,z) = latLng(-z/8, x/8)`（`8 = 2^zoom.max = 8`）；瓦片 `tileSize=512`、`maxNativeZoom=3`
- **缩放**：`zoomSnap=0.25`、`zoomDelta=0.5`、`wheelPxPerZoomLevel=160` 滚轮平滑缩放；`image-rendering: pixelated` 放大后保持像素清晰；单击地图不再误触发缩放
- **图层**（左侧「图层」面板，勾选状态存 localStorage）：
  - 势力：国家名称（旋转文字，字号随缩放变化，与原始公式一致）、城市列表（核心多边形 + 城市图标）、控制核心（区块，2607 个小方块，`min_zoom=2`）
  - 战况：Forward outposts
  - 地理与资源：地形（默认关）、资源（默认关，545 个多边形）
  - 其他：出生点、世界边界
  - 多边形用 Canvas 渲染；控制核心/地形/边界不挂交互以省性能；城市/前哨站/资源悬停有 tooltip
- **性能优化**：
  - markers 拆成 `markers/index.json` + 每层一个文件；默认可见图层打包后仅 ~67KB gzip，隐藏层（地形/资源）首次勾选时再加载；每 180s 只刷新时间戳变化的图层
  - nginx 开启 gzip（`application/json` 等），markers 索引/图层、瓦片、图标均带缓存头；图标单独走 `/images/icon/registered/*.png`（带 1h 缓存）
  - 去掉面板 `backdrop-filter`（避免拖动地图时每帧重算模糊）
- 玩家数据：WebSocket `/ws` 快照 + 增量；只显示每位玩家最新位置（大点 + 名字 tooltip），不画历史轨迹；右侧玩家列表点击定位，带玩家 ID 搜索框
- 手机端适配（`max-width: 720px`）：玩家列表改为底部抽屉，默认收起，右上角「玩家 N」按钮展开，带遮罩/关闭按钮，点玩家自动收起并定位；图层面板默认折叠；隐藏鼠标坐标条

## 服务器（120.46.205.192）

部署目录 `/srv/simmc-track/`：

| 路径 | 说明 |
|---|---|
| `app.py` | FastAPI 后端：`POST /api/position`、`GET /api/positions`、`GET /api/health`、`WS /ws` |
| `web/` | 前端静态页（`index.html` + 自托管 Leaflet 1.9.4 + `downloads/pcl-coord-tracker.zip`） |
| `sync_map.py` | 地图镜像：从 `http://texture.simpfun.cn:44565` 同步瓦片、`settings.json`、`markers.json`（并拆分为 `markers/*.json`）、注册图标；ETag 增量，并发 24 路 HEAD |
| `mapdata/tiles/` | 瓦片（`minecraft_overworld/{z}/{x}_{y}.png`，约 1375 张 / 125MB）+ `markers/` + `settings.json` |
| `mapdata/images/icon/registered/` | 21 个注册图标 |
| `data/positions.db` | SQLite 坐标历史（保留 7 天，自动清理） |
| `venv/` | 后端 Python 虚拟环境（fastapi / uvicorn / websockets） |
| `deploy/` | systemd 与 nginx 配置 |

- systemd：`simmc-track.service`（uvicorn `127.0.0.1:44567`，约 35MB 内存，`MemoryMax=256M`）
- nginx：`/etc/nginx/sites-available/simmc-track` 监听 44566；`/tiles/`、`/images/` 直读 `mapdata/`（带缓存），其余反代 44567（WebSocket upgrade），开启 gzip
- cron：`*/5 * * * * /usr/bin/python3 /srv/simmc-track/sync_map.py >> /var/log/simmc-track-sync.log 2>&1`（一次完整增量约 10~30s）

常用命令：

```bash
systemctl status simmc-track
journalctl -u simmc-track -n 50        # 或 /var/log/simmc-track.log
tail -f /var/log/simmc-track-sync.log  # 地图同步日志
curl http://127.0.0.1:44566/api/health
```

接口：

```http
POST /api/position
{"user_id":"luojiu","x":-1784,"y":76,"z":3801,"ts":1798101755010,"raw":"-1784,76,3801"}
```

## PCL 插件

已安装到本机 PCL：`D:\ab\1.21.11投影打印机\1.21.11简易客户端\`

| 文件 | 作用 |
|---|---|
| `PclHarmony.dll` / `0Harmony.dll` / `PclHarmony.Contract.dll` | PCL-Harmony 加载器（AppDomainManager 注入，不改原 exe） |
| `Plain Craft Launcher 2.exe.config` | 注入配置（`appDomainManagerAssembly` 等，install.ps1 生成） |
| `plugins\CoordTracker.dll` | 本插件（net48） |
| `PCL\PCL\coord-track.json` | 插件配置（预置 `luojiu` / 区域 `(1609,391) 126x31` / 服务器 `http://120.46.205.192:44566`） |
| `PclHarmony.log` | 加载器与插件日志，搜 `[CoordTracker]` |

用法：

1. 启动 PCL，打开「更多 → 百宝箱」。
2. 点「今日人品」→ 配置窗口：可「新建配置」，填配置名称、用户 ID，点「选择区域」框选小地图坐标那一行，点「保存配置」。下次打开自动载入 active 配置。
3. 点「千万别点」→ 开始采集（按钮变「千万别点 · 采集中」）；再点一次或关闭 PCL 停止。
4. 打开网页看玩家列表与地图上的点。

识别说明：

- 模板匹配 MC 默认字体（1.21.8 `ascii.png`）与 Unicode 字体（GNU Unifont 16）的 `0-9`；`-`、`,` 用几何形状+基线位置判定；支持 GUI 缩放 1~4 倍
- 整串严格匹配 `^-?\d+,-?\d+,-?\d+$`，Y 限制 ±4096，X/Z 限制 ±3000 万；区域里没有坐标文本时不会误发
- 调试环境变量：`PCLCOORD_OCR_TEST=<png>`、`PCLCOORD_CAPTURE_TEST=x,y,w,h`、`PCLCOORD_AUTOSTART=1`、`PCLHARMONY_DISABLE=1`

重新构建 / 安装 / 卸载：

```powershell
# 需要 .NET SDK 8+（本机 C:\dotnet-sdk）
.\pcl-plugin\build.ps1

# 安装到某个 PCL 目录
powershell -ExecutionPolicy Bypass -File .\pcl-plugin\install.ps1 -TargetDir "D:\你的\PCL 目录" -Force
Copy-Item .\pcl-plugin\dist\plugins\CoordTracker.dll "D:\你的\PCL 目录\plugins\" -Force

# 卸载
powershell -ExecutionPolicy Bypass -File .\pcl-plugin\uninstall.ps1 -TargetDir "D:\你的\PCL 目录"
Remove-Item "D:\你的\PCL 目录\plugins\CoordTracker.dll"
```

## 发给别人（安装包）

- 本地压缩包：`D:\project\new\pcl-coord-map\pcl-coord-tracker-setup.zip`（解压目录：`release\pcl-coord-tracker\`）
- 在线下载：`http://120.46.205.192:44566/downloads/pcl-coord-tracker.zip`（文件位于服务器 `/srv/simmc-track/web/downloads/`，也在仓库 `server/web/downloads/`）
- 压缩包内容：`安装到PCL.cmd`、`卸载.cmd`、`install.ps1`、`uninstall.ps1`、`PclHarmony.dll`、`0Harmony.dll`、`PclHarmony.Contract.dll`、`plugins\CoordTracker.dll`、`使用说明.txt`
- 接收方步骤：退出 PCL → 解压 → 双击 `安装到PCL.cmd`（放在 PCL 目录里会自动识别；否则粘贴 PCL 目录路径）→ 启动 PCL → 百宝箱 → 今日人品 填用户 ID / 框选区域 / 保存 → 千万别点 开始采集 → 打开网页
- 安装包不含 PCL 本体（PCL 许可不允许再分发），只含加载器与插件；服务器地址已写死在插件默认值里，接收方无需填写

## 限制

- 需要 PCL 保持运行（隐藏/最小化到托盘都可以），且 Minecraft 画面在屏幕上可见；MC 最小化或被遮挡时识别失败、不上报
- MC 独占全屏时 GDI 截屏可能黑屏，建议窗口化 / 无边框全屏
- PCL-Harmony 通过内部方法打补丁；PCL 升级后若方法改名/重构需重新适配（2.99.2.0、2.13.1.1 已验证加载与 OCR 自检）
- 识别依赖区域里是干净的坐标文本；框选区域偏离坐标行会失败或得到错误数字

## 目录

```
pcl-coord-map/
├─ pcl-coord-tracker-setup.zip    发给别人的安装包
├─ release/pcl-coord-tracker/     安装包解压目录
├─ pcl-plugin/
│  ├─ build.ps1 / install.ps1 / uninstall.ps1
│  ├─ loader/                     PCL-Harmony 加载器源码（net48 + contract）
│  ├─ src/CoordTracker/           插件源码（Plugin.cs / Ocr.cs / ConfigWindow.cs / Tracker.cs ...）
│  ├─ src/OcrTest/                离线 OCR 测试工具
│  └─ dist/                       构建产物（PclHarmony 三件套 + plugins/CoordTracker.dll）
└─ server/
   ├─ app.py / sync_map.py / requirements.txt
   ├─ web/index.html + vendor/leaflet + downloads/pcl-coord-tracker.zip
   └─ deploy/                     simmc-track.service / nginx-simmc-track.conf
```
