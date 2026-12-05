# 11 – Visuelle Tests (2D/3D mit Bordmitteln)

Stand 2026-12-05 · Status: **konzipiert** (Umsetzung siehe `docs/plan/roadmap.md`)

Ziel: Prüfen, ob generierter Grafik-Code **wirkt** – nicht nur, ob er kompiliert. Nur mit
PureBasic-Bordmitteln (VectorDrawing, Ogre), damit jeder User die Tests ohne Zusatzsoftware fahren
kann. Externe Engines (Blender, Unity, Godot) nur als `optional`-Items mit `requires`.

## 1. Prüf-Pipeline

```
compile (pbcompiler) → run (Timeout 10–30 s) → Artefakte (stdout, PNG)
   → Checks: exit0 → Strukturwerte → spec.json → SSIM/Goldbild → VLM-Rubric
```

Die ersten beiden Stufen sind Pflicht, die visuellen Stufen sind eskalierend: eine Stufe darf
fehlschlagen, ohne die vorherige zu entwerten (getrennte Checks, getrennte Punkte).

## 2. 2D (VectorDrawing) – offscreen und deterministisch

```purebasic
CreateImage(0, 512, 512, 32, #PB_Image_Transparent)
StartDrawing(ImageOutput(0))
  ; Zeichenbefehle aus dem Test
StopDrawing()
SaveImage(0, "out.png", #PB_ImagePlugin_PNG)
```

- **Kein Fenster** → keine Desktop-DPI, kein Fenstermanager, kein Timer.
- Feste Bildgröße (z. B. 512×512), feste Koordinaten, exakte Füllfarben, `Smooth` aus.
- Läuft auch ohne interaktive Session (headless-fähig).

## 3. 3D (Ogre-Bordmittel)

`OpenWindowedScreen`/`OpenScreen` → Szene aufbauen → `RenderWorld()` → Screenshot
(`GrabSprite`/`SaveImage`) → Szene beenden.

- Prüfung über **Silhouettenfläche**, Farbverteilung/Histogramm, kein Crash, definierte
  Kamera-Positionen (funktionaler Anteil).
- Headless-Server: `skipped` (Grafikkontext fehlt), nie `fail`.
- Ogre-Versionen erzeugen unterschiedliche Kanten → keine Pixelvergleiche, nur Grobmerkmale.

## 4. Die Spezifikation ist die Wahrheit, das Goldbild die zweite Meinung

`fixtures/visual/<item>/spec.json`:

```json
{
  "canvas": [512, 512],
  "background": "#ffffff",
  "shapes": [
    {"type": "circle", "center": [128, 128], "r": 64, "fill": "#ff0000"},
    {"type": "rect", "x": 320, "y": 64, "w": 128, "h": 128, "fill": "#0000ff"}
  ],
  "probes": [[128, 128, "#ff0000"], [10, 10, "#ffffff"]]
}
```

Geprüft wird gegen die **Spezifikation**, nicht gegen Pixel:

1. **Probes**: Farbe an definierten Koordinaten (Toleranz ΔE < 3, nicht `==`)
2. **Bounding-Box** der Nicht-Hintergrund-Pixel (Position/Größe ±5 px)
3. **Flächenanteil / Symmetrie**
4. **SSIM gegen Goldbild** (Schwelle z. B. 0,92) – fängt Fälle, die Probes nicht sehen
5. **VLM-Rubric** (Qwen4 kann Bilder lesen): „roter Kreis links, blaues Rechteck rechts?" → JSON

Das Goldbild (`fixtures/visual/<item>/v1.png`) wird einmal aus der Musterlösung erzeugt, **von Hand
abgenommen** und versioniert. Änderung = neue Item-Version und Teil des `suite_hash`.

## 5. Fallstricke und Gegenmaßnahmen

| Fallstrick | Wirkung | Gegenmaßnahme |
|---|---|---|
| DPI-Skalierung | Bild verschoben/skaliert | Offscreen in feste `Image`-Größe rendern |
| Fonts (OS-abhängig) | Textbreite/Antialiasing verschieden | Text in visuellen Tests vermeiden; wenn nötig Bitmap-Font oder VLM/OCR statt Pixel |
| GPU/Driver, AA | Kanten anders | `Smooth` aus, harte Füllungen, keine Alpha-Übergänge |
| Farbmanagement | RGB leicht verschoben | ΔE-Toleranz statt Gleichheit |
| Ogre-Version | andere Silhouetten | nur Fläche/Histogramm/Grobform prüfen |
| Linux/Windows | Rundung, AA | `visual_platform_class` im Manifest; visuelle Scores nur innerhalb einer Klasse vergleichen |
| Fenster im Hintergrund | Rendern friert ein | Offscreen-only für 2D; 3D mit Timeout und `skipped` bei Headless |

## 6. Artefakte und Aufbewahrung

- Ausgabe-PNGs gehören zum Run (`runs/<id>/artifacts/<item>/out.png`), nur bei Fehlschlag dauerhaft.
- Für `publish` werden Bilder auf 256 px verkleinert (Datenschutz + Größe), Originale bleiben lokal.
- Diff-Bilder (`diff.png`) bei SSIM-Fehlschlag erzeugen – visuell sofort erklärbar.

## 7. Wann ein visueller Test `skipped` ist

- `pbcompiler` fehlt
- kein Grafikkontext (headless) bei 3D
- `requires`-Werkzeug fehlt (Blender/Unity/Godot)
- Kontext zu klein für das Item (siehe Autotune-Kontextempfehlung)

`skipped` zählt nie in den Score, wird aber im Report mit Grund ausgewiesen.
