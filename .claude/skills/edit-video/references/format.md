# Format de edit.json

Temps en secondes depuis le début du montage. Positions et boîtes en fractions du cadre. Chemins relatifs au fichier JSON.

```json
{
 "size": [1080, 1920], "fps": 30, "duration": 13.4,
 "music": {"file": "son.mp3", "start": 41.2, "db": 0},
 "intensity": [[0, 0.25], [8.0, 0.45], [8.38, 1], [13.4, 0.9]],
 "fx": {"shake": 0.35, "pulse": 0.3, "rgb": 0.15, "saturation": 0.85, "contrast": 1.15, "vignette": 0.35},
 "text_style": {"font": "BodoniModa", "weight": 800, "react": {"shake": 0.35, "pulse": 0.35}},
 "shots": [
  {"src": "a.mp4", "in": 3.2, "at": 0, "zoom": [1, 1.06], "focus": [0.5, 0.4]},
  {"src": "b.mov", "in": 12.0, "at": 8.425, "enter": "impact"}
 ],
 "panels": [{"src": "c.mp4", "in": 1.0, "at": 9.2, "end": 9.99, "box": [0.03, 0.05, 0.45, 0.9]}],
 "texts": [
  {"text": "ses yeux\nétaient", "times": [6.1, 6.5, 7.2], "end": 8.425, "pos": [0.5, 0.3], "size": 0.13, "behind": true},
  {"text": "miens", "key": true, "at": 8.425, "end": 9.99, "size": 0.4, "behind": true, "react": {"shake": 0.7}}
 ]
}
```

## shots
Un plan dure jusqu'au `at` suivant ; le premier commence à 0.
- `in` : départ dans le rush. `src` : vidéo, photo, ou `null` pour un fond uni (`color`).
- `speed` : constante, ou rampe `[[0, 2], [0.4, 0.4]]` (temps du plan, vitesse). Sous 0,5, il faut un rush à 60 i/s ou plus.
- `focus` : point gardé au centre, fixe ou suivi `[[0, 0.3, 0.5], [1, 0.6, 0.5]]` (t, x, y).
- `zoom` : `[début, fin]` ou images-clés `[[t, z], ...]`.
- `enter` : `cut`, `punch` (sur-zoom bref), `impact` (drop), `whip` (filé), `flash`.
- `voice_db` : garde le son du rush à ce niveau ; la musique baisse dessous. `fx` : surcharge pour ce plan.

`voices` : `[{"src", "in", "dur", "at", "db"}]` pour poser une voix sur d'autres images.

## fx (0 à 1) et intensity
`shake` et `pulse` réagissent aux basses, `rgb` décale les couleurs sur les frappes. Tout est multiplié par `intensity` ;
sans `intensity`, elle suit l'énergie du son. `flash` règle l'entrée du même nom ; `grain` est à 0 par défaut.

## texts
- `mode` : `block`, `build` (défaut si `times`), `word` (un mot à la fois), `karaoke` (phrase affichée, mot chanté en accent).
  Avec `times`, donner un instant par mot, dans l'ordre. `\n` coupe la ligne.
- `key` : `true` ou indices des mots en couleur d'accent. `color`, `accent` : [R, V, B].
- `size` : hauteur du corps en fraction de la largeur, réduite d'office si le mot déborde. `align`, `lead`, `weight`, `upper`.
- `in` : `cut`, `slam`, `pop`, `fade`. `out` : durée du fondu de sortie. `scale` : images-clés, pour faire grossir jusqu'au drop.
- `behind` : derrière le sujet. `react` : `shake`, `pulse`, `rgb`, `glow`.

Texte important dans la zone sûre TikTok : y entre 0,12 et 0,78, x sous 0,86.

Polices fournies (licence OFL) : `BodoniModa` (typo), `PlayfairDisplay-Italic` et `Unbounded` (nuit : phrase, puis mot-clé en
`weight` 800), `Anton-Regular`, `BebasNeue-Regular`. Un chemin vers un autre .ttf marche aussi.

Exemple `nuit` : `{"text": "je rentre pas", "mode": "karaoke", "times": [0.6, 0.9, 1.1], "end": 1.7, "font": "PlayfairDisplay-Italic", "upper": false, "size": 0.07}`

## frame
`{"box": [0.06, 0.4, 0.88, 0.28], "radius": 0.02, "color": [0, 0, 0]}` pose l'image dans un cadre arrondi. Les textes sans `behind`
restent placés sur l'écran entier.
