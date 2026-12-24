# 与安时册 · EONEST

<p align="center"><img src="static/img/logo.png" width="120" alt="EONEST"></p>

一个可以完全自己部署的「两个人的私密空间」App：消息、相册、位置、一起听、配对码、桌面小组件，
后端是 FastAPI + SQLite 的单文件服务，前端是不需要构建的单页 JS，安卓端是原生外壳 + WebView，
自带管理后台和一键出包。


此软件的后端语言是Python，前端是Java  前端用的是html界面所以前端表现不是很好 如果你有时间的话可以把前端改为原生界面 喵~
此软件仅开源没有提供服务，所以普通用户需要一台nas或服务器，服务器不需要太多的算力，主要是储存空间需要大一点，主要看个人使用
作者比较懒，而且分手后也不使用此软件了，里面有很多功能都没有完善，还需要打磨，作者也只不过是一个16岁的高中生罢了，如果有比较厉害的可以尝试修改源码，如果没有能力的用户也可以在  https://yascyhfk.haoche.icu  这个网站上提交用户反馈，我看到了都会改的，只不过可能没有那么及时 喵~
希望可以帮助到更多情侣吧，此源码会保持更新注意定时查看githup仓库哦 喵~


**先说清楚**：这个项目只开源、不提供服务，想用得自己有一台 NAS 或服务器（算力要求低，存储要大）。
功能还在打磨，前端是 HTML 界面不是原生，有时间的话可以自己改成原生。

> **本项目不内置任何服务器地址。** 装好之后第一件事是填你自己的域名，见下面的「第一次使用」。

## 它有什么

**两个人的空间**
- 邮箱注册 / 登录 / 找回密码（邮箱验证码可选，后台可关）
- 流动配对码：每 2 小时自动换一次，配对后绑定成「我们」
- 未配对时的倒计时文案，后台可自定义

**日常功能**
- 消息：文字、图片，进出留言
- 相册：应用内拍照 / 选图，上传后两个人共享
- 位置：上报与地图展示，地图源可在后台配（高德 / 自建瓦片 / 只显示坐标）
- 一起听 / 一起看：音乐源与视频源都可自定义
- 公告、版本更新：后台发版，App 内检查更新并直接下载安装
- 桌面小组件 ×3（Android 原生 RemoteViews）
- 深色/浅色/跟随系统，玻璃质感主题

**管理后台**（`/admin`，默认只绑 127.0.0.1:8001）
- 用户、内容、反馈、日志、邮件、数据导出与清除
- **App 直连地址**：增删、排序、测速；排第一的就是主线，也可以一键「设为主线」
- **一键生成安装包**：拿当前主线地址重签一个 APK 直接下载，不用重新编译工程
- 签名材料、模板包、生成记录都在后台可见

## 架构

```
                ┌────────────────────────────┐
  手机 App ───► │ api_server.py   端口 8000   │  /api/*  /static/*  /download/*
                │   FastAPI + SQLite(WAL)     │
                └──────────┬─────────────────┘
                           │ 同一个 eonest.db
                ┌──────────▼─────────────────┐
  浏览器   ───► │ admin_server.py 端口 8001   │  /admin/*（只给内网）
                └────────────────────────────┘
     共用 core.py：配置 / 日志 / 数据库 / 地址列表
```

前端 `ui/app/`：单页，无打包步骤，安卓外壳把它塞进 `assets/ui/` 用 WebView 加载，所以改完前端只要重新出包。
安卓外壳 `android/`：原生 Java + WebView + JS 桥（相机、相册、定位、通知、小组件）。

## 目录

| 路径 | 说明 |
| --- | --- |
| `core.py` | 公共层：DB 初始化、settings、日志、地址列表 |
| `api_server.py` | App 数据服务（8000） |
| `admin_server.py` | 管理后台（8001） |
| `apkgen.py` | 纯标准库的 APK v2 重签 + 改包内地址（后台出包用） |
| `templates/` | 后台页面（Jinja2） |
| `static/` | 后台样式与 logo；`static/dl/` 放安装包 |
| `ui/app/` | App 前端（index.html / app.css / app.js） |
| `android/` | 安卓工程：清单、资源、Java 源、`build.sh` |
| `data/` | 运行期数据：`eonest.db`、`static/`、`logs/`、`apk/`（不进 git） |
| `docs/` | [使用说明](docs/使用说明.md)（含作者须知）、[部署](docs/部署.md)、[接口速查](docs/接口速查.md) |

## 快速开始

```bash
git clone <this-repo> eonest && cd eonest
cp .env.example .env          # 改掉 EONEST_ADMIN_PASSWORD，至少 16 位
docker compose up -d --build
```

- 管理后台：`http://127.0.0.1:8001` → 用 `.env` 里的账号登录
- App 数据服务：`http://127.0.0.1:8000/api/health` 应返回 `{"ok":true,...}`

要让手机连上，用 Nginx / Caddy / frp / cloudflared 把 `8000` 暴露成 **HTTPS 域名**（自签证书也能用，但正式用请上真证书）。
**`8001` 永远不要暴露到公网。**

### 第一次使用（必须做）

1. 后台「系统设置 → App 直连地址」添加 `https://你的域名`，勾「设为主线」；
2. 出安装包：
   - 后台「生成安装包」→ 点「立即生成」，页面直接给下载地址；或
   - 本机 `android/build.sh` 编译（见下）；
3. 手机装包，第一次启动会弹「连接服务器」，填同一个地址即可（地址存在本机，后台改了会自动同步）。

> 服务端默认地址列表是空数组，代码里没有任何内置域名。`EONEST_ENDPOINT` 只是可选的预置手段。

## 自己编译 APK

需要 JDK 17+ 与 Android SDK（build-tools 35+、platform android-36）：

```bash
# 先准备自己的签名证书（只需一次；证书丢了就没法覆盖升级）
keytool -genkeypair -v -keystore my-release.jks -alias eonest \
  -keyalg RSA -keysize 2048 -validity 10000

export ANDROID_SDK=$HOME/Android/Sdk
export EONEST_KEYS=$PWD/my-release.jks
export EONEST_KS_PASS='你的口令'
./android/build.sh          # → android/build/signed.apk
```

不提供证书时脚本只产出未签名包，装不上，仅用于验证编译。

## 后台「生成安装包」需要什么

后台是拿一个**已经签好名的模板包**改造再重签的，需要两样东西放进 `data/apk/`：

| 文件 | 内容 |
| --- | --- |
| `eonest.jks` | 你的签名证书，**JKS 格式**（PKCS12 请先 `keytool -importkeystore -deststoretype JKS` 转一下） |
| `keystore.pass` | 证书口令，纯文本一行，无换行 |

模板包放在 `static/dl/`（容器里是 `/data/static/dl/`），命名 `eonest-r<版本号>.apk`，取版本号最高的那个。
生成的文件落在 `static/dl/gen/`，只保留最近 10 个，后台可下载可删除。

## 数据与备份

所有状态都在 `data/`：

- `eonest.db`（SQLite，WAL 模式，含 `-wal` / `-shm`）
- `static/img/`（上传的图）、`static/dl/`（安装包）
- `logs/`（按天切分，保留 14 天）
- `apk/`（签名材料）

备份直接打包 `data/`；恢复就是把 `data/` 放回去再 `docker compose up -d`。

## 安全须知

- 管理后台只绑 `127.0.0.1`，要远程进请走 SSH 隧道，别开公网端口；
- `.env`、`*.jks`、`keystore.pass`、`data/` 都已在 `.gitignore` 里，别手动传上去；
- 强烈建议全站 HTTPS，App 端地址也是 `https://` 优先；
- 数据库里存的是明文业务数据（消息、图片路径），运营者自己负责合规与告知。

## 许可

[MIT](LICENSE)。用、改、商用都可以，保留版权声明即可。
第三方依赖（FastAPI、uvicorn、Jinja2、segno 等）遵循各自许可。

## 版本

当前 `1.3.24`（`versionCode 154`）。版本号三处同步：`core.py`、`ui/app/app.js`、`android/AndroidManifest.xml`。
