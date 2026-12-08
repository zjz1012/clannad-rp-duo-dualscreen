# CLANNAD remake · 双屏移植（Retroid Pocket Duo Lite Plus）

给 [MuRongxin/CLANNAD-remake](https://github.com/MuRongxin/CLANNAD-remake)（Rust + wgpu + winit 的安卓移植）
加一块下屏：**上屏玩游戏，下屏读文字**。仓库里只有补丁和实测笔记，**不含游戏本体、不含任何官方素材、不含编好的 APK**。

## 结论先说

双屏方案在真机上成立，难度比预想低——因为下屏**只需要文字，不需要像素回读**（对比 rp-duo-dev-notes 里那些要 blit 画面的项目）。

| 项 | 结果 |
|---|---|
| 副屏独立 display | ✅ displayId=2，1280×960，`FLAG_PRESENTATION`，`canHostTasks=false` |
| `Presentation` 挂载 | ✅ 一次成功，无需试错 |
| 副屏抢焦点导致主屏停帧 | ✅ 已规避（`FLAG_NOT_FOCUSABLE`） |
| 主屏输入/渲染 | ✅ 触屏可翻页，未判 occluded |
| 生命周期 | ✅ HOME 收回、回前台重挂，画面逐字节一致 |
| 进剧情 | ⏸ 卡在原版资源（`original_audio.ready` 硬门禁） |

截图见 [`shots/`](shots/)。

## 设备实测数据

一次问清，后面都靠这些数字：

| 项 | 值 |
|---|---|
| 型号 | `Retroid_Pocket_Duo_Lite_Plus`，product `sun` |
| 系统 | Android 16 / SDK 36 / arm64-v8a |
| 主屏 | displayId 0，物理 1080×1920，rotation 90 → 逻辑 1920×1080，density 369 |
| 副屏 | **displayId 2**，1280×960（4:3），density 320 |
| 副屏 SurfaceFlinger 物理 id | `4630946897629354131`（HWC display 3，port 147） |
| 默认占用者 | `com.android.launcher3/.secondarydisplay.SecondaryDisplayLauncher` |

## 补丁做了什么

[`patch/dualscreen.patch`](patch/dualscreen.patch) — 11 个文件：

| 文件 | 作用 |
|---|---|
| `src/dualscreen.rs` | 新增。`Panel` 快照（serde）+ `Cmd` 语义指令 + JNI 出口 |
| `src/ui/dualscreen.rs` | 新增。从 `node`/`choice_options`/`focused` 压快照 |
| `src/runtime.rs` | 20 Hz 推送面板、指令 drain、`subscreenCommand` JNI 入口 |
| `packaging/android/Subscreen.java` | 新增。`Presentation` + `PanelView`（纯代码建 View） |
| `packaging/android/GameActivity.java` | 挂载/销毁副屏、`updateSubscreen`、拦手柄 |
| `build.rs` | `strip_prefix` 剥 `\\?\` 前缀（否则「原版音频不得进包」检查静默失效） |
| `packaging/android/build.py` | Windows 主机适配：`.cmd`/`.bat` 调用、预编译 helper 复用 |
| `packaging/android/assets.py` | WebP 编码 Pillow 回退 |

设计取向：副屏**什么都不做**——不参与剧情推进、不持有游戏状态，只把 Rust 每帧推来的一份 JSON 画出来，
再把点击翻成语义指令送回去。副屏挂了不影响上屏。

## 复现

```bash
# 1. 上游（稀疏检出即可，全量 18GB 里 84% 是剧本 JSON、15GB 是测试夹具）
git clone --filter=blob:none --sparse https://github.com/MuRongxin/CLANNAD-remake.git
cd CLANNAD-remake && git sparse-checkout set --cone src assets packaging build.rs Cargo.toml

# 2. 打补丁
git apply /path/to/dualscreen.patch

# 3. 本机 core.symlinks=false 时，PNG 符号链接会被写成文本，要先展开
python scripts/materialize_symlinks.py

# 4. 构建（Windows 必须显式给这两个 env，默认会去找不存在的 ~/android-sdk/ndk）
export ANDROID_HOME="C:/Users/<you>/AppData/Local/Android/Sdk"
export CLANNAD_PREBUILT_AUDIO_HELPER="/path/to/dir-with-libclannad_op_audio.so"
python packaging/android/build.py --debug-key
```

`CLANNAD_PREBUILT_AUDIO_HELPER` 目录里要有三件 LGPL 合规产物：`libclannad_op_audio.so`、
`COPYING.LGPLv2.1`、`ffmpeg-8.1.4.tar.xz`。`scripts/harvest_helper.py` 可以从官方 7z 分卷里取出来
（分卷 concat 成完整 7z → 取出 APK → 从 APK 随机访问取 .so，**不需要全解压**）。

## 踩过的坑（都在 [`notes/`](notes/) 里有完整记录）

真机上炸的两个 bug 都是自己写的：

1. **启动即闪退** —— `Subscreen` 被写成 `GameActivity` 的字段初始化，字段初始化跑在 `onCreate()` 之前，
   里面 `getSystemService(DISPLAY_SERVICE)` 直接抛
   `IllegalStateException: System services not available to Activities before onCreate()`。
2. **按 HOME 后副屏留残帧** —— `stop()` 只挂 `onDestroy`，而 HOME 不销毁 Activity。取证方式：
   回桌面前后各截一次副屏，**md5 完全相同**。改成 `onPause → suspend()` / `onResume → resume()`。

工具链坑：

- `screencap -d` 要的是 **SurfaceFlinger 物理 id**，不是逻辑 displayId（传 0 或 2 都报 invalid）
- MSYS 会把 `/sdcard/x.png` 改写成 Windows 路径 → `export MSYS_NO_PATHCONV=1`
- **APK 总字节数不能当「是否重新构建」的判据**：dex 52784→53540 时总大小一模一样（差异被 zip 对齐吸收）
- 诊断日志用 `Log.e`；Rust 侧上游根本没有日志框架（无 `log`/`android_logger` 依赖）

## 待办

- 拿原版资源跑通剧情，验证副屏真实面板（逐字露出、选项高亮、滚动历史）
- 只推摇杆是否能翻页 → 决定手柄通路是主路径还是兜底
- 原版音频门禁在 `runtime.rs`：`!original_audio.ready` 时丢弃所有输入，且只在 `View::Title` 跑 `ui.update()`

## 版权

CLANNAD © VISUAL ARTS / Key。本仓库只含补丁与文字结论，不含游戏本体或官方素材。

补充事实：上游 `MuRongxin/CLANNAD-remake` 当前**没有声明开源许可证**（仓库根目录无 `LICENSE`，
`Cargo.toml` 也没有 `license` 字段）。本补丁是对其源码的衍生修改，分发前请自行确认授权范围。
