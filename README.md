# City Arc Skill

把一座城市的器物、地标和人群，接在同一条转动的圆弧上。

![虚构海港 Vela 的六秒示例，瓷器、长桥、盐田和夜港依次向右转场](assets/vela.gif)

这是一套可在 Codex 中调用的中文技能，也可单独运行 Python 脚本。上面的动画由仓库内的程序绘制，展示了四种不同轮廓如何对齐。示例是虚构城市，制作真实城市短片时使用自己的照片或生成的底片。

## 在 Codex 中使用

将仓库克隆到 Codex 技能目录。私有仓库需要当前 Git 账号有读取权限。以下命令适用于 PowerShell、macOS 和 Linux 的常见终端。若已设置 `CODEX_HOME`，请使用其下的 `skills` 目录。

```sh
git clone https://github.com/zefengyang764/city-arc-skill.git "$HOME/.codex/skills/city-arc-skill"
```

在新会话中可以这样说。

> 用 $city-arc-skill 把这组照片做成泉州的城市圆弧短片。先看分镜和接缝，确认后做抖音竖版，圆弧往右转。

> 用 $city-arc-skill 延续已通过的分镜。把广场人群的弧线改成由头巾组成，保留音乐和其他镜头。

## 六秒试片

使用 Python 3.11 或 3.12，在仓库目录、已激活的虚拟环境中运行。示例无需联网取材。把 `../vela-trial` 换成空目录即可重复试验。

```sh
python -m pip install -r requirements.txt
python scripts/demo.py ../vela-trial
python scripts/arc.py proof ../vela-trial/plan.json ../vela-trial/proof
python scripts/score.py ../vela-trial/plan.json ../vela-trial/score.wav
python scripts/arc.py render ../vela-trial/plan.json ../vela-trial/film.mp4 --short 540
python scripts/verify.py ../vela-trial/plan.json ../vela-trial/film.mp4 --refs ../vela-trial/proof
```

正常结果是 4 个镜头、3 次右转、288 帧、6 秒，`verify.py` 输出 `PASS`。试片默认横屏。将计划中的 `aspect` 改成 `9:16`，改用新的审阅目录和成片名，去掉 `--short 540`，即可输出 1080×1920 的竖屏版。

## 制作自己的城市短片

| 要做的事 | 入口 |
|---|---|
| 整理参考图，决定每镜由什么构成圆弧 | [取材、构图与民俗细节](references/direction.md) |
| 给图片夹建计划，辅助测边，校对接缝和竖版取景 | [计划字段与完整命令](references/pipeline.md) |
| 沿用潮汕短片的节拍，重填自己的 30 张底片 | [37 秒时间模板](references/chaoshan-37s.json) |
| 让 Codex 接手当前进度 | [技能入口](SKILL.md) |

脚本负责静态底片的取景校正、转场、文字、配乐、导出和质量检查。轮廓候选需要看图核对，尤其注意高光、遮挡和人群。内置相机支持 CPU 和可选的 OpenGL 加速。写实底片的生成或局部精修由宿主提供的图像工具完成。仓库不含拍摄原图、原片、第三方字体或原配乐。
