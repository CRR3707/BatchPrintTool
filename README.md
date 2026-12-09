# 批量打印工具-By CRR

**批量打印 PDF / Word / Excel，完全免费，无广告。**

如果你经常要一次打印大量发票、合同、报表，不想逐份打开文件、反复设置页码，也不想为了一个打印功能开通会员、看广告或安装一堆捆绑软件，这个工具就是为你准备的。它支持批量添加文件、逐份设置页码和份数、为不同文件保存不同的打印配置，并提供一张多页、小册子、双面、灰度、纸张和页边距设置，打印前可以直接预览效果。

免安装、单文件，文档全部在本机处理，不上传网络，也不需要登录账号。

`批量打印` · `完全免费` · `无广告` · `免安装` · `本机处理`

已打包文件：`dist\BatchPrintTool.exe`，双击即可运行。

GitHub 下载：[下载最新版 BatchPrintTool.exe](https://github.com/CRR3707/BatchPrintTool/releases/latest/download/BatchPrintTool.exe)

当前版本：**v1.1.1** · [版本更新记录](CHANGELOG.md)

## 界面截图

### 批量打印主界面

![批量打印主界面：文件队列、逐文件打印配置、右侧打印预览](docs/main-window.png)

### 打印设置与预览

![打印设置：一张多页、页面顺序、打印配置、上一文件/下一文件、双面预览](docs/settings-preview.png)

## 功能

- 批量添加文件或文件夹，逐份设置“打印页面范围”和“份数”
- PDF 直接渲染；Word/Excel 调用本机 Office 或 LibreOffice 转为 PDF 后预览、打印
- 每张纸可打印多页：页数、列数、行数可自由设置
- 六种页面顺序：从左到右、从右到左、从上到下、从下到上、两种蛇形
- 支持双面打印、逐份打印、小册子对折、装订方向、正反面分批
- 纸张大小、方向、页边距、缩放、灰度、边框、相反页序
- 打印内容可选“文档和标注 / 仅文档”，支持自动居中和自动旋转
- 真实纸张预览，显示 N-up 排版、双面正反、小册子折线
- 设置可应用到全部文件、指定类型（PDF/Word/Excel）或当前文档
- 可把当前打印设置保存为命名配置；文件列表最右侧每行可单独选择不同配置
- 打印设置页提供“上一文件 / 下一文件”按钮，切换文件时自动保存当前文件配置
- 文件列表右侧带打印预览窗，点击文件即可查看当前打印版式
- 支持简体中文 / English 界面切换，语言菜单位于“语言 / Language”
- 显示每个文件的打印状态、总页数、预计耗纸量；失败文件不阻塞后续文件

## 语言切换

顶部菜单选择 **语言 / Language**，可切换 **简体中文** 和 **English**。切换后按提示重启即可生效；语言设置保存在工具目录的 `BatchPrintTool.ini`，目录不可写时使用 `%APPDATA%\BatchPrintTool\settings.ini`。

## 运行源码

在 `batch_print_tool` 目录中：

```powershell
cd E:\TEST\pdf-manage-1.3.3\batch_print_tool
..\.venv\Scripts\python.exe main.py
```

也可以直接双击 `run_dev.bat`。

## 打包免安装 exe

先安装打包工具：

```powershell
..\.venv\Scripts\python.exe -m pip install pyinstaller
```

然后双击 `build.bat`，或执行：

```powershell
cd E:\TEST\pdf-manage-1.3.3\batch_print_tool
.\build.bat
```

输出文件：

```text
batch_print_tool\dist\BatchPrintTool.exe
```

把这个 exe 复制到任意可写目录即可运行，不需要安装 Python。

## Word / Excel 说明

Word/Excel 的预览和打印依赖本机安装：

- Microsoft Office（Word / Excel），或
- WPS Office（兼容 COM），或
- LibreOffice

转换在独立子进程中完成，即使 Office 崩溃也不会拖垮主界面。若本机没有任何可用的转换器，工具会提示先另存为 PDF 再添加。

## 使用

1. 点“添加文件…”或“添加文件夹…”，选择 PDF/Word/Excel。
2. 在列表中修改每份文件的打印页面范围和份数。
3. 点“批量打印设置…”，选择纸张、方向、每张页数、双面等，右侧核对预览；预览顶部可用“上一文件 / 下一文件”切换文件。
4. 主窗口文件列表右侧会跟随当前行显示打印预览，可直接点击不同文件快速核对。
5. 选择“应用于：全部文件 / 全部 PDF / 全部 Word / 全部 Excel / 当前文档”，点“确定”。
6. 勾选要打印的文件，点“开始打印”。

## 打印配置

在“批量打印设置…”顶部可把当前设置保存为命名配置（保存配置…），也可选择、删除已有配置。配置保存在工具所在目录的 `BatchPrintTool.profiles.json`；若该目录不可写，则保存到 `%APPDATA%\BatchPrintTool\print_profiles.json`。

文件列表最右侧的“打印配置”下拉框可以给每个文件单独选择配置。选择后只替换该文件的打印版式、纸张、双面等设置，文件的页码范围、份数和状态保持不变。在打印设置页用“上一文件 / 下一文件”切换时，会同步载入该文件自己选中的打印配置。

## 限制

- Windows x64。
- Word/Excel 的最终版式取决于本机 Office/LibreOffice 的转换结果。
- “隐藏页面背景”这类需要拆分层面的选项未提供。
- 打印仍依赖 Windows 打印机驱动；打印前建议先用 1～2 页试打。
