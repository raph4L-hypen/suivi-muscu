# Ce que mesurent les trois références

Mesures faites avec `scripts/analyze_reference.py`, complétées par une lecture image par image. Trois vidéos : ce sont
des repères de style, pas des lois.

| | 1. « His eyes were like mine » (`typo`) | 2. « Habits » moto de nuit (`nuit`) | 3. « everything men like » (`rafale`) |
|---|---|---|---|
| Durée, format | 13,4 s, 16:9 couché à 90° dans du 9:16 | 17,6 s, 16:9 | 52,8 s, 16:9 dans un cadre arrondi, titre fixe |
| Drop | 8,38 s (62 %) | 8,84 s (50 %) | relance à 33 s après 9 s de quasi-silence |
| Énergie avant → après | 0,15 → 0,65 | 0,3 → 0,55 | 0,03 → 0,55 |
| Plan médian | 1,0 s | 1,5 s | 0,33 s (mini 0,1 s) |
| Cuts détectés | 10 | 9 (fondus au noir compris) | 104 |
| Retard image / basse | 60 ms | 40 ms | 240 ms, constant sur toute la vidéo |

## Son et cuts

- **Réf. 1.** Après le drop il y a 7 basses (8,38 / 9,17 / 9,69 / 9,95 / 10,99 / 11,78 / 12,56 s) et 7 changements
  d'image, chacun 1 à 2 images plus tard. Aucun autre événement entre elles.
- **Réf. 2.** Une basse toutes les 0,55 s ; les cuts tombent sur l'une d'elles, toutes les 2 à 4 basses, avec 0 à 120 ms de
  retard. Exception voulue : le cut du drop part 2 images *avant* la basse, dans le noir, et le mot « HIGH » s'allume dessus.
- **Réf. 3.** Les cuts suivent les percussions (surtout les aigus) avec un retard fixe de 240 ms, identique dans les deux moitiés.
  Hypothèse la plus simple : copie republiée avec un son décalé. À ne pas imiter. Une fois ce retard retiré, 67 % des
  cuts sont à ±45 ms d'une frappe, contre 44 % au hasard.
- Les cuts ne suivent **pas** la grille de tempo : 20 à 45 % d'alignement sur les temps, pour 26 à 28 % au hasard.
- Le silence sert d'élan : la réf. 3 tient un seul plan lent de 9 s dans le creux, avec un éclair d'exposition à l'entrée et à la sortie.

## Texte et son

- **Réf. 1.** Les mots s'ajoutent un par un avec la voix, capitales blanches Didone empilées, chacun à sa place définitive.
  Le dernier mot de la phrase remplace tout : rouge pur, 80 % de la largeur, **derrière** le sujet
  (BABY, THREE, ME, MINE). Il reste 0,6 à 1,5 s puis part avec le cut. « MINE » apparaît sur la même image que le drop.
- **Réf. 2.** Phrase entière en petit italique blanc (≈ 8 % de la largeur), centrée, le mot chanté passe au rouge.
  Le mot-clé (ALONE, PAIN, HIGH) est seul, en capitales très larges, rouge avec halo, entrée et sortie en fondu de 4 images.
- **Réf. 3.** Titre et compteur fixes, aucun lien avec le son : tout le rythme est dans l'image.
- **Vibration mesurée des lettres** (px pour 1080 de large) : BABY 0,0 ; ME 0,7 ; MINE 1,0 ; ALONE 0,2 ; PAIN 1,1 ; HIGH 1,2.
  Le texte ne tremble donc pas. L'énergie vient de l'apparition instantanée, du saut de taille (≈ ×2,5) et du changement de couleur.

## Image et son

- **Impact du drop (réf. 1)** : première image très zoomée et floue, en place 3 images plus tard. Préréglage `enter: "impact"`.
- **Panneaux percussifs (réf. 1)** : à la 2e et à la 3e basse, une bande verticale d'un autre plan se plaque à gauche
  puis à droite, filé vertical et surexposition sur 3 images ; la basse suivante remplace tout par ce plan. Voir `panels`.
- **Zooms lents** vers le sujet pendant les plans tenus ; pas de tremblé permanent.
- **Boucle (réf. 1)** : le dernier plan est le même que le premier, la lecture recommence sans couture.
- **Couleur** : fond presque noir, désaturé, vignette ; le rouge n'appartient qu'au texte.
