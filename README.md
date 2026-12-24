# PCL 坐标追踪（今日人品 · 千万别点）

把 PCL「更多 → 百宝箱」里的两个按钮改造成坐标采集工具，并把坐标实时画到网页地图上。

- **百宝箱 → 今日人品**（标题不变）：打开配置页（选截屏区域 / 用户 ID / 新建或载入已保存配置 / 保存）
- **百宝箱 → 千万别点**：开启 / 关闭坐标采集（开启后按钮显示「千万别点 · 采集中」）
- 采集：在 PCL 进程内 GDI 截取固定区域 → 模板匹配识别 MC 两种字体（默认 `ascii.png` 与 Unicode `Unifont`）的 `x, y, z` → HTTP POST 到后端
- 后端：FastAPI + WebSocket + SQLite；网页用 Leaflet（`CRS.Simple`，与 squaremap 相同的坐标换算）
- **网页地图已完整复刻原站**（`http://texture.simpfun.cn:44565/` 的前端与全部数据镜像到本机）：搜索、图层与图例、国家/城市/领地详情、战区着色渲染、历史快照回溯、战场回放、地形资源等原站功能全部可用；我们的玩家追踪点叠加在地图上（只显示名称，点击显示坐标），玩家列表同步为追踪玩家
- 保留原自研精简页在 `/tracker`（玩家点 + 图层勾选 + 手机端底部抽屉），作为备用视图
- **登录系统 + 角色权限 + 战略板**：注册后通过 QQ 官方授权（QQ 互联 OAuth）验证 QQ 身份成为游客；游客安静看地图（无战略板/无坐标、无提示）；管理员提权为成员后可查看实时坐标并绘制战略板（箭头/路线/自由轨迹/表情，可选颜色与线宽），每次绘制/删除都写入 MySQL 记录

## 端口

- 需要公网放行：**TCP 44566**（华为云安全组 → 入方向 → 允许 `0.0.0.0/0` 访问 44566）
- 服务器本机 `ufw` 已放行 44566；44567（主后端）与 44568（认证/战略板后端）仅监听 `127.0.0.1`（uvicorn），**不需要**对外开放；MySQL 仅本机 3306
- 访问地址：`http://120.46.205.192:44566/`，登录页：`http://120.46.205.192:44566/login`

## 登录系统与权限 / 战略板

- **入口**：`/login`；未登录（或未通过 QQ 官方授权验证）访问 `/` 会被 nginx `auth_request` 302 重定向到 `/login?next=%2F`
- **流程**：注册（用户名 + 密码）→ 自动登录 → **QQ 官方授权验证（QQ 互联 OAuth 2.0）** → 角色为 **游客** → 管理员在页面右上角「管理」面板「提权为成员」→ 变为 **成员**；管理员账号（`admin`）免 QQ 验证
- **QQ 绑定（QQ 互联 OAuth）**：
  - 不再手动输入 QQ 号；登录后点击「使用 QQ 授权验证身份」跳转 `https://graph.qq.com/oauth2.0/authorize`，回调 `/auth-api/qq/oauth/callback` 换取 `access_token`，再调 `oauth2.0/me` 与 `user/get_user_info` 获取 **openid + unionid + QQ 昵称**；openid 唯一绑定账号，`qq_status='approved'`、`qq_verified_by='qq-oauth'`
  - OAuth state 使用随机 token，SHA-256 存 `oauth_states` 表（10 分钟过期、一次性消费）；防 CSRF/重放
  - 配置在 `/srv/simmc-track/data/qq-oauth.json`（chmod 600，不在仓库内）：
    ```json
    {
      "app_id": "QQ互联 AppID",
      "app_key": "QQ互联 AppKey",
      "redirect_uri": "http://你的域名:44566/auth-api/qq/oauth/callback",
      "public_base": "http://你的域名:44566"
    }
    ```
    QQ 互联后台需登记同一个授权回调域（QQ 互联要求已备案域名，不能直接用 IP；当前未配置时登录页会提示「QQ 互联尚未配置」）
  - QQ 互联官方 OAuth 只返回 openid / 昵称等，不返回 QQ 号本身；后台以 openid + 昵称识别 QQ 身份
- **角色权限**：
  - 游客（QQ 已验证）：**安静模式**，只看到原地图（瓦片/战区/图层/历史/战场回放），不显示任何提示条或「游客模式」文字；玩家标签页隐藏、无实时玩家坐标（`/tiles/players.json` 返回空、`/ws` 拒绝连接 4403）；**看不到战略板内容**（`GET /auth-api/drawings` 返回 403，页面不加载战略板面板/绘制数据）；被提权为成员后页面会在约 12 秒内静默刷新成成员视图（也可 F5）
  - 成员：可查看实时玩家坐标（圆点 + 玩家列表 + WS 实时更新），并可在战略板上绘制/删除自己的绘制、查看绘制记录
  - 管理员：拥有成员权限 + 右上角「管理」面板：用户列表（显示 QQ 昵称与授权状态）与提权/降级（游客 ↔ 成员，不能修改管理员账号）、全部绘制记录（创建/删除审计日志）
- **战略板**（仅成员/管理员，右上角面板）：
  - 工具：`箭头`（点起点+终点）、`路线`（多点折线，双击或点「完成路线」结束，Esc 取消）、`自由`（按住鼠标拖动自由绘制）、`表情`（16 个常用 emoji，选中后点击地图放置，可连续放）
  - 样式：9 个预设颜色 + 自定义取色器；线宽 2–12；每次绘制保存到 MySQL 并记录作者/时间/类型/颜色/几何数据
  - 同步：页面每 4 秒拉取 `/auth-api/drawings`，新增/删除自动重绘；点击记录可定位到对应绘制；成员可删除自己的绘制，管理员可删除任意绘制
  - 记录：`drawings` 保存当前绘制；`drawing_logs` 在每次创建/删除时追加一条（操作者 `username`、动作 `create/delete`、类型、颜色、完整 `geometry`、时间），管理面板「绘制记录」可查看
- **认证后端**：`auth_server.py`（FastAPI + PyMySQL，监听 `127.0.0.1:44568`，systemd `simmc-auth.service`），nginx `/auth-api/` 反代：
  - `POST /auth-api/register`、`/login`、`/logout`、`/change-password`
  - `GET /auth-api/qq/oauth/start`、`/auth-api/qq/oauth/callback`（QQ 互联 OAuth）
  - `GET /auth-api/me`、`/auth-api/nginx-auth`（nginx 子请求，校验登录且 QQ 已验证返回 204；管理员放行）
  - `GET/POST /auth-api/drawings`、`DELETE /auth-api/drawings/{id}`、`GET /auth-api/drawings/logs`（均仅成员/管理员）
  - `GET /auth-api/admin/users`、`POST /auth-api/admin/set-role`（仅管理员）
- **MySQL**（MySQL 8.0，数据库 `simmc_auth`，utf8mb4；表结构见 `server/schema.sql`）：
  - `users(id, username UNIQUE, password_hash, qq, qq_openid UNIQUE, qq_unionid, qq_nickname, qq_status ENUM('none','approved'), qq_verified_at, qq_verified_by, role ENUM('guest','member','admin'), created_at, updated_at, last_login_at)`
  - `sessions(token_hash PK, user_id FK, created_at, expires_at, ip, user_agent)`（cookie `simmc_session`：HttpOnly + SameSite=Lax，30 天；DB 只存 token 的 SHA-256）
  - `oauth_states(state_hash PK, user_id FK, next_path, expires_at, created_at)`（QQ OAuth state，10 分钟有效）
  - `drawings(id, user_id, username, kind ENUM('arrow','line','freehand','emoji'), color, width, emoji, size, geometry JSON, created_at)`
  - `drawing_logs(id, drawing_id, user_id, username, action ENUM('create','delete'), kind, color, geometry JSON, created_at)`
  - 数据库连接配置在 `/srv/simmc-track/data/auth-db.json`（chmod 600，不入库）；密码使用 PBKDF2-HMAC-SHA256（26 万次迭代 + 随机盐）
  - 初始管理员账号 `admin`，初始密码由部署时生成并单独告知；重置管理员密码/再建管理员：
    ```bash
    cd /srv/simmc-track && ./venv/bin/python auth_server.py create-admin admin '新密码'
    ```
  - 主后端 `app.py` 通过同一 MySQL `sessions+users` 校验 cookie：`/tiles/players.json` 仅已验证的成员/管理员返回数据，`/ws` 非成员关闭 4403

## 网页地图（前端）

- 首页 `/`：原站 squaremap 前端镜像（`orig-web/`）。`sync_map.py` 每次同步原站 `index.html`、`assets/index-*.js` / `.css`、`favicon.ico`、worker 文件（如 `geometryWorker-*.js`，自动从 JS 里扫描发现）；JS 只做两处小补丁：暴露地图实例 `window.__kmap` 给追踪脚本、隐藏「此世界不显示玩家位置」提示
- 追踪脚本 `server/orig/simmc-tracker.js`（部署到 `orig-web/simmc-tracker.js`，由注入到首页的 `<script>` 加载）：连 `/ws` 画玩家圆点（名称常驻、点击弹出名称+坐标），坐标换算 `latLng(-z/8, x/8)` 与原站一致；玩家列表通过后端动态 `GET /tiles/players.json` 提供（squaremap players.json 格式，头像用本地 `/images/icon/player.png`）
- `/tracker`：保留之前自研的精简追踪页（`server/web/index.html`），功能与上面一致，手机端为底部抽屉
- 原站功能（已全部镜像）：
  - 搜索框：搜国家/城市/标记点（如「东宁」「曹操」）
  - 侧边栏：国家排行与详情（战争积分、首都、城市、领地、国土区块数，点击可定位）、图层开关 + 图例、玩家列表（显示追踪玩家，点击定位）、历史快照时间轴
  - 地图渲染：战区领土着色 + 国家/城市名称与积分标注、控制核心、领地/领土/资源/出生点/世界边界等 25 个图层、点击领地/城市查看详情
  - 战场回放：击杀/轨迹/统计回放（时间轴、1×/10×/60× 速度）
  - 历史回溯：506 个历史快照（约 1531 个 gzip 数据块），切换到旧快照约需数秒加载数据
  - 手机端：原站自带响应式布局（底部抽屉 + 国家/图层/玩家/历史标签页 + 搜索）
- 瓦片：`/tiles/minecraft_overworld/{z}/{x}_{y}.webp`（512px，zoom 0~3，额外放大 2 级）；同步时 PNG 会转成 WebP（体积约 PNG 一半）；原站前端请求 `.png` 时由 nginx 内部重写到 `.webp`（返回 `image/webp`）
- **缓存/自动刷新**：`/tiles/`（含 `markers.json`、`warzone.json`、瓦片）、`/history/`、`/tactical/` 统一返回 `Cache-Control: no-cache`（带 ETag，浏览器每次自动用 If-None-Match 校验：未变返回 304，变了返回 200）。原站前端每 ~5 秒自动拉 `markers.json` / `warzone.json`、每 15 秒校验可见瓦片，所以服务端同步后无需手动刷新；2026-12-24 之前打开且仍停留在旧页面的客户端因旧响应带 `max-age=3600`，需 `Ctrl+F5` 强刷一次清掉旧缓存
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
  - markers 拆成 `markers/index.json` + 每层一个文件；默认可见图层打包后仅 ~67KB gzip，隐藏层（地形/资源）首次勾选时再加载；**每 30 分钟**（对齐 :00/:30）刷新一次索引，**每天 20:00–21:00 每 30 秒**刷新一次（与服务器同步节奏一致），只重新拉取时间戳变化的图层（以上为 `/tracker` 自研页；首页原站前端自带每 ~5s 轮询 markers/warzone）
  - 瓦片 WebP 化（单张约 39KB，原 PNG 约 77~113KB）；动态数据（tiles/markers/warzone/history/tactical）统一 no-cache + ETag 校验，避免浏览器缓存导致不刷新看不到最新数据；/vendor/ 与带 hash 的 /assets/ 由 nginx 直出并缓存 30 天；nginx gzip 覆盖 `text/javascript`（leaflet.js 144KB → 42KB）
  - 首屏先加载瓦片，等地图 `load` 后再拉 layering 数据；去掉面板 `backdrop-filter`（避免拖动地图时每帧重算模糊）
- 玩家数据：WebSocket `/ws` 快照 + 增量；只显示每位玩家最新位置，地图上小球点常驻只显示名称，**点击小球**弹出的气泡才显示名称 + 坐标（实时更新）；不画历史轨迹；右侧玩家列表点击定位，带玩家 ID 搜索框
- 手机端适配（`max-width: 720px`）：玩家列表改为底部抽屉，默认收起，右上角「玩家 N」按钮展开，带遮罩/关闭按钮，点玩家自动收起并定位；图层面板默认折叠；隐藏鼠标坐标条

## 服务器（120.46.205.192）

部署目录 `/srv/simmc-track/`：

| 路径 | 说明 |
|---|---|
| `app.py` | FastAPI 后端：`POST /api/position`、`GET /api/positions`、`GET /api/health`、`GET/POST /api/layer-prefs`、`WS /ws`、`/api/admin/*` 管理接口（需 `X-Admin-Token`）；内置定时任务每 2 小时自动清空历史坐标 |
| `sync_map.py` | 地图镜像：从 `http://texture.simpfun.cn:44565` 同步瓦片（转 WebP）、`settings.json`、`markers.json`（拆分为 `markers/*.json`）、注册图标、原站前端静态资源（含 worker）、`warzone.json`、历史快照 `history/`、战场数据 `tactical/`；ETag 增量，并发下载 |
| `auth_server.py` | 认证 + 战略板后端（FastAPI + MySQL，127.0.0.1:44568） |
| `schema.sql` | MySQL 建表 SQL（`users` / `sessions` / `drawings` / `drawing_logs`） |
| `auth-web/login.html` | 登录/注册/QQ 官方授权绑定页面（`/login`） |
| `orig-web/` | 原站前端镜像（`index.html`、`assets/`、`favicon.ico`）+ 注入的 `simmc-tracker.js` 与 `simmc-board.js` |
| `orig/simmc-tracker.js` | 仓库源码：注入原站首页的玩家追踪脚本（按角色决定是否连 WS） |
| `orig/simmc-board.js` | 仓库源码：注入原站首页的登录用户条/权限 UI/战略板绘制/管理面板 |
| `data/auth-db.json` | MySQL 连接配置（chmod 600，不在仓库内） |
| `data/qq-oauth.json` | QQ 互联 OAuth 配置（app_id / app_key / redirect_uri，chmod 600，不在仓库内） |
| `mapdata/tiles/` | 瓦片（`minecraft_overworld/{z}/{x}_{y}.webp`，约 1375 张 / ~80MB）+ `markers/` + `settings.json` + `warzone.json`（3.1MB） |
| `mapdata/history/` | 历史快照镜像：`minecraft_overworld/index.json` + `blobs/*.json.gz`（506 个快照 / 1531 个块 / ~111MB） |
| `mapdata/tactical/` | 战场回放数据镜像：`minecraft_overworld/index.json` + `kills/*.json` + `tracks/*.json.gz`（162 小时 / ~146MB） |
| `mapdata/images/` | 21 个注册图标 + `clear.png`、`icon/player.png`、`icon/*-cube-smol.png`、`armor/0-20.png`、`health/0-20.png` |
| `data/positions.db` | SQLite 坐标历史（每 2 小时自动清空一次，每 2 小时整点：00:00 / 02:00 / … / 22:00，服务器本地时间） |
| `data/layer-prefs.json` | 网页图层勾选设置（服务器端保存，所有人共享） |
| `data/blocked-users.json` / `data/admin-token.txt` | 被删除用户的忽略名单 / 管理接口 token（不出现在前端） |
| `venv/` | 后端 Python 虚拟环境（fastapi / uvicorn / websockets / pillow / pymysql / cryptography） |
| `deploy/` | systemd 与 nginx 配置 |

- systemd：`simmc-track.service`（uvicorn `127.0.0.1:44567`，约 35MB 内存，`MemoryMax=256M`）；`simmc-auth.service`（uvicorn `127.0.0.1:44568`，约 35MB 内存，`MemoryMax=160M`）；MySQL 8 `mysql.service`（本机 3306）
- 自动清理历史 ID：后端 `auto_clear_loop` 每天偶数整点（00:00、02:00、…、22:00，CST）调用 `clear_all()` 清空数据库并广播 `clear-all`，在线客户端 1 秒内会重新上报自己的位置，离线/历史 ID 随之消失；不改动 `blocked-users.json` 忽略名单，日志记录 `[auto-clear] cleared N position rows`
- nginx：`/etc/nginx/sites-available/simmc-track` 监听 44566；`= /login` 返回 `auth-web/login.html`；`/auth-api/` 反代 44568；`= /_auth`（internal）调用 `44568/auth-api/nginx-auth` 作为 `auth_request`；`= /`、`= /index.html`（以及 `/tracker`）需通过 `auth_request` 否则 302 `/login?next=%2F`；`/tiles/`（含 `.png → .webp` 重写）、`/history/`、`/tactical/`、`/images/`、`/assets/`、`/vendor/` 直读静态文件（动态数据 no-cache）；`/tiles/players.json` 反代到 44567 动态生成（成员校验）；`/api/`、`/ws` 反代 44567；`/downloads/` 404；开启 gzip
- cron（`crontab -l`）：
  - `*/30 * * * *`：每 30 分钟同步一次
  - `0 20 * * *`：启动 `/srv/simmc-track/venv/bin/python /srv/simmc-track/sync_burst.py`，在 20:00–21:00 内每 30 秒非阻塞触发一次 `sync_map.py`（`sync.lock` 保证重叠时跳过）
  - 命令均为 `/srv/simmc-track/venv/bin/python /srv/simmc-track/sync_map.py >> /var/log/simmc-track-sync.log 2>&1`（首次全量约 3.5 分钟；之后增量约 15~35s，包含历史/战场新文件只下载缺失项）
  - `sync_burst.py` 的触发日志与 `sync_map.py` 输出都写入 `/var/log/simmc-track-sync.log`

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
- 地图瓦片 / 图层 / 战区 / 历史 / 战场数据每 30 分钟同步一次，每天 20:00–21:00 每 30 秒一次；上游更新（含新增战区、新快照、新战场小时数据）常规时段最多延迟约 30 分钟、20:00–21:00 时段最多延迟约 30 秒（也可手动跑 `sync_map.py` 立即刷新）
- 历史快照切换到旧时间点要拉取十几~二十几个 gzip 块（合计约数 MB），需等待几秒；原站同样如此
- 服务器磁盘：地图数据合计约 340MB（tiles 80M + history 111M + tactical 146M + orig-web 0.4M），当前剩余约 2.6GB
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
   ├─ app.py / sync_map.py / sync_burst.py / auth_server.py / schema.sql / requirements.txt
   ├─ auth-web/login.html         登录/注册/绑定 QQ 页面
   ├─ orig/simmc-tracker.js       注入原站首页的玩家追踪脚本
   ├─ orig/simmc-board.js         注入原站首页的战略板与权限/管理面板
   └─ deploy/                     simmc-track.service / simmc-auth.service / nginx-simmc-track.conf
```
