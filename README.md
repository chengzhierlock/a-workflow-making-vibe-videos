# 竖屏知识视频工作流

面向中文科技讲解的本地制作工具。用 JSON 写稿，先审来源和手机布局，再按镜头合成视频。发布由创作者手动完成。默认生成内部样片，不会自动上传。

## 从样片开始

在本仓库根目录运行。需要 Python 3.11、Node.js 18+、FFmpeg 和 FFprobe。Node 端安装 Playwright。可用已安装的 Chrome 指定 `CHROME_BIN`，也可安装 Playwright Chromium。需要可显示中文的字体。在线配音会向 Edge TTS 发送需要合成的口播，首次配音需联网。

```powershell
python -m pip install -r requirements.txt
npm install --no-save --package-lock=false playwright
npx playwright install chromium
python pipeline.py examples/quick.json --lint
python pipeline.py examples/quick.json --check
python pipeline.py examples/quick.json --preview
python pipeline.py examples/quick.json
python pipeline.py examples/deep.json
```

| 入口 | 用途 |
|---|---|
| `--lint` | 本地文案、数据、来源、素材检查，返回复核指纹，不配音 |
| `--check` | 合成或复用配音，生成时间轴、首尾帧、两张封面和逐镜手机界面预览 |
| `--preview` | 540×960、12 fps 快速预览 |
| 默认 | 1080×1920、30 fps 内部样片和完整资料包 |
| `--release` | 校验来源、授权说明、人工复核记录与发布字段后生成独立发布包 |
| `--legacy` | 旧稿按原版式输出到 output/名称.mp4，沿用 [15 种皮肤](LEGACY.md)，同名会替换 |
| `--workers 3` | 1 到 8 个并发页面。内存不足时从 1 开始 |
| `--rebuild` | 强制重新渲染镜头。默认自动复用，仍接受 `--resume` |

默认从脚本文件名生成目录名，也可在 JSON 后传输出名。新版在 `output/名称_样片`、`名称_预览`、`名称_发布` 分开保存。每包提供成片、两张竖版封面、标题、简介、话题、置顶评论、口播稿、SRT、事实来源、质检报告和发布检查。重复导出同名同模式会更新其中的产物。建议用不同名称保存对照版。

## 每天如何使用

面向对话式助手的执行说明见 [AGENTS.md](AGENTS.md)。可以直接问“今天做什么”，让助手搜集、核对并推荐五个可拍的主题。也可以使用以下命令逐步操作。Python 工具负责结构、计算与渲染，选题判断、事实核验、创意写作、素材许可审查和最后看片由编辑或联网助手执行。

1. 初始化 `python desk.py init`。私有配置写入 `private/profile.json`，例如 `{"account":"我的频道","voice":"zh-CN-YunxiNeural","rate":"+15%"}`。稿件中的同名字段优先。本地稿、统计和复核记录放在 private，避免提交账户与运营数据。
2. 可选用 `python desk.py feeds 订阅源HTTPS地址` 读取公开 RSS/Atom。原始线索写进 `private/线索.json`。补充一手来源、核对日期、目标受众、题目、开场和画面设计。参考 [候选示例](examples/topics.json)。`python desk.py rank examples/topics.json` 对照已有稿、已选题和历史作品去重，输出最多五条到 `private/候选.json`。示例为创作练习，不能当作实时热榜。
3. `python desk.py brief 1` 将选题转成私有初稿，已存在的同名选题不会覆盖。编剧补全口播、分镜、资料来源和发布字段。可参考 [短版](examples/quick.json) 和 [深度版](examples/deep.json)。
4. `python desk.py audit examples/quick.json` 生成审稿单。完成手机检查、试听、核对事实及授权后，由复核者执行 `python desk.py reviewed examples/quick.json 指纹 复核人 "核验过程和结论"`。这是一条人工复核记录，并不验证人员身份。只在实际通过后填写。文字、配音配置或引用的图片、视频、音乐变动后旧记录失效。指纹不覆盖外部网页更新和渲染器代码，重发前应重看。
5. `python pipeline.py examples/quick.json --release`。人工检查首尾帧、专有名词发音、字幕、证据和平台遮挡。含 AI 配音、生成画面等内容时按[抖音内容标识使用规范](https://trust.douyin.com/article/7151778480801102)主动声明。示意动画与实测素材需清楚区分。
6. 每条作品发布后在 24 和 72 小时记录同口径指标。按 `private/抖音数据.csv` 表头填写或映射导出的数据，UTF-8 编码，窗口填 24 或 72，时长用秒，百分比填 35% 或 0.35，不可用指标留空。执行 `python desk.py import private/抖音数据.csv`，同一作品 ID 同窗口重复导入会更新记录。用 `python desk.py stats` 查看分组中位数和评论线索。没有真实数据时不虚构结果，也不会自行登录或定时抓取后台。

### 编辑取舍

| 栏目 | 试验占比 | 建议时长 | 需要回答的问题 |
|---|---:|---:|---|
| AI新鲜事 | 50% | 40–70 秒 | 能解决谁的什么问题 |
| AI到底怎么做到的 | 30% | 60–120 秒 | 哪个原理可以演示 |
| 科技背后的生意 | 20% | 90–180 秒 | 成本或收益由谁承担 |

候选评分顺序为时效、用户价值、可视化、证据、差异度，各 0 到 5，权重 4、5、4、5、2。每栏至少有三条含完播率和涨粉数据的 72 小时样本才会参与调整。以栏目内“涨粉率 × 100 + 完播率”中位数和跨栏中位数的差值乘 5，最多加减 4 分。它只是本地编辑试验，不代表平台排序机制。

## 稿件和画面

新版每个 `shots` 条目使用 `title`、`narration`、`kind`，可补充 `label`、`note`、`values`、`sources`。口播建议用单句数组，每句排成一镜。旧 `slides` 自动按句拆分，原皮肤需显式选择旧版。中英型号、小数和单位优先保持完整，句内时间按文本长度估计。用竖线 `|` 指定字幕切点，逐镜 `speak` 或全局 `pronounce` 校正读音，不改变显示文字。短于四字的相邻碎句可能合并。

| kind | 配置 |
|---|---|
| photo | image 填 assets 内相对路径，focus 为百分比坐标，如 [50,35] |
| video | video 填浏览器可解码的本地实录路径，offset 为起始秒数，实录静音，长度应覆盖镜头 |
| bars | values 为一至五条 {"label":"名称","value":12}，口径和单位写在标题 |
| count | values 为整数、单位、解释三项 |
| type / layers / code | 大字对比最多三项，分层解说最多四项，代码最多三行 |
| flower / speed | 花瓣填色和转速示意，参数见样稿 |
| wave / window / waves | 示意波形、重叠窗口和叠加，非录音实测 |

`sources` 使用唯一 id、title、type、claim、url、date（核对日期 YYYY-MM-DD）。分镜引用来源 id 数组。示意、自测和观点可省略网址，仍需交代证据和范围。需要校验算术时在镜头加入 `"calculations":[{"quantity":45,"unit":0.3,"total":13.5}]`。规则只覆盖常见错误，不能替代逐项事实核对。

## 运行与维护

- `_work/v2-名称/` 保存时间轴、带抖音界面模拟的 phone-N.jpg、首尾帧和编码中间件。界面为近似遮挡示意，最终以手机端为准。预览和成片共用 Canvas 时钟。声轨采用人声触发的背景音乐压低和两遍响度处理，工程目标约 −16 LUFS。
- `music` 相对仓库根目录，或在非发布模式使用 `--music`。没有配乐时按每期稿件生成伴奏。支持 `FFMPEG_BIN`、`FFPROBE_BIN`、`CHROME_BIN` 和 `NODE_MODULES`。更换系统字体或浏览器后使用 `--rebuild` 或更换 `RENDER_REV`。
- `python desk.py assets` 生成私有素材索引。`python desk.py cache --days 30` 只统计过期项，附加 `--prune` 才清理新版散列命名的镜头和语音缓存。请在没有生产任务运行时使用。不清理旧项目帧目录或成片。
- `python -m unittest discover -s tests -v` 运行单测。PowerShell 设置 `$env:STUDIO_E2E='1'` 后再运行可增加实录、图片、图表、封装、增量复用和旧版实测。集成测试由 FFmpeg 生成测试音，不调用在线配音。
