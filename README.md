# LinPin

Ubuntu 24.04 GNOME Wayland 本地截图工具。应用菜单搜索 LinPin，或运行 `./run`。主窗口用 XWayland，截图和屏幕共享用 GNOME 桌面门户。无需 AI 服务或网络账号。

- Ctrl+1 启动系统截图，按提示选择区域并确认。Ctrl+E 打开本地图片编辑。
- 选择工具后拖动画笔、箭头、矩形、圆形、马赛克或裁剪区域。选择文字工具后单击画布输入，Enter 完成，Shift+Enter 换行，Esc 取消。再次点选文字即可修改，清空后确认可删除。橡皮擦按粗细恢复原图，碰到文字会清除整条标注，也会擦掉马赛克。保存前检查隐私遮挡。保存、复制和贴图时文字合并到图片，重新打开图片后无法单独编辑文字。与马赛克重叠的文字会合并到图片。用 Ctrl+Z 撤销，Ctrl+Shift+Z 重做。点击「原尺寸」查看原图，Ctrl+0 适应窗口。
- Ctrl+S 另存 PNG/JPEG，回车复制并最小化，切到目标应用按 Ctrl+V 粘贴。Ctrl+T 置顶贴图并最小化主窗口，拖动移动，滚轮缩放，双击关闭。退出主窗口会关闭贴图，退出前保存需要保留的图片。
- 点击「OCR 识别」在本机识别中英文，可修改识别结果后复制。长图建议先裁剪。
- Ctrl+L 滚动截图。授权共享目标窗口，优先选单个窗口。预览出现后拖框圈选正文，避开固定栏、滚动条和动画。保持窗口大小不变，每次向下滚动约四分之一屏，停顿半秒，观察完成按钮的高度计数。点按钮结束。重复内容、快速滚动可能导致错拼或漏拼。选区阶段按 Esc 取消。仅支持向下拼接。
- 可在 GNOME 设置的自定义快捷键中将 Ctrl+1 绑定到项目目录的 run --capture。其他快捷键在 LinPin 内生效。
- 屏幕共享期间最新一帧写入私有临时目录，结束时清理。OCR 临时图片退出时清理。异常终止可能残留临时文件。

- 截图和打开图片默认按 100% 原尺寸显示，Ctrl+0 适应窗口。画笔与橡皮擦的黄色圆圈显示作用范围，工具栏显示图片上的实际直径。使用文字工具按住已有文字拖动，Esc 取消移动。Ctrl+W 退出程序，未保存的编辑会丢失。

## 安装

在 Ubuntu 24.04 GNOME 上安装系统依赖

```bash
sudo apt install git python3 python3-venv python3-dbus python3-gi python3-pil gir1.2-gstreamer-1.0 gstreamer1.0-pipewire gstreamer1.0-plugins-base xdg-desktop-portal-gnome
```

安装 uv 后，在项目目录运行

```bash
uv venv --system-site-packages --python /usr/bin/python3
uv pip install -r requirements.txt
./run
```

## 开发环境

系统 Python 3.12 需有 dbus、gi、Pillow、GStreamer introspection、pipewiresrc、appsink，桌面需 GNOME Portal、XWayland。执行 `uv venv --system-site-packages --python /usr/bin/python3`，再执行 `uv pip install -r requirements.txt`。运行 `.venv/bin/python test_local.py` 测试编辑、撤销、剪贴板、贴图和模拟拼接，测试会写入桌面剪贴板。
