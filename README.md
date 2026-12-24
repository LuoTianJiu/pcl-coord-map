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

## 网页地图（前端）

- 瓦片：`/tiles/minecraft_overworld/{z}/{x}_{y}.webp`（512px，zoom 0~3，额外放大 2 级）；同步时 PNG 会转成 WebP（体积约 PNG 一半），nginx 缓存 1 小时
- 坐标换算：`toLatLng(x,z) = latLng(-z/8, x/8)`（`8 = 2^zoom.max = 8`）；瓦片 `tileSize=512`、`maxNativeZoom=3`
- **缩放**：`zoomSnap=0.25`、`zoomDelta=0.5`、`wheelPxPerZoomLevel=160` 滚轮平滑缩放；`image-rendering: pixelated` 放大后保持像素清晰；单击地图不再误触发缩放
- **图层**（左侧「图层」面板；勾选状态自动保存到服务器 `/api/layer-prefs`，所有人/换设备打开都按保存的来，默认值沿用上游 `hide` 开关）：
  - 势力：国家名称（旋转文字，字号随缩放变化，与原始公式一致）、城市列表（核心多边形 + 城市图标）、控制核心（区块，2607 个小方块，`min_zoom=2`）
  - 战况：Forward outposts
  - 地理与资源：地形（默认关）、资源（默认关，545 个多边形）
  - 其他：出生点、世界边界
  - 多边形用 Canvas 渲染；控制核心/地形/边界不挂交互以省性能；城市/前哨站/资源悬停有 tooltip
  - 兼容 squaremap 全部标记类型：`polygon` / `polyline` / `rectangle` / `circle` / `ellipse` / `icon` / `label`，支持 `tooltip` 与 `popup`；上游出现战区等新图层时会自动出现在「战况」分组（默认开关看上游 `hide`，被服务器保存的图层设置覆盖）
- **性能优化**：
  - markers 拆成 `markers/index.json` + 每层一个文件；默认可见图层打包后仅 ~67KB gzip，隐藏层（地形/资源）首次勾选时再加载；**每 30 分钟**（对齐 :00/:30）刷新一次索引，**每天 19:55–20:10 每分钟**刷新一次（与服务器同步节奏一致），只重新拉取时间戳变化的图层
  - 瓦片 WebP 化（单张约 39KB，原 PNG 约 77~113KB）+ 1 小时缓存；/vendor/ 由 nginx 直出并缓存 30 天；nginx gzip 覆盖 `text/javascript`（leaflet.js 144KB → 42KB）
  - 首屏先加载瓦片，等地图 `load` 后再拉 layering 数据；去掉面板 `backdrop-filter`（避免拖动地图时每帧重算模糊）
- 玩家数据：WebSocket `/ws` 快照 + 增量；只显示每位玩家最新位置，地图上小球点常驻只显示名称，**点击小球**弹出的气泡才显示名称 + 坐标（实时更新）；不画历史轨迹；右侧玩家列表点击定位，带玩家 ID 搜索框
- 手机端适配（`max-width: 720px`）：玩家列表改为底部抽屉，默认收起，右上角「玩家 N」按钮展开，带遮罩/关闭按钮，点玩家自动收起并定位；图层面板默认折叠；隐藏鼠标坐标条

## 服务器（120.46.205.192）

部署目录 `/srv/simmc-track/`：

| 路径 | 说明 |
|---|---|
| `app.py` | FastAPI 后端：`POST /api/position`、`GET /api/positions`、`GET /api/health`、`GET/POST /api/layer-prefs`、`WS /ws`、`/api/admin/*` 管理接口（需 `X-Admin-Token`） |
| `sync_map.py` | 地图镜像：从 `http://texture.simpfun.cn:44565` 同步瓦片（转 WebP）、`settings.json`、`markers.json`（拆分为 `markers/*.json`）、注册图标；ETag 增量，并发 HEAD |
| `mapdata/tiles/` | 瓦片（`minecraft_overworld/{z}/{x}_{y}.webp`，约 1375 张 / ~77MB（WebP 后整包 mapdata 从 135MB 降到 77MB））+ `markers/` + `settings.json` |
| `mapdata/images/icon/registered/` | 21 个注册图标 |
| `data/positions.db` | SQLite 坐标历史（保留 7 天，自动清理） |
| `data/layer-prefs.json` | 网页图层勾选设置（服务器端保存，所有人共享） |
| `data/blocked-users.json` / `data/admin-token.txt` | 被删除用户的忽略名单 / 管理接口 token（不出现在前端） |
| `venv/` | 后端 Python 虚拟环境（fastapi / uvicorn / websockets / pillow） |
| `deploy/` | systemd 与 nginx 配置 |

- systemd：`simmc-track.service`（uvicorn `127.0.0.1:44567`，约 35MB 内存，`MemoryMax=256M`）
- nginx：`/etc/nginx/sites-available/simmc-track` 监听 44566；`/tiles/`、`/images/`、`/vendor/` 直读静态文件（带缓存），其余反代 44567（WebSocket upgrade），开启 gzip（含 `text/javascript`）
- cron（`crontab -l`）：
  - `*/30 * * * *`：每 30 分钟同步一次
  - `55-59 19 * * *` + `0-10 20 * * *`：每天 19:55–20:10 每分钟同步一次
  - 命令均为 `/srv/simmc-track/venv/bin/python /srv/simmc-track/sync_map.py >> /var/log/simmc-track-sync.log 2>&1`（单次增量约 10~20s）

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

GET  /api/layer-prefs                 # 读取共享图层设置
POST /api/layer-prefs {"prefs":{...}} # 保存并实时广播

# 管理接口（Header: X-Admin-Token，token 在服务器 data/admin-token.txt）
POST /api/admin/delete-user {"user_id":"xxx"}   # 删除该玩家并加入忽略名单（再上报会被忽略）
POST /api/admin/clear-all   {"block_existing":true}  # 清空所有坐标并忽略现有 ID
POST /api/admin/unblock-user {"user_id":"xxx"}  # 解除忽略
GET  /api/admin/blocked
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

配置文件（`<PCL目录>\PCL\PCL\coord-track.json`）：

```json
{
  "active": "默认配置",
  "server": "http://120.46.205.192:44566",
  "capture_interval_ms": 1000,
  "profiles": [
    {"name": "默认配置", "user_id": "luojiu",
     "region": {"x": 1609, "y": 391, "w": 126, "h": 31}}
  ]
}
```

- `capture_interval_ms`：截图 + OCR + 上报间隔（毫秒），默认 `1000`（1 秒），范围 `100`~`60000`（超出自动夹到边界，缺失/0 按 1000 处理）。运行中改这个字段保存后约 1 秒内自动生效，无需重启 PCL（日志记录 `capture interval changed to ...ms`）；单次 OCR/上传超过间隔时顺延，不叠加。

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

# 卸载（完全清理：加载器 + 插件 + 日志 + 配置）
powershell -ExecutionPolicy Bypass -File .\pcl-plugin\uninstall-full.ps1 -TargetDir "D:\你的\PCL 目录"
```

安装会在 PCL 目录里新增下面这些文件（卸载时全部删掉即可，**不要只删 DLL 而留下 `exe.config` 里的注入项**）：

| 文件 | 说明 |
|---|---|
| `PclHarmony.dll`、`0Harmony.dll`、`PclHarmony.Contract.dll` | 加载器（约 2.4MB，占空间的主要是 0Harmony.dll） |
| `Plain Craft Launcher 2.exe.config` | 安装时生成的注入配置；若 PCL 原本没有该文件可直接删除，否则只删注入节点（uninstall 脚本会处理） |
| `PclHarmony.log` | 加载器/插件日志，可随时删 |
| `plugins\CoordTracker.dll` | 插件本体；`plugins\` 里没别的东西时整个文件夹可删 |
| `PCL\PCL\coord-track.json` | 插件配置（用户 ID / 区域）；想保留配置可加 `-KeepConfig` |

`Plain Craft Launcher 2.exe`、`.minecraft`、`PCL` 文件夹里 PCL 原有文件都不要动。

## 发给别人（安装包）

- 安装包只在本地保存，请私下发送（QQ/网盘等）：`D:\project\new\pcl-coord-map\pcl-coord-tracker-setup.zip`（解压目录：`release\pcl-coord-tracker\`）；**不要上传到公开网页或公开仓库**
- 压缩包内容：`安装到PCL.cmd`、`卸载.cmd`、`install.ps1`、`uninstall.ps1`、`PclHarmony.dll`、`0Harmony.dll`、`PclHarmony.Contract.dll`、`plugins\CoordTracker.dll`、`使用说明.txt`
- 接收方步骤：退出 PCL → 解压 → 双击 `安装到PCL.cmd`（放在 PCL 目录里会自动识别；否则粘贴 PCL 目录路径）→ 启动 PCL → 百宝箱 → 今日人品 填用户 ID / 框选区域 / 保存 → 千万别点 开始采集 → 打开网页
- 安装包不含 PCL 本体（PCL 许可不允许再分发），只含加载器与插件；服务器地址已写死在插件默认值里，接收方无需填写

## 常见问题

- **安装后百宝箱还是旧功能**：先看 `<PCL目录>\PclHarmony.log`：
  - 出现 `cannot load "CoordTracker.dll": FileLoadException ... 0x80131515` / `尝试从一个网络位置加载程序集`：下载来的 zip 给 DLL 打了 Windows 网络标记（Zone.Identifier），.NET 拒绝 `LoadFrom`。新版 `安装到PCL.cmd` 会自动 `Unblock-File`，并在 `exe.config` 写入 `<loadFromRemoteSources enabled="true" />`；旧安装包可手动修复：
    ```powershell
    Get-ChildItem "D:\你的\PCL 目录" -Recurse -File | Unblock-File
    ```
    或右键下载的 zip → 属性 → 勾选「解除锁定」后重新解压，再重启 PCL；也可在 `Plain Craft Launcher 2.exe.config` 的 `<runtime>` 里加 `<loadFromRemoteSources enabled="true" />`。
  - 日志不存在：装错目录 / 不是从安装目录的 exe 启动 / 杀软隔离了 `PclHarmony.dll`、`0Harmony.dll` / PCL 安装后没重启。
  - 正常日志应有 `plugin: loaded 'Pcl.CoordTracker' OK, harmony="Pcl.CoordTracker", patch count=2`。
- **卸载**：关闭 PCL 后运行安装包里的 `卸载.cmd`（内部调用 `uninstall-full.ps1`），会删除加载器/插件/日志/`coord-track.json`，并把 `Plain Craft Launcher 2.exe.config` 里的注入节点清掉；如果该文件是安装时生成的（只剩 startup/supportedRuntime）会整个删掉，恢复到安装前状态。

## 限制

- 需要 PCL 保持运行（隐藏/最小化到托盘都可以），且 Minecraft 画面在屏幕上可见；MC 最小化或被遮挡时识别失败、不上报
- MC 独占全屏时 GDI 截屏可能黑屏，建议窗口化 / 无边框全屏
- PCL-Harmony 通过内部方法打补丁；PCL 升级后若方法改名/重构需重新适配（2.99.2.0、2.13.1.1 已验证加载与 OCR 自检）
- 识别依赖区域里是干净的坐标文本；框选区域偏离坐标行会失败或得到错误数字
- 地图瓦片 / 图层数据每 30 分钟同步一次，每天 19:55–20:10 每分钟一次；上游新增战区等图层在常规时段最多延迟约 30 分钟出现、19:55–20:10 时段约 1 分钟出现（也可手动跑 `sync_map.py` 立即刷新）
- 被删除的 ID 会进入 `data/blocked-users.json` 忽略名单，需要重新使用时调用 `/api/admin/unblock-user`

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
   └─ deploy/                     simmc-track.service / nginx-simmc-track.conf
```
