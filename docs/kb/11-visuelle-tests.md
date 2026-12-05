# 11 – Visuelle Tests (2D/3D mit Bordmitteln)

Stand 2026-12-05 · Status: **Paket 2 umgesetzt, Bild-Track vorbereitet, 3D (4b) headless-fähig, 2D/3D-Programmieritems (Voxel-Pagode PB+HTML) umgesetzt** (Umsetzung siehe `docs/plan/roadmap.md`)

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

### 2.1 Umgesetzt: `image_spec` (Pillow)

Der Check `image_spec` prüft das erzeugte PNG direkt gegen die Spec – ohne Goldbild. Die Bytes
kommen aus `ExecResult.artifact_files` (max. 8 MB je Datei, nur im Speicher; `to_dict()` schreibt
nur Hashes und Größen). Fehlt Pillow, ist der Check `skipped("Pillow fehlt")`; fehlt die Datei,
`fail` mit dem Hinweis, welche Artefakte erzeugt wurden.

| Feld | Bedeutung | Toleranz |
|---|---|---|
| `canvas: [w,h]` | exakte Bildgröße | keine |
| `background: "#rrggbb"` | Farbe an allen vier Ecken | `tolerance` (Default 25 je Kanal) |
| `probes: [[x,y,"#rrggbb", tol?]]` | Farbe an Koordinaten | 4. Wert, sonst `tolerance`, sonst 25 |
| `shapes: [{type: circle\|rect, …}]` | Flächenabdeckung | `fill`-Farbe mit `tolerance` (Default 25) |

- `circle`: `center: [cx,cy]` + `r` (oder `x,y,w,h` als Bounding-Box); `rect`: `x,y,w,h`.
- Abdeckung: mindestens **60 %** der erwarteten Formfläche müssen die `fill`-Farbe tragen.
- Meldungen nennen Koordinate/Form, Ist-Farbe als `#rrggbb`, Soll-Farbe und Toleranz.
- Bewusst grob: Antialiasing, Rundung und kleine Verschiebungen fallen unter die Toleranz; harte
  Fehler (falsche Größe, falsche Farbe, fehlende Form) werden zuverlässig erkannt.

## 3. 3D (Ogre-Bordmittel)

`OpenWindowedScreen`/`OpenScreen` → Szene aufbauen → `RenderWorld()` → Screenshot
(`GrabSprite`/`SaveImage`) → Szene beenden.

- Prüfung über **Silhouettenfläche**, Farbverteilung/Histogramm, kein Crash, definierte
  Kamera-Positionen (funktionaler Anteil).
- Headless-Server: `skipped` (Grafikkontext fehlt), nie `fail`.
- Ogre-Versionen erzeugen unterschiedliche Kanten → keine Pixelvergleiche, nur Grobmerkmale.

### 3.1 Status Paket 4b: umgesetzt, headless `skipped`

- `sanebench/threed.py`
  - `graphics_available()` prüft `DISPLAY` (Linux) bzw. `opengl32.dll` + interaktive
    `SESSIONNAME` (Windows) und ob `moderngl`/`pyglet`/`glfw` importierbar sind. Jede
    Exception oder ein fehlender Kontext ergibt `{"available": False, "reason": "headless"}`.
  - `render_silhouette()` rendert orthografische Ansichten (`front`/`side`/`top`) aus einem
    OBJ-Mesh. Ohne Grafik-Kontext: `{"ok": False, "skipped": True, "reason": "headless"}`.
  - `silhouette_similarity()` berechnet die IoU der Binärmasken (Pixel != Hintergrund) über
    Pillow; `images.compare_images` dient als Vorprüfung. Fehlende Dateien liefern
    `method: "none"` mit `error`, keine Exception.
  - `run_3d_item()` findet/erzeugt ein Mesh, rendert und wertet die Checks aus. Headless
    endet es sofort als `skipped` mit Grund `headless`.
- Check `silhouette_iou` (`min_iou`, Default 0.8): ohne Referenz `skipped`, bei identischer
  Silhouette `pass`, bei abweichender `fail`.
- Suite: `suites/visual_3d.yaml` (Item `visual-3d-wuerfel-100`, Kategorie `visual`), wird in
  die bestehende `visual`-Kategorie einsortiert. Die Referenz ist zunächst leer.
- In dieser Umgebung (headless, keine Renderer-Module) läuft der Test bewusst nur bis
  `skipped: headless`; ein echter Grafik-Lauf ist nicht Teil der CI.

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

## 8. Referenzgetriebene Rekonstruktion („mach es wie die Vorlage")

Zweite Testklasse neben „beschreibe es in Worten": Das Goldbild wird **als Eingabe** an ein
vision-fähiges Modell gegeben, Ziel ist Code, dessen Render möglichst genau dieser Vorlage
entspricht. Das prüft drei Dinge gleichzeitig: Bildverständnis, API-Wissen und Iterationsfähigkeit.

### 8.1 Ablauf

```
Goldbild (+ Auftrag, Canvas-Größe, erlaubte API)
   → Modell schreibt Code
   → compile → offscreen rendern → PNG
   → Vergleich gegen Goldbild (SSIM, ΔE, Regionen)
   → optional: eigenes PNG + Diff zurück ans Modell, 1–2 Korrekturrunden
```

### 8.2 Kennzahlen

| Kennzahl | Definition |
|---|---|
| `recon_score` | 0…1, kalibriert: leere Canvas = 0, Referenzlösung = 1 (SSIM + ΔE-Mittel) |
| `first_pass_score` | nur der erste Versuch (ohne Feedback) |
| `iterated_score` | nach n Feedbackrunden |
| `improvement_per_round` | Zuwachs je Runde – direktes Agentik-Signal |
| `rounds_to_threshold` | Runden bis `recon_score ≥ 0,9` (max. 3) |
| `code_cost` | Tokens + LOC bis zur Zielerreichung |

`first_pass` und `iterated` getrennt berichten – ein Modell, das erst nach drei Runden trifft, ist
agentisch brauchbar, aber kein Ein-Schuss-Werkzeug.

### 8.3 Kalibrierung und Fairness

- **Komplexitätsstufen** als eigene Items: 1 Form → 3 Formen → Überlappung/Farbverlauf → Szene mit
  Textur/3D-Perspektive.
- **Zwei Varianten pro Aufgabe**: `guided` (Systemprompt nennt die verfügbaren VectorDrawing-Befehle)
  und `raw` (nur Aufgabe). Getrennt auswerten – sonst misst man API-Raten statt Sehen.
- **Vision muss auf GPU liegen** (`mmproj_fallback_reason` leer), sonst ist der Vergleich nicht
  aussagekräftig; Manifest hält es fest, Leaderboard filtert danach.
- **Canvas fix** (z. B. 512×512), `Smooth` aus, keine Zeit-/Zufallsabhängigkeit im Testcode.
- Nur Modelle mit `is_vision: true`, sonst `skipped`.

### 8.4 Anti-Cheat

Der Test darf nicht durch Abmalen der Vorlage bestehen:

- statischer Code-Check: keine `LoadImage`, `ReadFile`, `CatchImage`, kein Base64/Hex-Blob > 200 Zeichen
- kein Netzwerkzugriff im Testcode (kein `OpenNetworkConnection`, `ReceiveHTTPFile`)
- Render muss aus Zeichenbefehlen entstehen; Dateigröße des Codes als Plausibilitätsgrenze

### 8.5 Warum das ein guter Test ist

- **deterministisch** (Offscreen-Render, kein Sampling-Zufall im Vergleich)
- **billig** (Sekunden pro Bewertung, kein Richtermodell nötig – SSIM/ΔE sind berechenbar)
- **diskriminierend**: trennt Bildverständnis von Code-Können, weil beide Varianten (`guided`/`raw`)
  und beide Metriken (`first_pass`/`iterated`) getrennt ausgewiesen werden
- **skaliert**: dieselbe Mechanik für 2D und (mit Silhouettenvergleich) für 3D

Das Goldbild bleibt dabei **nicht** die Wahrheit im Sinne der Suite: es wird aus der `spec.json`
erzeugt, die weiterhin die prüfbare Grundlage ist. Für die Rekonstruktionsaufgabe ist es aber die
Eingabe – und damit Teil des `suite_hash`.

## 9. Bild-Track für Diffusionsmodelle (Paket 7)

Status: **Paket 7 umgesetzt; ohne Diffusionsmodell skipped.** Es ist bewusst kein Bildmodell
vorausgesetzt. Der Track prüft zuerst das Backend und meldet ohne Endpunkt alle Items der Kategorie
`visual` als `skipped` mit Grund `kein Bild-Backend` – nie als Modellfehler.

- `sanebench/images.py`
  - `image_backend_available()` prüft `GET /api/inference/images/status`; Exception, 404 und 501
    ergeben `available: False` (kein Werfen nach außen).
  - `generate_image()` sendet `POST /api/inference/images/generate` mit `{prompt, seed, size}` und
    schreibt die PNG-Bytes. Ohne Backend: `{ok: False, skipped: True, error: "kein Bild-Backend"}`.
  - `compare_images()` nutzt SSIM, wenn `scikit-image` importierbar ist; sonst eine eigene
    SSIM-Implementierung in reinem Python (`method: "ssim_py"`, 8×8-Fenster, Bilder > 512 px
    werden verkleinert). Die mittlere absolute Differenz (`mad`) wird immer mitgeliefert.
    Pillow bleibt die einzige harte Abhängigkeit – kein numpy/scikit-image nötig.
  - `run_image_item()` erzeugt Prompt-Bild, vergleicht optional gegen `reference` und wertet die
    Checks aus. Ohne Backend `{skipped: True, reason: "kein Bild-Backend"}`.
- Checks: `image_exists` (Datei > 100 B, PNG-Signatur) und `image_similarity` (`min_ssim`, Default
  0.85). Ohne Referenz ist `image_similarity` `skipped`, nicht `fail`.
- Suite: `suites/visual_diffusion.yaml` (Kategorie `visual`, zwei Prompt-Items). `reference` bleibt
  dort leer; ein gesetztes Referenzbild aktiviert den Ähnlichkeitsvergleich.

## 10. 2D/3D-Programmieritems (Voxel-Pagode)

Status: umgesetzt in `suites/visual_code.yaml` (Kategorie `visual`, `type: code`). Das Modell muss
**Code schreiben**, der ein Bild erzeugt – nicht ein Bild generieren. Beide Items laufen headless,
also ohne Fenster, Desktop oder Grafikkontext.

### 10.1 Warum headless

- 2D entsteht offscreen in einer `Image` (`CreateImage` → `ImageOutput` → `SaveImage`), 3D wird als
  Voxelmenge selbst projiziert. Es gibt keinen Screen, keine GPU und keinen Fenstermanager – der
  Test ist damit deterministisch und auf Servern/CI lauffähig.
- Damit fällt die frühere Einschränkung „3D nur mit Ogre-Kontext, sonst `skipped`" für diese Items
  weg: die Pagode ist ein Rechen- und Zeichenproblem, kein Renderer-Problem.

### 10.2 Was geprüft wird

| Item | Prüfung |
|---|---|
| `voxel-pagoda-purebasic` | `exec_compile` + `exec_run` (pbcompiler), `image_exists`, `image_spec` (Canvas 256×256, weisser Grund, `coverage` ≥ 0.08, `regions`: Himmel oben ≤ 0.02, Basis in der Bildmitte ≥ 0.15), `regex` auf `CreateImage` **und** `SaveImage`, `not_contains` gegen `OpenWindowedScreen`/`OpenScreen` |
| `voxel-pagoda-html` | `html_page` (vollständige Seite, Canvas, Inline-Script, keine externen Ressourcen), `html_js_syntax` (`node --check` der Inline-Blöcke), `voxel_structure` (≥ 2 Schleifen oder Ebenen-Variable, Tokens `voxel` und `pagode`) |

`coverage`/`regions` in `image_spec` zählen Pixel, die je Kanal um mehr als 12/255 vom
`background` abweichen. So ist „Bild nicht leer / Motiv in diesem Bereich vorhanden" prüfbar, ohne
Goldbild; Regionen erlauben die Grobkomposition (Himmel leer, Mitte und Sockel gefüllt).

**Kalibrierung (05.12.2026):** Ein echter Agentic-Lauf (Qwen4, `pagode.pb` aus dem Harness-Test)
erzeugte eine korrekte isometrische Pagode, fiel aber im ursprünglichen Fenster
`Sockel unten [64,192,128,64] ≥ 0.15` mit 0.121 durch. Ursache: Bei 2:1-Isometrie liegt die
breiteste Bodenplatte in der **Bildmitte** (y≈150), nicht am unteren Rand – das Fenster war
falsch gedacht. Das Item prüft jetzt `Himmel oben ≤ 0.02` und `Basis in der Bildmitte
[32,120,192,64] ≥ 0.15`; dasselbe Bild besteht damit (Triage-Klasse `test`, nicht `model`).

### 10.3 Grenzen

- **HTML wird syntaktisch/strukturell geprüft, nicht pixelgenau.** `html_page` und
  `html_js_syntax` finden fehlende Canvas-/Script-Teile, externe Einbindungen und Syntaxfehler;
  sie beweisen nicht, dass die Zeichnung wie eine Pagode aussieht. `voxel_structure` ist bewusst
  weich (Schleifen + Schlüsselwörter), damit Programmierfähigkeit zählt, nicht Stil – ein Modell
  kann den Test mit einer falschen, aber strukturierten Zeichnung bestehen.
- Der PB-Pfad ist stärker (kompiliert, läuft, Pixelanteile), aber weiter grob: Antialiasing und
  Rundung fallen unter die Toleranz, eine künstlerisch schlechte Pagode kann bestehen.
- `node` bzw. `pbcompiler` fehlen → betroffene Checks `skipped`, nie Modellfehler.

