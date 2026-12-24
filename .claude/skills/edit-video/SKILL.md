---
name: edit-video
description: Monte un "edit" vidéo court (TikTok, Reels, Shorts) calé sur la musique à partir des rushes de l'utilisateur - cuts sur les basses, montée puis drop, texte cinétique qui vibre avec le son, mot-clé géant derrière le sujet, panneaux percussifs. À utiliser quand l'utilisateur parle d'edit, d'édite, de montage sur une musique, de texte qui bouge avec le son, de sync beat/drop, fournit des rushes et un son à monter, ou donne un edit de référence (TikTok, fichier) à analyser ou à imiter. Pas pour un vlog ou un short parlé sans musique dominante.
---

# Edit vidéo calé sur le son

Le son commande tout : on l'analyse d'abord, puis on pose l'image et le texte dessus. Les règles
ci-dessous viennent de mesures sur trois edits de référence (détail et chiffres : `references/analyse.md`).

## Les règles

1. **Un drop, un avant, un après.** Avant : peu de basses, plans longs, texte qui raconte. Après : l'image frappe.
   Drop entre 50 et 62 % de la durée sur un edit de 13 à 18 s.
2. **On coupe sur la basse, 1 à 2 images après.** Le cut tombe 40 à 60 ms après l'attaque de la basse
   (`hits.bass`), pas sur la grille de tempo : l'alignement sur les temps théoriques ne dépasse guère le hasard.
3. **Après le drop, chaque basse change l'image** : cut, panneau ou impact. Aucune basse forte sans réponse visuelle,
   et pas de changement gratuit entre deux basses.
4. **Le texte suit la voix, mot par mot**, à l'instant où le mot est dit. Un mot posé ne bouge plus de place.
5. **Un seul mot-clé par phrase** : rouge, 3 à 4 fois plus grand, seul à l'écran, derrière le sujet. C'est lui qui tombe sur le drop.
6. **L'intensité monte.** Vibration, pulsation et halo sont multipliés par `intensity` (≈ 0,25 au début, 1 au drop).
   Tout au maximum dès la première seconde tue le drop.
7. **Image sombre et désaturée, un seul accent** (rouge). C'est ce qui rend le texte lisible sans contour.
8. **Boucler** : le dernier plan reprend la suite du premier.

**Vibration du texte.** Dans les références, les lettres sont quasi immobiles (moins de 2 px sur 1080) : la sensation
de vibration vient des apparitions sèches et des impacts de l'image. L'utilisateur, lui, demande un texte qui vibre et
s'intensifie. Partir donc de `react.shake` et `react.pulse` à 0,35 ; monter à 0,7-1 s'il en veut plus, 0 pour coller aux références.

## Trois styles

| Style | Pour | Texte | Après le drop |
|---|---|---|---|
| `typo` | un sujet net, des paroles fortes | Bodoni capitales, `build` puis mot-clé géant `behind` | panneaux et cuts sur chaque basse |
| `nuit` | ambiance, plans de route, mélancolie | petit italique centré en `karaoke`, mot-clé étendu rouge à halo | un seul long plan ralenti |
| `rafale` | beaucoup de rushes variés | titre fixe, image dans un `frame` | un plan toutes les 0,17 à 0,5 s |

## Déroulé

Installer une fois : `pip install -r requirements.txt` (dans un venv) ; `ffmpeg` requis. Travailler dans un dossier hors du dépôt.

1. **Matière.** Il faut les rushes et le son (fichier audio, ou vidéo dont on prend le son). S'il manque le son, le demander :
   sans lui il n'y a pas d'edit. S'il donne une référence à imiter, l'analyser avant (voir plus bas).
2. **Rushes.** `python scripts/scan_clips.py rushes/* -o scan/`, puis **regarder chaque planche** `scan/*.jpg`.
   Les pics d'action sont des indices ; le choix se fait à l'œil : sujet net, geste lisible, regard.
3. **Son.** `python scripts/audio.py son.mp3` : drop, basses, énergie. Choisir le passage.
4. **Brouillon.** `python scripts/plan_edit.py son.mp3 scan/clips.json --style typo -o edit.json`.
   Les `at` des plans sont déjà calés ; changer `src`, `in`, `focus` librement, ne déplacer un `at` que vers une autre basse + 0,045 s.
5. **Texte et effets.** Compléter `edit.json` (format et exemples : `references/format.md`). Le geste de l'action doit tomber
   sur la basse : si le coup est à `t` dans le rush et le cut à `at`, régler `in` pour que `t` arrive sur une frappe.
   Aucun outil ne transcrit les paroles ici : les demander, ou les prendre dans la légende, et caler les mots sur
   `_reperes.voix_ou_caisse`. Ne pas inventer de paroles.
6. **Vérifier avant de rendre en entier.** `render_edit.py edit.json --still 6.1 a.jpg` sur chaque texte, puis `-o test.mp4 --draft`.
7. **Contrôle.** `python scripts/analyze_reference.py test.mp4 -o ctrl/` puis regarder `ctrl/sheet.jpg` et `ctrl/timeline.png`.
   Attendu : `cuts_sur.basse.hit` ≥ 0,8 après le drop, `retard_cuts.low` entre 20 et 70 ms, le plus gros changement d'image sur le drop.
   Si un nombre s'en écarte, corriger les `at`, pas le seuil.
8. **Rendu final** : `render_edit.py edit.json -o edit.mp4`. Livrer avec une phrase sur les choix, et proposer un réglage précis (plus de vibration, autre mot-clé).

Le premier texte `behind` télécharge un modèle de détourage (176 Mo, GitHub) ; compter ensuite environ 1 s de calcul par image, gardé en cache.
Le détourage est taillé pour les personnes ; sur un objet seul ou une image très sombre, contrôler un `--still` et retirer `behind` s'il bave.

## Analyser une référence

`python scripts/analyze_reference.py ref.mp4 -o ref/` puis lire `sheet.jpg` avant les chiffres.
- vidéo couchée : `--rotate 90|270` ; edit posé dans un cadre : `--crop X,Y,W,H`, sinon les cuts sont sous-comptés ;
- texte : `--text T0,T1,X,Y,W,H,red` sur une lettre dégagée donne la vibration réelle en px ;
- comparer `hit` à `chance` : avec beaucoup de frappes, 55 % d'alignement peut n'être que du hasard ;
- un `retard_cuts` au-delà de 100 ms signale souvent une copie désynchronisée : ne pas reproduire ce retard.

TikTok : `yt-dlp` marche si les hôtes `tiktok.com` et les CDN vidéo sont autorisés ; sinon demander le fichier.

## Droits

Monter avec les images de l'utilisateur. Les références servent à mesurer, pas à fournir des plans. Pour une musique
commerciale, conseiller de publier avec le son officiel de la plateforme.
