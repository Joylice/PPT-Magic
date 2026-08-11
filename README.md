# PPT 数字人汇报系统

> 基于 Python 的 Windows 桌面应用：上传 PPT → 自动生成讲解稿 → 数字人语音演讲

## 功能

| 功能 | 说明 |
|------|------|
| PPT 导入解析 | 支持上传 .pptx 文件，自动提取每页文字、表格、图表信息 |
| 讲解稿生成 | 调用 LLM (OpenAI 兼容) 为每页生成口语化讲解稿，可手动编辑、**单页重新生成** |
| 项目保存/打开 | 讲解稿 + 解析结果保存为 `.ppdh.json` 项目文件，下次直接打开继续；退出时自动提示保存 |
| 演讲模式 | 全屏播放，数字人头像 + TTS 语音播报 + 自动翻页（内嵌预览，无需外部 Office） |
| PPT 嵌入预览 | **LibreOffice 引擎**将每页导出为图片嵌入窗口，与演讲同步翻页（无需 Office） |
| 数字人 | Q版 2D 卡通头像：说话口型动画、开场挥手、翻页点头、思考动画 |
| TTS 语音 | edge-tts (微软免费)，13 种中文语音角色；**语速/音量可调、设置内一键试听** |
| TTS 优化 | 合成缓存（相同内容只合成一次）+ 下一页音频预取，自动翻页无等待 |
| 试听讲解稿 | 主窗口编辑区可对当前页讲解稿即时试听，播放中可一键停止 |

## 环境要求

> **必须安装 LibreOffice**（免费）：https://www.libreoffice.org/download/
> 本系统**不依赖 Microsoft Office**。未安装 LibreOffice 时，PPT 预览自动降级为文字摘要，其余功能正常。

## 快速开始

### 1. 安装依赖

```bash
cd ppt_digital_human
pip install -r requirements.txt
```

### 2. 运行

```bash
python main.py
```

### 3. 配置

点击右上角"设置"：
- **OpenAI API Key**: 填入你的 API Key（不填则使用内置模板生成讲解稿）
- **API Base URL**: 支持自定义端点（兼容 Azure、国内代理等）
- **模型**: 默认 gpt-4o-mini，可改为 gpt-4o / deepseek 等
- **语音角色**: 选择中文 TTS 声音，点击「试听」即时预览
- **语速 / 音量**: 滑条调节（-50% ~ +50%）
- **外部 PPT 放映**: 可选，演讲时同时用 LibreOffice/PowerPoint 打开全屏放映（默认关闭，使用内嵌预览）

## 使用流程

1. 点击「导入PPT」上传 .pptx 文件
2. 点击「生成讲解稿」自动为每页生成语音讲解词
3. 在右侧编辑区逐页编辑讲解稿（可「试听」效果、对单页「重新生成此页」）
4. 点击「保存项目」将讲解稿保存为项目文件（下次可「打开项目」继续）
5. 点击「开始演讲」进入全屏演讲模式
6. 演讲模式中：
   - `空格` = 播放/暂停
   - `←` `→` = 翻页
   - `Esc` = 退出

## 打包为 Windows 安装包

### 方法一：一键打包脚本

```bash
双击运行 build.bat
```

### 方法二：手动打包

```bash
# 1. 安装 PyInstaller
pip install pyinstaller

# 2. 打包 exe
pyinstaller ppt_digital_human.spec --noconfirm

# 3. 生成安装包（需安装 Inno Setup）
# 下载: https://jrsoftware.org/isdl.php
iscc installer.iss
```

输出：
- `dist/PPT数字人汇报系统/PPT数字人汇报系统.exe` — 可执行文件
- `dist/PPT数字人汇报系统_Setup.exe` — 安装包

## 项目结构

```
ppt_digital_human/
├── main.py                  # 主程序入口 + 主窗口 UI
├── presentation_window.py   # 演讲模式全屏窗口
├── config.py                # 配置管理
├── requirements.txt         # Python 依赖
├── build.bat                # 一键打包脚本
├── ppt_digital_human.spec   # PyInstaller 打包配置
├── installer.iss            # Inno Setup 安装包脚本
├── core/
│   ├── ppt_parser.py        # PPT 解析模块
│   ├── script_generator.py  # LLM 讲解稿生成
│   ├── tts_engine.py         # edge-tts 语音合成
│   ├── avatar.py            # 数字人 2D 动画头像
│   └── presenter.py         # PowerPoint COM 控制
└── assets/                  # 资源文件
```

## 技术栈

| 组件 | 技术 | 说明 |
|------|------|------|
| UI 框架 | CustomTkinter | 现代化深色 UI，无标准 tkinter 也可运行 |
| PPT 解析 | python-pptx | 提取文字、表格、图表元数据 |
| LLM | OpenAI API | 兼容 OpenAI 接口的任意 LLM |
| TTS | edge-tts | 微软免费 TTS，高质量中文语音 |
| 音频播放 | pygame | 跨平台 MP3 播放 |
| PPT 控制 | pywin32 (win32com) | COM 自动化控制 PowerPoint 演示 |
| 打包 | PyInstaller | 打包为单 exe |
| 安装包 | Inno Setup | 生成专业 Windows 安装包 |

## 系统要求

- Windows 10/11 (64位)
- Python 3.10+
- PowerPoint（可选，用于 COM 控制演示模式）
- 网络（使用 LLM 和 TTS 功能时需要）
