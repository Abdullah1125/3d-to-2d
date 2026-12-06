# BoneToPix — 3D animasyondan 2D pixel-art sprite'a (Blender → Unity)

> 📘 **Adım adım kurulum ve tüm ayarların açıklaması: [docs/KULLANIM.md](docs/KULLANIM.md)**

Dead Cells'in kullandığı yöntemi yarı otomatik hale getiren bir pipeline:
karakteri **Blender'da 3D olarak rig'leyip animasyonlarsın**, BoneToPix her aksiyonu
pikseli kilitlenmiş ortografik bir kamerayla render eder, temiz pixel-art'a çevirir,
sprite sheet + normal map + animasyon klipleri olarak **Unity'ye otomatik aktarır**.

```
 Blender (.blend)                    bonetopix (Python)                     Unity
┌──────────────────┐  render    ┌───────────────────────────┐  kopyala  ┌──────────────────────────┐
│ Armature +       │ ─────────▶ │ süper örnekleme → palet → │ ────────▶ │ AssetPostprocessor:       │
│ Actions + Marker │  (headless │ mod/ortalama küçültme →   │           │  • dilimleme + pivot      │
│ BoneToPix paneli │   veya     │ yetim piksel/benek temizl.│           │  • _NormalMap (2D ışık)   │
└──────────────────┘  eklenti)  │ → outline → sheet + JSON  │           │  • AnimationClip + Event  │
        ▲                       └───────────────────────────┘           │  • AnimatorController     │
        └──────────── Tools ▸ BoneToPix penceresi Blender'ı yönetir ◀───┴──────────────────────────┘
```

## Neler var

| Klasör | Ne yapar |
|---|---|
| `bonetopix/` | Çekirdek kütüphane + CLI (numpy; Blender'ın kendi Python'unda da çalışır) |
| `bonetopix/blender/` | Blender tarafı: kamera kurulumu, otomatik kadraj, renk + normal pass render'ı |
| `blender_addon/bonetopix_addon/` | Blender eklentisi (N paneli ▸ **BoneToPix**) |
| `unity/com.bonetopix.importer/` | Unity paketi: otomatik içe aktarma + Blender'ı Unity'den çalıştıran pencere |
| `examples/demo/` | Test karakteri ve örnek `bonetopix.toml` |
| `tools/` | Eklenti paketleyici, demo sahne üretici |

### Pipeline'ın yaptıkları
- **Piksel kilitli kamera:** `pixels_per_unit` sabit olduğu için tüm animasyonlarda karakter aynı ölçekte, pivot (ayak noktası) her karede aynı pikselde. Sprite boyutu, tüm aksiyonların tüm karelerinin sınırlarından **otomatik** hesaplanır.
- **Kamera açısı:** `elevation` (0 = yandan, 20 = alçak, 30 = ¾, 35.26 = izometrik, 60 = top-down). Blender panelinde hazır düğmeler ve **Look Through** ile canlı kamera önizlemesi var; açı/yön değiştikçe kamera güncellenir.
- **Yönler:** yan görünüm (platformer), 4 veya 8 yön (izometrik/top-down) — her yön ayrı klip olur (`run_right`, `run_ne`…).
- **"Twos" animasyon:** `frame_step = 2` ile her 2. kare render edilir, pixel-art'a özgü kesik hareket hissi.
- **Pikselleştirme:** süper örnekleme (`supersample`), sonra
  - `mode` (varsayılan): her alt pikseli palete eşleyip blokta en sık rengi seçer → keskin, titremeyen pikseller,
  - `average` / `nearest` alternatifleri.
- **Palet:** karakter için tek ortak palet — `auto` (OKLab k-means, tüm animasyonlardan) veya `.hex` / `.gpl` / `.png` dosyası.
- **Temizlik:** tek piksellik adacıkları silme, iğne deliği doldurma, benek (despeckle) temizliği.
- **Outline:** dış/iç, 1–4 piksel kalınlık (`outline_width`), `auto` (komşu rengin koyusu, palete oturtulmuş) veya sabit renk.
- **Normal map:** kamera uzayı normalleri ayrı pass olarak render edilir → Unity URP 2D ışıkları için `_n.png` (Dead Cells'teki dinamik ışık hissi).
- **Animasyon olayları:** Blender aksiyonundaki **pose marker**'lar (örn. Attack'ta `hit`) Unity'de `AnimationEvent` olur → `BoneToPixEventReceiver` ile yakalanır.
- **GIF önizleme:** her klip için `build/previews/*.gif`.
- **Üç çıktı türü:**
  - `style = "pixel"`: pixel-art,
  - `style = "smooth"`: normal HD sprite (yumuşak kenar, tam renk; Unity'de Bilinear filtre),
  - `style = "toon"`: **çizim / çizgi film** görünümü: mürekkep dış hat + iç çizgiler (normal ve derinlik farkından) + 2–3 tonlu cel gölge (`toon_bands`, `toon_shadow_color`, `line_width`, `line_color`, `crease_threshold`, `depth_threshold`).
  Smooth ve toon için `pixels_per_unit`'i 100–200 yap. Örnekler: `examples/demo/hd.toml`, `examples/demo/toon.toml`.

## Kurulum

```bash
pip install -e .            # numpy + pillow; Python 3.10+
```

**Blender eklentisi** (Blender 4.2+ / 5.x):

```bash
python tools/build_addon.py   # -> dist/bonetopix_addon.zip
```

Blender ▸ Edit ▸ Preferences ▸ Add-ons ▸ *Install from Disk* ▸ `dist/bonetopix_addon.zip`.

**Unity paketi** (2022.3+, URP 2D ışıklar için önerilir):
Window ▸ Package Manager ▸ **+** ▸ *Add package from disk…* ▸ `unity/com.bonetopix.importer/package.json`.

## Kullanım

### 1) Blender içinden (tek tık)
1. Karakteri rig'le, her animasyonu ayrı **Action** olarak kaydet (yerinde, "in-place" animasyon).
2. N paneli ▸ **BoneToPix** ▸ ⟳ ile aksiyonları listele, Rig'i seç, yönleri ayarla.
3. **Preview Current Frame** → o anki pozun pikselleştirilmiş halini Image Editor'de gör, ayarları ince ayarla.
4. **Bake Sprites** → render + pikselleştirme + (Unity klasörü verildiyse) Unity'ye kopyalama.
5. **Save bonetopix.toml** → aynı ayarları komut satırından / Unity'den çalıştırmak için kaydet.

### 2) Komut satırından (headless)

```bash
bonetopix init art/hero              # örnek bonetopix.toml yazar
bonetopix check art/hero/bonetopix.toml
bonetopix build art/hero/bonetopix.toml     # Blender'ı arka planda açar, render eder, işler, Unity'ye kopyalar
bonetopix process art/hero/bonetopix.toml   # sadece pikselleştirme (render'ı tekrarlamadan ayar denemek için)
bonetopix watch art/hero/bonetopix.toml     # .blend her kaydedildiğinde otomatik yeniden build
```

Blender şu sırayla aranır: `[blender].executable` → `BONETOPIX_BLENDER` ortam değişkeni → `PATH` → standart kurulum yolları → pip `bpy` modülü (`BONETOPIX_BLENDER=bpy`).

### 3) Unity içinden
**Tools ▸ BoneToPix ▸ Pipeline Window**
- BoneToPix klasörünü (bu repo), Python'u ve (isteğe bağlı) Blender'ı göster.
- `bonetopix.toml` dosyalarını ekle → **Build**, **Pixelize only**, **Watch**, **Build ALL characters**, **Open .blend**.
- İlerleme çubuğu ve log pencerede görünür; bitince AssetDatabase yenilenir.

Sprite'lar `Assets/...` altına düştüğünde importer otomatik olarak:
- Point filtre, sıkıştırmasız, mipmap'siz, doğru PPU ile içe aktarır ve sheet'i dilimler (pivot = karakterin kökü),
- normal map'i `_NormalMap` ikincil dokusu olarak bağlar,
- `Animations/<klip>.anim` ve `<karakter>.controller` oluşturur / **yerinde günceller** (GUID'ler korunur; elle eklediğin geçişler ve parametreler silinmez).

Karaktere `SpriteRenderer` + `Animator` (oluşan controller) ekle; olaylar için `BoneToPixEventReceiver`. Sola bakış için `flipX` kullan.

### Hazır karakter + otomatik animasyon atama
Oluşan `<karakter>.controller`'a sağ tık ▸ **BoneToPix ▸ Create Character in Scene**:
- Klip isimlerinde yukarı/aşağı yön varsa (`idle_s`, `run_ne`…) **top-down**, yoksa **platformer** kurulur
  (zorlamak için *Create Platformer Character* / *Create Top-Down Character*).
- **`BoneToPixAnimator`**: klip isimlerini `animasyon_yön` diye ayırır, kategorilere ayırır
  (`idle`, `move` = run/walk/jog, `attack`, `jump`, `fall`, `hurt`, `death`) ve bakış vektörüne en yakın yönü oynatır.
  Eksik yönler `flipX` ile aynalanır (sadece `e` varsa `w` otomatik). Yön değişince adım fazı korunur. Elle geçiş (transition) gerekmez.
  ```csharp
  anims.Play("move", velocity);           // kategori veya tam isim
  anims.Play("attack", facing, restart: true);
  if (anims.IsFinished()) ...
  ```
- **`TopDownController2D`** (top-down/izometrik): WASD/oklar/stick 8 yön, Shift = yürü (walk klibi varsa),
  J / sol tık = saldırı (attack klibi varsa, biterken hareket kilitli), yerçekimi 0, ayakta küçük çember collider.
  İzometrik için `verticalSpeedScale` ≈ 0.5–0.7.
- **Gölge:** top-down'da `BoneToPixSpriteShadow` — karakterin kendi silüeti, ayaklardan yere yatırılmış (animasyonu ve flipX'i takip eder; `angle`, `length`, `opacity`; `followLight` bir ışık/güneş objesi verilirse gölge ondan uzağa düşer, seçiliyken sahnede sarı okla yönü görünür). Yandan görünümde yumuşak `BoneToPixBlobShadow`.
- **`PlayerController2D`** (yandan): A/D koş, Space zıpla, J saldır; havadayken jump/fall klipleri varsa onları oynatır.

## Örnek `bonetopix.toml`

```toml
[project]
name = "hero"
blend_file = "hero.blend"

[blender]
engine = "BLENDER_EEVEE"      # GPU yoksa "CYCLES"
samples = 16
target = "Armature"           # aksiyonları oynatan obje

[camera]
pixels_per_unit = 32          # Blender'da 1 metre = 32 piksel
supersample = 8
elevation = 0                 # 0 = tam yandan; izometrik için ~30
directions = [{ name = "right", yaw = -90 }]   # yaw 0 = önden (Numpad 1)
# 8 yön: [{name="s",yaw=0},{name="se",yaw=-45},{name="e",yaw=-90}, ...]

[pixel]
style = "pixel"               # "smooth" = normal HD sprite, "toon" = çizim / çizgi film görünümü
downscale = "mode"
palette = "auto"              # veya "../palettes/sweetie16.hex"
palette_size = 24
outline = "outer"             # none | outer | inner
outline_width = 1             # 1-4 piksel kalınlık
outline_color = "auto"
alpha_threshold = 0.5         # kenar kesimi: düşük = dolgun silüet, yüksek = ince/keskin
despeckle = true              # tek başına kalan benekleri temizle
remove_orphans = 1
normal_map = true

[export]
output_dir = "build"
unity_dir = "../MyGame/Assets/Art/Hero"

[[animations]]
action = "Idle"
fps = 8
frame_step = 3

[[animations]]
action = "Attack"
loop = false
fps = 12
frame_step = 1
frame_end = 18
```

## Demo

```bash
blender -b --python tools/make_demo_scene.py -- examples/demo/demo.blend
bonetopix build examples/demo/bonetopix.toml --no-unity
# çıktı: examples/demo/build/sprites/*.png, *.bonetopix.json ve build/previews/*.gif
```

## İpuçları (Dead Cells tarzı sonuç için)
- Malzemelerde **toon/cel shading** kullan (Shader to RGB + Constant ColorRamp); `mode` küçültme ve palet bunu net piksellere çevirir.
- Animasyonları **yerinde** yap (root motion'u oyunda kodla ver); kadraj tüm karelerin sınırına göre hesaplanır.
- `pixels_per_unit`'i oyunun Unity PPU'su ile aynı tut; Pixel Perfect Camera ile birlikte kullan.
- Ayarları denemek için `process` komutu render'ı tekrarlamaz, saniyeler içinde biter.

## Test

```bash
pip install -e .[dev]
pytest                                    # çekirdek testler
BONETOPIX_BPY_PYTHON=/path/to/python-with-bpy pytest   # + gerçek Blender ile uçtan uca test
```
