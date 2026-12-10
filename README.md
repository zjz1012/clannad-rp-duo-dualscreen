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
| 进剧情 | ✅ 原版资源（Steam Siglus 版）四类核验全过 |
| 推摇杆翻页 | ✅ 能（修完后）；修之前是死的 |
| 副屏点击选项 | ✅ 点选项 → 剧情推进到对应分支 |
| 手柄按键 | ✅ A/B/X/Y/START/SELECT 均可（修完后） |

截图见 [`shots/`](shots/)。

## 关键结论：输入是这一路唯一真正的坑

`GameActivity extends NativeActivity`，输入通过 **InputEventReceiver → InputQueue → native**
直达 Rust，**完全绕过 View 的 `dispatch*` 通路**。这一点推翻了几个直觉上很合理的写法：

| 直觉写法 | 真机结果 |
|---|---|
| 重写 `dispatchGenericMotionEvent` 拦摇杆 | **从未被调用**（打了日志零输出），是死代码 |
| 重写 `dispatchKeyEvent` 处理手柄键 | 同上 |
| `input keyevent KEYCODE_ENTER` 应该能推进 | 到得了 winit，但 `logical_key` 是 `Character("\n")` 不是 `Named(Enter)`，被上游 `supported()` 滤掉 |

正确的接法是在 Rust 侧：winit 把 MotionEvent 转 `Touch` 时**保留了 `device_id`**。真机实测——

| 来源 | device_id | phase | location |
|---|---|---|---|
| 手指 | **-1** | Started / Ended | 真实触点 |
| 手柄摇杆 | **11** | **只有 Moved** | **归一化轴值**（推下 y≈0.9，推上 y≈-0.9，回中 0） |

于是轴向可以直接翻译成指令，复用副屏点击那条 `Cmd` 通路。推到位一条 Moved、回中一条 Moved，
所以「推一次 = 一句话」天然去抖，不需要计时器。

**十字键是例外，它连 x/y 都不给。** 这台手柄把 D-pad 报成 `ABS_HAT0X/Y` 两个 ±1 的轴，
而 winit 的安卓后端只读 `pointer.x()/y()`（摇杆轴），hat 两个轴被整条丢掉——表现就是
「十字键完全没反应」，而且它也不发 `KEYCODE_DPAD_*`，按键通路同样打不着。

所以另有一个极小的 winit 补丁 [`patch/winit-0.30.13-dpad.patch`](patch/winit-0.30.13-dpad.patch)：
合成 `Touch` 时把 hat 值补进坐标（`Pointer::axis_value(Axis::HatX/HatY)` 是公开 API）。
改完十字键和摇杆就是同一条路，区别只剩「谁更靠边」。

语义上分两层，避免把玩家的选择吞掉：

| 页面 | 十字键 / 摇杆 | 实现 |
|---|---|---|
| 标题 / 暂停 / 存档 / 设置 / **选项** | 移动光标 | 翻成 `ArrowUp/Down/Left/Right` 喂回 `ui.key_pressed`，和键盘同一个入口 |
| 选项态按 A | 确认当前高亮项 | 走 `key_pressed(Enter)` → 上游 `choice_key`；它要求先有焦点，推进键不会误选 |
| 剧情正文 | 上=历史、下/右=推进、左=回滚 | 原有语义 |

去抖用 220ms 时间窗口（收到回中立刻清零），不靠「必须看到回中」——那条事件会丢，
丢了就会吞掉下一推。实测开始画面入场动画期间的第一下也会被吞，属原作了的动画期输入屏蔽。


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
| 内置手柄 | `/dev/input/event8`，上报名 `Xbox Wireless Controller`（vendor 2022 / product 3002） |
| **十字键** | **`ABS_HAT0X/Y` 两个 ±1 的轴**，不是 `KEYCODE_DPAD_*` |

## 补丁做了什么

[`patch/dualscreen.patch`](patch/dualscreen.patch) — 23 个文件，外加
[`patch/winit-0.30.13-dpad.patch`](patch/winit-0.30.13-dpad.patch) 一个 33 行的 winit 改动：

| 文件 | 作用 |
|---|---|
| `src/dualscreen.rs` | 新增。`Panel` 快照（serde）+ `Cmd` 语义指令 + JNI 出口 |
| `src/ui/dualscreen.rs` | 新增。从 `node`/`choice_options`/`focused` 压快照 |
| `src/alog.rs` | 新增。零依赖直写 logcat（`__android_log_write`，必须 ERROR 级，这台 ROM 吞 Info/Debug） |
| `src/runtime.rs` | 20 Hz 推送面板、指令 drain、摇杆/十字键 `pad_command`、手柄键翻译、`subscreenCommand` JNI 入口 |
| `src/bindings.rs` | 修上游缺陷：Android 的 Enter 是 `Character("\n")`，原逻辑把它滤掉 |
| `src/lib.rs` | 挂 `alog` 模块 |
| `src/settings.rs` | `subscreen_reader` 开关 + `SubscreenTheme`（自动 / 固定雾蓝 / 夜间），随 `settings.json` 持久化 |
| `src/ui.rs` | `subscreen_reading()` 门禁：副屏真画出过一帧才隐藏上屏的对白与九键；选项另用 `subscreen_shows_choices()`，多要求「真有选项」 |
| `src/render/textures.rs` | 场景色相指纹：贴图首次上传时算一次（64×36 采样），按资源名缓存，之后零成本 |
| `src/render/textures/originals.rs` | 原版 G00 素材走的是另一条解码路径，指纹在这里补算 |
| `src/render/hd_art.rs` | `path()` 从 `cfg(debug_assertions)` 放开——生产包也要靠它反查资源名 |
| `src/render/original_art.rs` | `name_of()`：把 `Key { file, cut, face }` 换回 `BG001` 这种资源名 |
| `packaging/android/Subscreen.java` | 新增。`Presentation` + `PanelView`（纯代码建 View）：纸页版式、五项底栏、选项卡片、历史浮层、动态取色 |
| `packaging/android/GameActivity.java` | 挂载/销毁副屏、`updateSubscreen`、`subscreenReady`、生命周期收放 |
| `build.rs` | `strip_prefix` 剥 `\\?\` 前缀（否则「原版音频不得进包」检查静默失效） |
| `packaging/android/build.py` | Windows 主机适配：`.cmd`/`.bat` 调用、预编译 helper 复用 |
| `packaging/android/assets.py` | WebP 编码 Pillow 回退 |
| `tools/materialize_symlinks.py` | 展开符号链接（Windows 上 `core.symlinks=false` 时 PNG 会被写成文本） |
| `Cargo.toml` / `Cargo.lock` | `[patch.crates-io]` 指向 `vendor/winit`，并为 glyphon 加同一段 |
| `vendor/winit`（不随仓库分发） | 靠 `patch/winit-0.30.13-dpad.patch` 复现，只有 `platform_impl/android/mod.rs` 一处 |

设计取向：副屏**什么都不做**——不参与剧情推进、不持有游戏状态，只把 Rust 每帧推来的一份 JSON 画出来，
再把点击翻成语义指令送回去。副屏挂了不影响上屏。

## 下屏阅读层：纸页、动态配色、历史

版式按掌机真实像素排，不按网页示意缩放：顶栏 / 一张抬起的纸 / 底栏三段，
所有尺寸从 `min(宽, 高) / 480` 推出，1280×960 上 `1u = 2px`。正文 46px 宋体、日文副行 32px、
上一句 28px，全部落在纸内。

| 项 | 做法 | 为什么 |
|---|---|---|
| 上屏让位 | `Presentation.show()` **不算**挂上，要 `PanelView` 真画出第一帧才回传 `ready` | 有机型 `show()` 不抛异常但副屏不亮；只看「有没有副屏」就关字，玩家会失明 |
| 纸面颜色 | **固有色 × 环境光**：暖白纸乘上场景色相，再按层归一明度 | 第一版是「色相换成场景、饱和度明度钉死」，整屏一个色相一个明度，像盖了张彩色滤片 |
| 染色强度 | 跟着场景**本色浓度**走（最浓两成像素的平均饱和度） | 灰雨场不该被强行染成某个色相；夕阳和绿林才该真的把纸染暖 |
| 正文颜色 | 按对比度**反解**，正文 ≥8:1、次文字 ≥5:1 | 换任何色相都不会掉到可读性下限以下 |
| 色相来源 | 64×36 采样 → 取最浓的 20% 像素做圆周加权平均 | 直方图峰值会被大面积的蓝天吃掉；平均才像这张图的整体氛围，只取前两成则不会被灰路面拉平 |
| 换色过渡 | 420ms，只混纸与底栏 | 切场景时背景在淡入，纸「啪」一下跳色更显眼 |
| 面板态 | 冻结上一帧 + 遮罩 + 底栏只剩「返回」，遮罩与提示胶囊都取当前纸色 | 写死一层浅灰蓝，在绿纸和夜间主题上会是一块膏药 |
| 历史 | 下屏自绘浮层，16 条、可滚动（触屏拖 + 十字键/摇杆），上屏继续演 | 双屏的意义就是「上面演、下面翻」；只读，不跳转 |
| 主题 | 顶栏右上角一个圆点，点一下循环 自动 → 固定雾蓝 → 夜间 | 圆点里填的就是当前场景色相，既当图标又当色样；不想放在设置页里翻三层菜单 |

### 配色为什么改过一次

第一版「色相染纸」只把色相换掉、饱和度 0.10、明度 0.908 钉死，结果纸页 / 外围 / 底栏的相对亮度是 0.813 / 0.829 / 0.730——
纸页比它躺着的那块「桌面」还暗，屏幕读起来是**一整块色板**，纸根本没浮起来。改法不是调数值，是换模型：

```
纸色 = 纸的固有色（暖白 #FAF8F3） × 环境光（场景色相拉到 60% 饱和再按浓度往白里拉）
       再乘一个曝光，使这一层的相对亮度等于目标值
```

| 层 | 目标亮度 | 色浓度（相对） |
|---|---|---|
| 纸页 | 0.885（上缘）→ 0.855（下缘） | 0.030–0.075 |
| 底栏 | 0.800 | ×0.80 |
| 外围（桌面） | 0.735 → 0.665 | 0.140–0.220 |

三层靠**亮度**排序而不是靠色相区分，同时暗部天然更显色、亮面更接近白——
这是乘法自带的性质，也正是「有光」和「有色板」的区别。

真机采样（Retroid Pocket Duo Lite Plus / Android 16，副屏 1280×960，逐像素取样）：

| 场景 | 纸页 | 外围 | 底栏 |
|---|---|---|---|
| 黄昏放学路 | `#F4EEE7` | `#E7DBD1` | `#EFE6DD` |
| 夜街（深蓝） | `#F0EFEF` | `#DBDCE5` | `#E6E7EC` |
| 室内（暖木 + 蓝窗帘） | `#F5EEE8` | `#EADAD4` | `#F1E5DF` |
| 白色/雪景（低饱和） | `#F0EFED` | `#DBDDE2` | `#E6E7EA` |

冷色场景的纸页几乎不带蓝：纸的固有色本来就偏暖，冷光刚好把它拉回中性——
这正是「纸」该有的行为，蓝由外围去背。绿场景（105°）只做过模型预览：`#F1F3E9` / `#D7E2D0`。

正文一律近中性（饱和度 0.05），纸染色、字不变色——否则就成了「绿纸绿笔」。

## 实体键：剧情里是阅读操作，面板里必须退回键盘

手柄键在 winit 里根本认不出来（A/B/X/Y/START/SELECT 全落到
`Unidentified(Android(0x0060…))`），所以是自己按 keycode 翻译的。第一版**不分场合**地翻译，
于是存档页上按 A 会被翻成 `Action::Advance`——而那在存档页什么也不做，玩家手里按着 A 却没反应。

现在是两条路：

| 键 | 剧情里（`View::Play`） | 任何面板里 |
|---|---|---|
| A | 推进 / 确认选项 | `Enter`（选档、确认） |
| B | 先收历史浮层，没浮层才是菜单 | `Esc`（返回） |
| X / Y | 自动 / 快进（底栏同一格会高亮） | 无 |
| START | 面板（唯一该占上屏的低频操作） | `Esc`（返回） |
| SELECT | **下屏**历史浮层（和点底栏「历史」是同一件事） | 无 |
| 十字 ↑↓ | 浮层开着时滚列表，否则无 | 移动光标 |
| 十字 ← | 回看上一句 | 移动光标 |

浮层的开合是**声明式**的：`Panel` 里带 `hv`（期望状态）和 `hn`（序号），下屏只在序号变过时照做。
否则触屏刚点开、下一帧旧快照就会把它按回去。

## 复现

```bash
# 1. 上游（稀疏检出即可，全量 18GB 里 84% 是剧本 JSON、15GB 是测试夹具）
git clone --filter=blob:none --sparse https://github.com/MuRongxin/CLANNAD-remake.git
cd CLANNAD-remake && git sparse-checkout set --cone src assets packaging build.rs Cargo.toml

# 2. 打补丁
git apply /path/to/dualscreen.patch

# 2.5 十字键需要一份本地 winit（只改一个文件）
cp -r ~/.cargo/registry/src/*/winit-0.30.13 vendor/winit
rm -f vendor/winit/.cargo-ok vendor/winit/Cargo.lock
cd vendor/winit && patch -p1 < /path/to/winit-0.30.13-dpad.patch && cd ../..
cargo update -p winit --offline      # 让 Cargo.lock 指向本地路径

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

真机上炸的 bug 全是自己写的：

1. **启动即闪退** —— `Subscreen` 被写成 `GameActivity` 的字段初始化，字段初始化跑在 `onCreate()` 之前，
   里面 `getSystemService(DISPLAY_SERVICE)` 直接抛
   `IllegalStateException: System services not available to Activities before onCreate()`。
2. **按 HOME 后副屏留残帧** —— `stop()` 只挂 `onDestroy`，而 HOME 不销毁 Activity。取证方式：
   回桌面前后各截一次副屏，**md5 完全相同**。改成 `onPause → suspend()` / `onResume → resume()`。
3. **摇杆按键全是死代码** —— 见上文「输入是唯一真正的坑」。
4. **选项卡片看不出边界** —— 非激活底色 `0xFF152238` 与背景 `(10,20,36)` 几乎同色，两个选项
   看起来像两行普通文字。改成 `CARD(0xFF1B2C46)` + 描边，实测三档：背景 `(10,20,36)` /
   普通卡片 `(27,44,70)` / 按下 `(34,64,95)`。

工具链坑：

- `screencap -d` 要的是 **SurfaceFlinger 物理 id**，不是逻辑 displayId（传 0 或 2 都报 invalid）
- MSYS 会把 `/sdcard/x.png` 改写成 Windows 路径 → `export MSYS_NO_PATHCONV=1`
- **APK 总字节数不能当「是否重新构建」的判据**：三次构建里有两次总大小完全相同（差异被 zip 对齐吸收），
  必须比对 `classes.dex` 的 size/sha1 或 `.so` 内的字符串
- `input` 的 `-d` 在 **command 之前**：`input -d 2 tap x y`，放后面报 `Invalid arguments`
- 诊断日志用 `Log.e`：这台 ROM 会把 app 的 `Log.i` / `Log.d` 一起吞掉
- **Rust 的 `eprintln!` 在安卓上完全不可见**：stdout/stderr 不接 logcat。想取证只能走 Java 的 `Log.e`
  或 `alog`。排查色相指纹时绕了一大圈，最后靠 Java 侧打「收到的 hue」才定位
- 背景图有**三条互斥的贴图路径**：HD 包、内置 `assets/art`、原版 G00。指纹要三条都算，
  少一条就会出现「某些场景变、某些不变」
- 构建产物总字节数会因 zip 对齐而**巧合相同**（本轮连续三次都是 `2,372,237,521`），
  判断有没有打进去要 `grep` dex 里的方法名（如 `blendChrome`）

## 待办

- **单屏回退没有实测**：手上只有一台双屏机。代码路径是 `ready()` 恒 false、走上屏原样绘制，
  但这仍是推断。要验需要一台单屏安卓机
- **超长文本滚动未在真机触发**：CLANNAD 单句极短（实测最长 34 字），缩到 15u 仍放不下才会出现滚动条。
  逻辑已写（拖动优先于点击、换句复位），但没有真实用例
- **历史列表只读**：跳转到某一句要跨上游 `View::History` 的 rewind 动画（`begin_history_jump` 要求
  `view == History`、`history.rows` 已构建），留到下一版
- 场景色相在**转场期间**可能短暂沿用上一张图；影片、特效期也一样。影响是多几百毫秒的旧纸色

## 原版资源要求（实测）

`H:\SteamLibrary\steamapps\common\CLANNAD`（SiglusEngine Steam 版，全小写目录）直接可用：

| 资源 | 需要 | 实测 |
|---|---|---|
| 配乐 `bgm/*.nwa` | 51 | 51 ✓ |
| 音效 `wav/*.nwa` | 44 | 52（多 8 个，不会被 index） |
| 语音 `koe/*.ovk` | **191 个 bank** | 191，双向零差异 ✓ |
| 影片 | `mov/OP00_HIGH.wmv` | 只有 `op00.wmv` → 设备上 `cp` 一份即可（只校验音轨可解析） |

只推 `bgm/wav/koe/op00.wmv` 约 2.25GB；`g00/` 2.6GB 不必推（原版美术才用，默认重绘）。
核验会逐首核对帧数/采样率/声道，**Steam Siglus 版全部通过**。

## 发布物

| 物 | 体积 | 在哪 |
|---|---|---|
| `patch/dualscreen.patch` | 219 KB | 仓库里，代码改动都在这 |
| 完整可安装 APK | 2.37 GB | Release 分 10 卷（见下） |

APK 里 2.21 GB 是 `assets/standard-*.bin`（原版素材转出来的美术 bank，`ZIP_STORED` 不压缩），
真正改动的只有 `classes.dex`（73 KB）与 `lib/arm64-v8a/libclannad_remake.so`（184 MB）。
GitHub 单文件上限 100 MB、Release 单附件上限 2 GB，两个都过不去，所以拆卷放
[`v2.1.1-dualscreen`](../../releases/tag/v2.1.1-dualscreen)（私有仓库，只有自己能看）。

下载全部分卷后合并：

```bash
cat clannad-dualscreen-v2.1.1-arm64.apk.part* > clannad-dualscreen.apk
sha256sum clannad-dualscreen.apk
# 1f797fea920a9e036404d0cdd5bb2175a4702c5b62c9a43df60c7310b49c2f68
# 2,372,237,521 字节
adb install -r clannad-dualscreen.apk
```

签名是 Android debug keystore，**与官方 APK 不同**：机器上装着官方版要先卸载（存档会丢）；
覆盖安装本仓库之前的构建没问题（同签名）。单卷校验用 Release 里的 `SHA256SUMS`。

要自己产出同样的包：按下面「复现」跑一遍 `build.py --debug-key`，素材自备 Steam 版。

试过但**不成**的路：只发「dex + so」的 141 MB 载荷、再用脚本合进同版本 APK。
`zipfile` 重建 2.3 GB 包后 `zipalign` 直接打不开（`Unable to open ... for verification`），
`apksigner` 报 `offset + size > source size`（内部按 int32 算块长，条目偏移超过 2 GiB 就溢出）；
对照实验里官方包能正常重签，说明是「重建丢了每条的 `0xd935` 对齐 extra」而不是体积。
细节见 [`notes/2026-12-11.md`](notes/2026-12-11.md) 第四轮。

## 版权

CLANNAD © VISUAL ARTS / Key。本仓库只含补丁与文字结论，不含游戏本体或官方素材。

补充事实：上游 `MuRongxin/CLANNAD-remake` 当前**没有声明开源许可证**（仓库根目录无 `LICENSE`，
`Cargo.toml` 也没有 `license` 字段）。本补丁是对其源码的衍生修改，分发前请自行确认授权范围。
