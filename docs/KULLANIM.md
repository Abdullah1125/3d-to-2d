# BoneToPix — Kullanım Kılavuzu

3D animasyonlu bir karakteri (ör. Mixamo) Blender'da tek tıkla 2D sprite'a çevirip
Unity'de oynanabilir karaktere dönüştürme rehberi.

```
Mixamo FBX ──▶ Blender (BoneToPix paneli) ──Bake──▶ PNG sprite sheet + JSON ──▶ Unity (otomatik içe aktarma)
                                                                                  └─▶ sağ tık ▸ Create Character
```

---

## 1. İlk kurulum (bir kere yapılır)

### Gerekenler
| Program | Sürüm | Not |
|---|---|---|
| Git | herhangi | repoyu indirmek / güncellemek için |
| Python | 3.10+ | kurarken **"Add Python to PATH"** işaretli olsun |
| Blender | 4.2+ / 5.x | |
| Unity | 6 (veya 2022.3+) | proje URP 2D kullanıyor |

### Adımlar (Windows CMD)
1. Repoyu indir:
   ```bash
   git clone https://github.com/abdullah1125/3d-to-2d.git
   ```
2. Klasöre gir ve Python paketini kur:
   ```bash
   cd 3d-to-2d
   ```
   ```bash
   pip install -e .
   ```
3. Blender eklentisini paketle:
   ```bash
   python tools/build_addon.py
   ```
   → `dist\bonetopix_addon.zip` oluşur.
4. **Blender** ▸ Edit ▸ Preferences ▸ Add-ons ▸ sağ üstteki ▾ ▸ **Install from Disk** ▸ `dist\bonetopix_addon.zip` ▸ işaretli olduğundan emin ol.
5. **Unity Hub** ▸ Add ▸ `3d-to-2d` klasörünü seç ▸ aç. BoneToPix Unity paketi projeye zaten bağlı, ekstra kurulum yok.

### Güncelleme (her `git pull` sonrası)
```bash
git pull
```
```bash
python tools/build_addon.py
```
Blender'da eski eklentiyi **Remove** edip yeni zip'i tekrar kur, Blender'ı yeniden başlat. Unity kendini otomatik derler.

---

## 2. Mixamo'dan karakter alma

1. mixamo.com'da karakterini seç.
2. Her animasyonu ayrı indir: **Format: FBX Binary**, **Skin: With Skin**, **Frames per Second: 30**.
   - Koşu/yürüme için **"In Place"** kutusu varsa işaretle (yoksa BoneToPix ileri kaymayı kendisi siler).
3. Dosya isimleri klip isimleri olur: `idle.fbx`, `run.fbx`, `attack.fbx` gibi adlandır.

> İsim önemli: Unity tarafı animasyonları isimden tanır.
> `idle` / `run, walk, jog, sprint` / `attack, slash, punch, kick` / `jump` / `fall` / `hurt` / `death`

---

## 3. Blender: sprite üretme

Blender'da **N** tuşu ▸ sağdaki sekmelerden **BoneToPix**.

1. **Import Character / Animations (FBX)** ▸ indirdiğin tüm FBX'leri birlikte seç ▸ içe aktar.
   Tek rig'e bağlanır, her dosya bir aksiyon olur, Rig otomatik seçilir.
2. **Animations** listesinde ⟳ ile aksiyonları yenile, istemediğinin tikini kaldır.
3. Stil, açı ve yönleri seç (aşağıdaki tablolar).
4. **Preview Current Frame** ▸ o anki karenin sonucunu görürsün (Image Editor'de "BoneToPix Preview").
5. **Bake Sprites** ▸ tüm animasyonlar × tüm yönler render edilir.
6. **Unity folder** doluysa dosyalar doğrudan Unity'ye kopyalanır (ör. `D:\...\3d-to-2d\Assets\Art\Hero`).

### Ana ayarlar
| Ayar | Ne işe yarar | Önerilen |
|---|---|---|
| **Name** | Karakter adı; dosya ve controller adı olur | `hero` |
| **Rig** | Animasyonu oynatan armature | import otomatik seçer |
| **Output** | Ham render ve çıktıların klasörü | varsayılan |
| **Unity folder** | Unity projesindeki `Assets` altında bir klasör. Boşsa Unity'ye kopyalanmaz | `...\Assets\Art\Hero` |
| **Output (stil)** | `Pixel Art` = piksel sanat, `Smooth (HD)` = normal HD sprite, `Drawn (Toon)` = çizgi film | |
| **Pixels / meter** | Blender'da 1 metre kaç piksel olur = karakterin çözünürlüğü. 1.8 m karakter × 32 = ~58 px boy | Pixel: 24–48 · HD/Toon: 100–200 |

### Animasyon satırı (listeden birini seçince)
| Ayar | Ne işe yarar | Önerilen |
|---|---|---|
| **Clip name** | Unity'deki adı (boş = aksiyon adı) | boş |
| **Step** | Kaç karede bir render edilir. 2 = "twos" (pixel-art'a özgü kesik hareket), 1 = her kare | Pixel: 2 · HD: 1 |
| **FPS** | Unity'deki oynatma hızı. **0 = otomatik** (gerçek hız) | 0 |
| **In place** | Koşarken karakterin ileri kaymasını siler. Auto genelde doğru | Auto |

### Kamera açısı
| Değer | Görünüm | Oyun tipi |
|---|---|---|
| **Side (0°)** | tam yandan | platformer (Dead Cells) |
| **Low (20°)** | hafif yukarıdan | beat'em up |
| **3/4 (30°)** | üç çeyrek | top-down RPG |
| **Iso (35°)** | izometrik | izometrik oyun |
| **Top (60°)** | kuşbakışı | top-down |

**Look Through** düğmesi kamerayı viewport'ta gösterir; açı/yön değiştikçe güncellenir.

### Yönler
| Seçim | Ne zaman |
|---|---|
| Tek yön `right` (varsayılan) | yandan görünüm. Sola bakış Unity'de aynalanır |
| **4 dirs** (`s, e, n, w`) | top-down, 4 yönlü hareket |
| **8 dirs** (`s, se, e, ne, n, nw, w, sw`) | top-down / izometrik, çapraz yönler dahil |

- **Yaw**: kameranın karakter etrafındaki açısı. 0 = önden (Blender Numpad 1), -90 = sağdan.
- Batı yönlerini (`w, nw, sw`) silersen dosya yarıya iner; Unity doğu yönlerini aynalar.

> ⚠️ Yandan görünümden top-down'a geçerken eski klipler (`idle_right`) yenileriyle (`idle_e`) karışmasın diye
> bake sonrası Unity'de **Tools ▸ BoneToPix ▸ Rebuild All Imported Characters** çalıştır.

### Camera & Render
| Ayar | Ne işe yarar | Önerilen |
|---|---|---|
| **Engine** | EEVEE hızlı; GPU yoksa / sorun çıkarsa Cycles | EEVEE |
| **Samples** | Render kalitesi (yüksek = yavaş) | 16 |
| **Lighting** | `Flat` = düz ışık, renkler dokudan gelir, ışığı Unity'de normal map'le verirsin. `Scene lights` = .blend'deki ışıklar | Flat |
| **Supersample** | Kaç kat büyük render edip küçültür. Yüksek = daha temiz kenar, daha yavaş | Pixel: 8 · HD/Toon: 3 |
| **Margin** | Sprite kenarındaki boş piksel | 2 |

### Pixel Art ayarları
**Sharpness (keskinlik)**
| Ayar | Ne işe yarar | Önerilen |
|---|---|---|
| **Downscale** | `Mode (crisp)` en keskin, titremez · `Average` yumuşak · `Nearest` ham | Mode |
| **Edge cut** | Pikselin ne kadarı doluysa çizilsin. Düşük = dolgun silüet (ince kol/bacak kaybolmaz), yüksek = ince/keskin kenar | 0.5 (ince detay kayboluyorsa 0.3) |
| **Palette file** | `.hex` / `.gpl` / `.png` palet. Boş = otomatik | boş |
| **Auto colours** | Otomatik paletteki renk sayısı. Az = daha "retro", düz | 16–32 |
| **Remove islands ≤** | Bu kadar pikselden küçük kopuk adacıkları siler | 1 |
| **Clean specks** | Tek başına kalan benek pikselleri temizler | açık |

**Outline (dış çizgi)**
| Ayar | Ne işe yarar | Önerilen |
|---|---|---|
| **Outer / Inner / None** | Silüetin dışına / içine çizgi ya da çizgi yok | Outer |
| **Outline width** | Çizgi kalınlığı 1–4 piksel | 1 |
| **Outline colour** | `auto` = komşu rengin koyusu, ya da `#1c1622` gibi sabit renk | auto |

**Normal maps**: Unity'de 2D ışıkların karaktere hacim vermesi için. Açık kalsın.

### Drawn (Toon) ayarları
| Ayar | Ne işe yarar | Önerilen |
|---|---|---|
| **Shading tones** | Gölge ton sayısı (1 = sadece çizgi) | 3 |
| **Shadow tint** | En koyu tonun rengi | mor-gri |
| **Line width** | Mürekkep çizgi kalınlığı (0 = çizgi yok) | 2 |
| **Line colour** | Çizgi rengi | koyu |
| **Inner line amount** | Düşük = daha çok iç çizgi (kıvrımlar) | 0.45 |

---

## 4. Unity: oynanabilir karakter

1. Bake bittiğinde Unity'ye dön; sprite'lar otomatik dilimlenir, `Animations/*.anim` ve `<isim>.controller` oluşur.
2. Project penceresinde `<isim>.controller` dosyasına **sağ tık ▸ BoneToPix ▸ Create Character in Scene**.
   - Kliplerde yukarı/aşağı yön varsa **top-down**, yoksa **platformer** kurulur.
   - Elle seçmek için: *Create Platformer Character* / *Create Top-Down Character*.
   - Kamera, ışıklar, (platformer'da) zemin otomatik eklenir.
3. **Play**.

### Kontroller
| | Platformer | Top-down |
|---|---|---|
| Hareket | A/D, oklar, gamepad çubuğu | WASD, oklar, çubuk (8 yön) |
| Zıplama | Space / W / gamepad A | — |
| Yürüme | — | Sol Shift (walk klibi varsa) |
| Saldırı | J / sol tık / gamepad X | J / sol tık / gamepad X |

### Karakterdeki bileşenler (Inspector)
**PlayerController2D** (platformer)
| Ayar | Ne işe yarar |
|---|---|
| Run Speed | koşu hızı (Console'da önerilen değer yazar: animasyonla ayak kaymasın diye) |
| Jump Speed | zıplama gücü |
| Move While Attacking | saldırırken yürüyebilsin mi |
| *Animation* alanları | hangi animasyon oynasın; isim ya da kategori (`idle`, `move`, `jump`, `fall`, `attack`) |

**TopDownController2D** (top-down)
| Ayar | Ne işe yarar |
|---|---|
| Move Speed / Walk Speed | koşu / yürüme hızı |
| Vertical Speed Scale | dikey hız çarpanı. İzometrikte 0.5–0.7 yap |
| Acceleration | hızlanma/durma süresi (0 = anında) |
| Start Facing | başlangıç bakış yönü (varsayılan aşağı) |

**BoneToPix Animator** (animasyonları otomatik seçer)
| Ayar | Ne işe yarar |
|---|---|
| Mirror Missing Directions | bake edilmemiş yönü aynalayarak göster (sadece `e` varsa `w` otomatik) |
| Log Choices | hangi klibin seçildiğini Console'a yazar (hata ayıklama) |

Kendi kodundan: `anims.Play("move", hizVektoru);` · `anims.Play("attack", yon, restart: true);` · `anims.IsFinished()`

**Gölgeler**
| Bileşen | Ayar | Ne işe yarar |
|---|---|---|
| **BoneToPix Sprite Shadow** (top-down) | Angle | gölgenin yönü: 0 = arkaya, 35 = sağ arka, -35 = sol arka, 180 = öne |
| | Length | gölge boyu |
| | Follow Light | buraya ışık/güneş objesi sürükle → gölge ondan uzağa düşer |
| | Opacity / Color | koyuluk ve renk |
| **BoneToPix Blob Shadow** (platformer) | Width / Opacity | genişlik (0 = otomatik), koyuluk |
| | Find Ground | gölgeyi alttaki zemine yapıştır (zıplarken küçülür) |

**Işıklar**: *Global Light 2D* genel aydınlık (0.4–0.8), *Normal Map Light* karakteri takip eden nokta ışık (hacim verir). Yoksa: **Tools ▸ BoneToPix ▸ Add Normal-Mapped Light To Selection**.

**CameraFollow2D** (Main Camera): Offset = kamera kayması, Smooth Time = takip yumuşaklığı.

### Animasyon olayları
Blender'da aksiyona **pose marker** koyarsan (ör. Attack'ın vuruş karesine `hit`), Unity'de olay olarak gelir:
`BoneToPixEventReceiver` bileşeni üzerinden yakalanır.

---

## 5. Sık sorunlar

| Sorun | Çözüm |
|---|---|
| Karakter bir yöne basınca kayboluyor | **Tools ▸ BoneToPix ▸ Rebuild All Imported Characters** (eski bake'ten kalan klipler) |
| Unity'de bulanık / pikselli | Edit ▸ Project Settings ▸ Quality = **Ultra**; Game penceresinde ölçek (Scale) 1x; sonra **Rebuild All Imported Characters** |
| Karakter simsiyah | Global Light 2D yoğunluğunu artır (0.8) |
| Koşu kayıyor / takılıyor | Animasyonda **In place = Auto/On**, Run Speed'i Console'daki öneriye ayarla |
| İnce parçalar (silah, saç) kayboluyor | Edge cut'u düşür (0.3) veya Pixels / meter'ı artır |
| Kenarlarda benek / gürültü | Remove islands 2–3, Clean specks açık, Auto colours'ı azalt |
| `python` bulunamadı | `py tools/build_addon.py` |
| `git pull` "local changes" hatası | önce `git stash`, sonra `git pull` |
| Bir şey olmuyor | Unity'de **Window ▸ General ▸ Console**'a bak, hatayı paylaş |
