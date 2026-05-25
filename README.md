# Batch Prompt2Image

把提示词批量生成 16:9 页面图片，并按顺序合并成 PPT 的小工具。

## 快速开始

1. 准备本地配置。

使用 Azure OpenAI：

```bash
cp config/gpt-image.config.example.json config/gpt-image.config.json
```

然后在 `config/gpt-image.config.json` 里填写自己的 `endpoint`、`deployment` 和 `api_key`。这个文件已被 `.gitignore` 忽略。

直接使用 OpenAI 官方 API：

```bash
cp config/openai.config.example.json config/openai.config.json
```

然后在 `config/openai.config.json` 里填写自己的 `api_key`，运行时加上 `--config config/openai.config.json`。

2. 准备 manifest，例如保存为 `output/demo_manifest.json`。

下面的示例直接摘取自 `input/` 中的连续页面，并仅做脱敏与通用化处理：删除个人、学校、具体身份等信息，保留原提示词的叙事密度、布局约束和视觉要求。

```json
{
  "output_dir": "output/demo_slides",
  "pages": [
    {
      "filename": "page_01.png",
      "prompt": "请绘制一张16:9宽屏PPT内容页，遵循统一模版规范：纯白背景，左上角深蓝色#1F4E8C加粗页面主标题“研究背景：树模型训练的数据困境”，标题下方一条横贯页面宽度的细横线，左侧约30%为深蓝实线，右侧约70%为极浅灰细线；主配色为深蓝#1F4E8C、浅蓝#DDE9F4、白与浅灰#888888，少量关键警示词或数字可用强调红#C0392B；不出现卡通图案、贴纸、艺术字、夸张3D效果。整页采用横向三栏递进结构，三栏视觉权重均衡，从左到右构成“模型需要完整数据 → 数据分散在不同机构 → 直接共享受法律约束”的完整因果链。第一栏标题为“① 树模型依赖完整数据”，栏顶绘制一棵简化决策树图标，主文强调“树模型的准确性高度依赖训练数据的完整性与质量，数据规模越大、特征维度越全，分裂阈值越精准、模型泛化能力越强”。第二栏标题为“② 数据分散在不同机构”，栏顶绘制多个机构节点和独立数据库图标，用虚线分隔象征数据孤岛，主文强调“现实中的数据以数据孤岛形式分散在不同机构，单一机构难以获得足够规模和维度的训练数据”。第三栏标题为“③ 数据明文共享受法律约束”，栏顶绘制红色禁止图标叠加在数据传输箭头上，主文用强调红写“直接共享原始数据将面临严格的法律法规处罚”。页面底部用一句深蓝色加粗短语点题：“数据完整性是模型精度的前提，但数据分散与法律约束让集中数据训练模型的路径不可行”。"
    },
    {
      "filename": "page_02.png",
      "prompt": "请绘制一张16:9宽屏PPT内容页，遵循统一模版规范：纯白背景，左上角深蓝色#1F4E8C加粗页面主标题“解决方案：基于MPC的树模型训练”，标题下方一条横贯页面宽度的细横线，左侧约30%为深蓝实线，右侧约70%为极浅灰细线；主配色为深蓝#1F4E8C、浅蓝#DDE9F4、白与浅灰#888888，不出现廉价装饰元素。核心论点是：安全多方计算（MPC）为隐私保护下的多方树模型训练提供可行路径，让多个机构能够在不暴露各自原始数据的前提下联合训练出统一的树模型。整页应以一张完整的“基于MPC的多方树模型训练”协同示意图作为视觉主体。示意图采用左右两区结构：左侧呈现n个数据持有方，用多个简化机构图标排列，每个机构图标下挂一个本地私有数据库图标，明确标注“本地私有数据”并配锁图标；右侧呈现一个中央的“基于MPC的多方树模型训练”过程区块，区块内并列展示MPC协议核心组件：安全比较、安全乘法、安全排序、安全除法。中央区块的输出箭头连接到一棵共同训练得到的树模型图标。左侧机构与右侧训练过程之间用多条蓝色箭头标注“秘密分享数据”。围绕主示意图，用一句深蓝色加粗短语作为顶部点题：“数据可用不可见——多方协同训练，不暴露任何一方原始数据”。"
    },
    {
      "filename": "page_03.png",
      "prompt": "请绘制一张16:9宽屏PPT内容页，遵循统一模版规范：纯白背景，左上角深蓝色#1F4E8C加粗页面主标题“两大核心挑战”，标题下方一条横贯页面宽度的细横线，左侧约30%为深蓝实线，右侧约70%为极浅灰细线；主配色为深蓝#1F4E8C、浅蓝#DDE9F4、白与浅灰#888888，少量关键警示词或数字可用强调红#C0392B。核心论点是：尽管理论上基于MPC的树模型训练为隐私保护提供了可行方案，但走向实用化仍面临两大相互交织的核心挑战——性能瓶颈与实现安全鸿沟。整页以左右双卡片并列对比作为主视觉，两个卡片视觉权重均衡。左侧卡片标题“挑战一：巨大的通信开销”，配一个简洁的网络通信瓶颈图标，卡片内说明树模型训练涉及大量安全排序与分裂标准计算，通信量可达数百GB至数TB，现有方案训练时间长；下方用醒目数字突出一个代表性大规模场景中“约12小时”的训练耗时。右侧卡片标题“挑战二：理论安全与实现安全的鸿沟”，配一个代码漏洞或裂缝图标，卡片内说明MPC协议虽有严格密码学安全证明，但从理论协议到工程实现极其复杂，细微编码错误可能导致灾难性后果；下方用两小行呈现两类典型漏洞：数据泄露漏洞与数值错误漏洞。两个卡片下方用一句深蓝色加粗短语点题：“性能瓶颈 + 实现漏洞——共同制约隐私保护树模型训练的实用化”。"
    }
  ]
}
```

3. 一键生成图片并合并成 PPT：

```bash
python3 run.py --manifest output/demo_manifest.json --output output/demo_slides.pptx
```

使用 OpenAI 官方 API 时：

```bash
python3 run.py --manifest output/demo_manifest.json --output output/demo_slides.pptx --config config/openai.config.json
```

只把已有页面图片合并成 PPT，不调用图片生成接口：

```bash
python3 run.py --image-dir output/demo_slides --merge-only --output output/demo_slides.pptx
```

## 示例效果

下面是几张中性内容的示例页面，展示生成图片大概会是什么样子。

![数据困境示例](docs/assets/example_data_dilemma.png)

![MPC 训练示例](docs/assets/example_mpc_training.png)

![两大挑战示例](docs/assets/example_challenges.png)

## 常用命令

单页生成：

```bash
python3 -m scripts.gpt_image --prompt "绘制 16:9 PPT 页面，标题为“概览”，包含三步流程图。" --output output/page_01.png
python3 -m scripts.gpt_image --prompt-file input/page_01_prompt.txt --output output/page_01.png
```

批量生成：

```bash
python3 -m scripts.gpt_image --manifest output/demo_manifest.json
```

检查提示词变更：

```bash
python3 -m scripts.prompt_sync --md input/prompts.md --output-dir output/demo_slides
```

合并成 PPT：

```bash
python3 -m scripts.merge_to_ppt output/demo_slides --output output/demo_slides.pptx
```

## OpenAI API 配置

OpenAI 官方 API 和 ChatGPT 网页版订阅是两套独立的计费与管理系统。也就是说，ChatGPT Plus / Pro 订阅不能直接“转换”为 API 额度；要调用 API，需要到 OpenAI Platform 创建 API key，并在 API 账户里添加付款方式或额度。

最简单的方式是把 API key 放在本地配置文件：

```json
{
  "provider": "openai",
  "model": "gpt-image-2",
  "api_key": "sk-...",
  "size": "2048x1152",
  "quality": "auto"
}
```

也可以不写入配置文件，改用环境变量：

```bash
export OPENAI_API_KEY="sk-..."
python3 run.py --manifest output/demo_manifest.json --output output/demo_slides.pptx --config config/openai.config.example.json
```

相关官方页面：

- OpenAI API Quickstart：创建并导出 API key：<https://platform.openai.com/docs/quickstart>
- OpenAI Image Generation：`gpt-image-2`、尺寸、质量等参数说明：<https://platform.openai.com/docs/guides/images/image-generation>
- ChatGPT 订阅和 API 计费关系说明：<https://help.openai.com/en/articles/8156019-how-can-i-move-my-chatgpt-subscription-to-the-api>

## 默认同步流程

如果不传 `--manifest`，一键脚本会默认读取 `input/prompts.md`，对比目标图片目录里的 `prompts.lock.json`，只生成新增、变更或缺失的页面，然后合并成 PPT：

```bash
python3 run.py --image-dir output/demo_slides --md input/prompts.md --output output/demo_slides.pptx
```

`input/` 和 `output/` 都已被 `.gitignore` 忽略，适合放本地提示词、生成图片和中间 manifest。

## 目录结构

```text
config/       配置文件模板与本地配置
docs/assets/  README 示例效果图
input/        本地提示词输入，默认忽略
scripts/      Python 包形式的脚本模块
output/       生成图片、PPT、manifest 等输出，默认忽略
```
