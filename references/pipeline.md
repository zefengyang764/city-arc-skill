# 计划与命令

## 运行位置

下列命令从技能根目录运行。将 `project` 换成用户项目的绝对目录，带空格的路径加引号。计划内部的素材、字体和音频路径都相对 JSON 所在目录。用 Python 3.11 或 3.12，推荐在独立虚拟环境中运行。脚本本地处理，FFmpeg 由 `imageio-ffmpeg` 提供。

```sh
python -m pip install -r requirements.txt
python scripts/arc.py init project/plates project/plan.json --aspect 9:16 --direction right
python scripts/trace.py project/plan.json project/trace-v1
```

已有计划从相应步骤继续。`init` 读取目录顶层的 JPG、PNG、WebP、TIFF，按文件名中的数字自然排序。每镜准备一张无透明区的底片。检查重复帧、异向照片、地名和镜头顺序。新建计划不带标题或音轨。

## 计划字段

下面的短例展示字段关系。文件名对应各自项目。`demo.py` 可生成带完整底片的可运行例子。

```json
{
  "aspect": "9:16",
  "direction": "right",
  "fps": 48,
  "turn": 0.52,
  "lead": 0.08333333333333333,
  "audio": "score.wav",
  "shots": [
    {
      "source": "plates/01.png",
      "duration": 1.75,
      "title": "茶海",
      "subtitle": "山城",
      "edge": [0.63, 0.52, 0.48, 0.53, 0.64],
      "portrait": {"center": 0.54, "width": 0.42, "caption": [0.46, 0.24]},
      "landscape": {"caption": [0.5, 0.23]},
      "ink": "dark",
      "turn": 0.56
    },
    {
      "source": "plates/02.png",
      "duration": 2.75,
      "title": "海湾",
      "edge": [0.58, 0.49, 0.45, 0.49, 0.58],
      "ink": "light"
    }
  ]
}
```

- `aspect` 选 `9:16` 或 `16:9`。切换版本时复制计划并更改该值，拍点和素材顺序共用。`direction` 用 `right` 或 `left`。`fps` 为 12 至 120 的整数，出片建议 48。`duration` 是秒，按累计秒数取整帧，避免逐镜累积误差。
- `turn` 是转场持续秒数，`lead` 是转场中心相对切点的提前秒数。默认提前 4 帧（48 fps）。转场占用现有节拍，必须覆盖切点并处在前后两镜中帧之间。推荐每镜至少 1 秒，转场 0.43 至 0.67 秒。上一镜可覆盖全局的 `turn`、`travel`（角位移 0.18 至 0.50 弧度）和 `glow`（高光 0 至 2）。每镜 `drift` 控制静段微动，取 0 至 0.02。
- `source` 是底片。`edge` 在完整原图上量取，先按 EXIF 方向摆正，再从最左到最右等距取点，每点只填 `y / 图高`，原点在左上。3 至 1025 点皆可，常用 17 点。传 `null` 时只作等比居中覆盖裁切，原图须自行满足目标弧度。
- `center` 是取景横向中心相对原图宽度的比例，`width` 是保留宽度比例。默认取等比铺满画幅所需宽度。两端必须在图内。横转竖可从 0.35 至 0.50 的宽度试起。带 `edge` 才能超出等比覆盖范围。`knee` 默认 0.55，控制靠近圆弧保持原比例的范围。上下变形明显时优先改用更高的原图或单独竖版底片。
- 每镜 `portrait`、`landscape` 仅用于覆盖对应画幅的图像与排字字段。更换 `source` 时同时更新 `edge`。时间参数写在镜头本层。
- `title` 为空时跳过排字，适合已含标题的锁定底片，但片内文字也会随底片转动。优先用无字图和独立标题。`subtitle` 可省。`caption` 是两行整体的归一化中心。`ink` 可用 `auto`、`light`、`dark`。`size` 为短边 1080 时的字号。需要特定字体时将 `font` 设在计划顶层，指向本机有权使用的字体文件。检查中文缺字。竖版文字默认限制在横向 7.5% 至 81%、纵向 13% 至 73.5%，按实际客户端预览复看。

## 校弧与审阅

`trace.py` 在原图叠加 17 列参考点、橙色起始线和薄荷绿候选线。`candidates.json` 只提供建议。若绿线落在装饰纹、倒影或遮挡物上，先把粗测的 3 至 9 点写入 `edge`，再选镜缩小搜索范围。检查后仅把通过的数值写回对应镜头。默认搜索半径为图高的 5.5%。

```sh
python scripts/trace.py project/plan.json project/trace-v2 --shot 1 2 --window 0.025
python scripts/arc.py proof project/plan.json project/proof-v1
```

校样目录包含 `01.jpg` 起的中帧、`board` 无缝总览、`guide` 目标弧、`seams` 原尺寸接缝。大组分镜会分页。接缝按运动时的屏幕位置摆放，向右转时左侧是新图的右边缘，右侧是旧图的左边缘。两边的绿刻度应同时对准主轮廓。总览按时间顺序阅读。审阅图和成片共用同一套镜头参数。

## 配乐、成片与核验

```sh
python scripts/score.py project/plan.json project/score.wav
python scripts/arc.py render project/plan.json project/draft.mp4 --short 360
python scripts/verify.py project/plan.json project/draft.mp4 --refs project/proof-v1
python scripts/arc.py render project/plan.json project/final.mp4
python scripts/verify.py project/plan.json project/final.mp4 --refs project/proof-v1
```

`score.py` 生成 48 kHz 双声道原创新配乐，可改 `--seed`。把相应 WAV 路径写入 `audio`。已有音轨直接填路径并跳过生成，空字符串或省略则静音。过长会截断，过短会补静音，交付前处理好余音。改动节拍或转向后，按需生成新版本。选择新文件名和空校样目录。仅当确实要替换同名 MP4 时使用 `--replace`。

默认使用 CPU 或环境已有的 ModernGL。需要加速可选装 `python -m pip install moderngl` 并用 `--backend gpu`，要求 OpenGL 3.3。驱动异常可用 `--backend cpu`。两条路径的运动模糊采样数不同。输出为 H.264、BT.709、yuv420p、MP4 fast start，有音轨时编码为 AAC。

`verify.py` 逐帧解码，在弧顶附近展开环带检查纹理运动。返回 0 表示通过，1 表示失败，2 表示证据不足或参数错误。检查输出中的警告，包括黑帧、静止段、音频峰值和重复画面。纯色、低纹理、急转和相似镜头需要看实际帧。核验中帧只能检查顺序和画面相似度，不能替代接缝审阅。
