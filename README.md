# 米游社签到助手

在 Windows 上用米游社 App 扫码登录，查看和领取《原神》《绝区零》《星布谷地》的国服每日签到奖励。支持手动签到，也可以指定每天的签到时间，设置完成后即可关闭窗口。

[下载 Windows x64 版](https://github.com/s2280771974/mihoyo-daily/releases/latest) · [详细使用说明](维护源码/README.md) · [查看源码](维护源码/)

![米游社签到助手主界面，展示三款游戏的签到卡片和每日自动签到设置](docs/preview.png)

## 快速开始

1. 在发布页的 **Assets** 中下载 `MihoyoDaily-Windows-x64.zip`，将整个文件夹解压到固定位置。保留 `_internal` 目录，双击 `米游社签到助手.exe`。无需安装 Python。
2. 点击「扫码登录」，用米游社 App 扫描窗口内的二维码。请核对登录请求，只确认自己发起的登录。
3. 点击「仅查询」查看今天的签到状态。在「签到设置」中选择游戏，再点「立即签到」即可领取当天尚未领取的奖励。默认包含所选游戏的所有绑定角色。
4. 如需定时领取，在「签到设置」里勾选「每日自动签到」，选择时间并保存。默认时间为本机 09:00。

## 自动签到怎样运行

- **错过设定时间**　Windows 任务计划程序会在当天稍后登录系统时再次检查。电脑全天关机、没有登录 Windows 或断网都可能漏签。程序不会消耗米游币补签。
- **换电脑或多台电脑使用**　每台电脑独立扫码、设置时间。程序会在提交前检查服务端状态，跳过已签到的角色。只需带走发行版 ZIP，请勿复制本机账号数据。
- **需要人工处理**　登录过期时重新扫码。遇到首次绑定或验证码时，请前往米游社 App 处理，然后用「仅查询」确认结果。

## 隐私与使用范围

这是非官方工具。请自行了解[米游社用户服务协议](https://www.miyoushe.com/planet/agreement)。服务接口可能调整，自动签到可能失败。

登录凭据、设置及签到记录由 Windows DPAPI 加密后保存在当前用户的 `%LOCALAPPDATA%\MiyousheDaily\profile.dat`。同一 Windows 用户下的其他程序仍可能解密这些数据。请勿在问题反馈中附上该文件、二维码、完整 UID 或登录凭据。

## 从源码构建

在 Windows x64 上安装 uv 后，从仓库根目录打开 PowerShell，依次运行以下命令。建议先确认测试通过，再执行最后一行。

```powershell
Set-Location -LiteralPath '.\维护源码'
uv venv .venv --python 3.12.13
uv pip install --python .venv\Scripts\python.exe -r requirements-lock.txt
.\.venv\Scripts\python.exe -B -m unittest discover -v
.\.venv\Scripts\python.exe -B build.py
```

构建结果在 `维护源码\dist\米游社签到助手\`。打包或迁移时保留整个目录。依赖版本见[锁定清单](维护源码/requirements-lock.txt)。

## 项目来源

部分登录、客户端和游戏配置代码改编自 [MiyoQian](https://github.com/Marchen-orz/MiyoQian/tree/4ebbbf1611da3d2276f32e369769a6ddb2ea65cd)，保留了[上游 MIT 许可](维护源码/miyouqian/LICENSE)。Qt、PySide6 等依赖见[第三方声明](维护源码/licenses/NOTICE.txt)及发行包中的 `licenses` 目录。界面插画为 AI 生成的非官方同人作品，游戏名称和角色形象的相关权利归各自权利人。
