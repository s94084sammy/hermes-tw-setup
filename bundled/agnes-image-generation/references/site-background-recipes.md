# 網站背景圖 Prompt 配方（實測可用）

## 適用場景

替網站產背景圖、Hero 圖、社群分享卡（OG）的攝影風格範例。Agnes Image 2.1 Flash 實測可用。下面的色票與物件都是示範，請換成自己的品牌色與象徵物。

## 共通 Style 前綴（所有圖都要套）

```
editorial photography, cinematic warm lighting, shallow depth of field,
muted desaturated palette, sophisticated B2B feel,
contemplative mood, quietly confident,
35mm prime lens, photorealistic, ultra detailed,
no people, no logos, no readable text
```

## 色票（示範，請換成品牌色）

| 角色 | 範例 Hex | 用法 |
|------|----------|------|
| 主色 | #A6825B | 金屬、暖光、桌面 |
| 副色 | #8C3B2E | 書背、簾幕、強調 |
| 底色 | #E5D8BD | 頁面、燈光、背景 |
| 暗部 | #0F0B09 | 陰影、疊字區 |
| 點綴 | #C0992B | 邊框、重點 |

換色做法：把上面五個 Hex 直接代進共通前綴的色名描述，例如把 `warm bronze gold, burgundy red, cream ivory` 換成你自己的三色。

## 五種常見版面

每個版面都留空白區給疊字，這是它們能直接當網站背景用的關鍵。

### 1. 閱讀型頁面背景（文章、知識庫）

```
{共通前綴},
a quiet dimly lit corner at dusk, tall bookshelf filling the right
two-thirds of frame, a single open hardback on a desk in the lower
foreground slightly out of focus, warm tungsten lamp glow from upper-left
casting long soft shadows, left third of frame darker and empty for
text overlay
```

### 2. 活動型頁面背景（講座、發表會、課程）

```
{共通前綴},
an empty intimate lecture hall just before an event begins, staggered
rows of chairs facing a softly lit stage on the right side of frame,
a single warm amber spotlight pooling at stage center, rest of room in
deep shadow, subtle haze in the air catching the light beam,
left half of frame darker for text overlay
```

### 3. 招募或團隊頁背景

```
{共通前綴},
a calm modern workspace at golden hour, a long wooden communal table on
the right side of frame with open notebooks and two closed laptops,
one ceramic cup and a small desk lamp, a large arched window in the
background letting in soft late-day light, hardwood floor, a potted
plant, left third of frame darker empty wall for text overlay
```

### 4. Hero 圖（放品牌主張或一句標語）

```
{共通前綴},
a symbolic still-life composition, center a symbolic object of your own
choice on weathered parchment, blurred warm-lit shelves and a desk lamp
casting golden light from upper-right, foreground an open pen and a
folded ribbon, subtle dust motes catching light, deep shadow edges
```

把 `a symbolic object of your own choice` 換成你產業的代表物：會計事務所用算盤或印章，物流業用貨櫃鎖，軟體業用鍵盤。不要用抽象幾何，模型表現不穩。

### 5. 社群分享卡（OG 圖）

```
{共通前綴},
a wide cinematic banner for social media preview card, left half warm-lit
interior with shelf and lamp hints and soft bokeh, right half deep void
with a subtle geometric accent motif faintly etched into the darkness,
designed for text overlay
```

## 尺寸對照表

| 要求尺寸 | Agnes 實際產出 | 比例 | 適用 |
|----------|---------------|------|------|
| 1600×900 | ~1312×736 | 16:9 | 網站背景 |
| 1200×900 | ~1152×864 | 4:3 | Hero 圖 |
| 1200×628 | ~1312×736 | 16:9（非精確 1.91:1） | OG 圖 |

Agnes 的 size 參數不精確匹配要求值，但長寬比接近。網站端用 CSS `object-fit: cover` 處理就好。

## 輸出後處理

- 預設 PNG 約 1.3MB，轉 JPEG quality 85 可壓到 150-300KB
- 解析度不足 2 倍 retina 時不必重生成，靠 CSS cover 即可
- 疊字區要實測：產出的空白區未必落在你想放標題的位置，先用 1 張測試
