# 🎵 musique.md — État des connaissances sur les mélodies du B6AC V2

> Journal des découvertes sur le système sonore du SkyRC iMAX B6AC V2 (firmware V1.13).
> **Distinction stricte : FAITS (vérifiés) / SUPPOSITIONS (hypothèses à confirmer).**
> Dernière mise à jour : 30 nov. 2026

---

## 1. FAITS — le matériel et le système d'événements sonores

### Le buzzer
- Pin du buzzer : **bit `0x23.5`** (bit-addressable), basculé par l'ISR.
- **ISR son à `0xAF42`** (se termine en `RETI` à `0xAFF3`), déclenchée par le **timer2**
  (`CLR T2CON.7` à `0xAF58`).
- L'ISR : bascule `0x23.5` à chaque tick, recalcule le rechargement du timer
  (`LCALL 0xDE8A` à `0xAF83`), décrémente un compte à rebours.

### Les événements « beep » (mémoire partagée XRAM)
| Adresse XRAM | Rôle |
|---|---|
| `0x30C:0x30D` | **param de fréquence** (2 octets, pas des Hz — voir §3) |
| `0x225:0x226` | **durée** (2 octets) |
| `0x30F` | drapeau « événement en attente » (1 = à jouer) |
| `0xAFA:0xAF9` | compte à rebours actif |

### Les DEUX schedulers
| Fonction | Usage | Fréquences observées | Gate | Flag |
|---|---|---|---|---|
| **`sub_e31c`** (`0xE31C`) | bips de touche, EN_BUZZ | params 1100-1600 | aucune | **CLR 0x20.5** |
| **`sub_e1af`** (`0xE1AF`) | **les mélodies** | params 2500-4500 | **`[0x35A]`** (SysBuzz) | **SETB 0x20.5** |

- `sub_e31c` range la fréquence dans `[0x5D5:0x5D6]`, `sub_e1af` dans `[0x5C9:0x5CA]`,
  les deux aboutissent à `[0x30C:0x30D]` via `sub_4296`.
- **Réglages buzzer confirmés** : `[0x359]` = KeyBuzz, `[0x35A]` = SysBuzz
  (écrits par la commande USB `0x11` sous-cmd 3 via `sub_ad18` ; lus par le
  constructeur `0x5A` SYSTEM_FEED via `sub_a292`).

### Les 9 sites d'appel de `sub_e31c` (bip de touche)
| Adresse | Param | Durée | Contexte |
|---|---|---|---|
| `0x652F` / `0x6EE3` | 1200 | 5 | EN_BUZZ (0x80) — les 2 générations de protocole |
| `0x7F2D` | 1200 | 5 | bip de touche (`sub_7f25`) |
| `0xC1B2` | 1200 | 5 | bip de touche pendant une charge |
| `0x9866` | 1100 | 20 | `sub_985e` |
| `0x7CB0` | 1600 | 20 | `sub_7ca8` |
| `0x9C01` | 1600 | 10 | séquence de démarrage |
| `0xA9C5` | 1500 | 20 | machine `sub_a949` état '2' (via `sub_19e2`) |
| `0xADBF` | 1100 | 20 | reset usine (cmd 0x11 sub 21) |

### Les sites d'appel de `sub_e1af` (les mélodies)
| Fonction | Param(s) | Durée(s) | Notes |
|---|---|---|---|
| **`sub_c1bb`** (`0xC1BB`) | **4500, 3400, 3000, 4200, 3800** | 60, 60, 60, 60, **90** | **machine à 5 notes** (voir §2) |
| `sub_4794` | 4200 | 60 | note unique |
| `sub_d242` | 3000, 2500 | 25, 30 | machine du démarrage (via handler START 0x05) |
| `sub_ccef` | 1250 | 25 | machine à notes répétées |
| `sub_69D2` | 3000 | 25 | **le bip du STOP (cmd 0xFE)** |

### Autres constantes de fréquence trouvées (banque « mélodie »)
`0x0C80` n'existe pas ; la banque contient : 2500, 3000, 3400, 3800, 4200, **4347 (`0x10FB`, @`0xBA67`)**, 4500, **5000 (`0x1388`, @`0xE0EE`)**.

---

## 2. FAIT — la mélodie de fin de charge : `sub_c1bb`

Machine à états appelée périodiquement par 3 handlers de page (`0xC8A5`, `0xB920`, `0xCBC4`) :

```
compteur dat_822 → note jouée (via sub_e1af) :
  0      param 4500, durée 60
  22     param 3400, durée 60
  44     param 3000, durée 60
  66     param 4200, durée 60
  88     param 3800, durée 90
  200    fin
```

**C'est la mélodie « mi do fa mi + une note »** — 5 notes.

### Validation par enregistrements (les 3 fichiers mp3 fournis par l'utilisateur)

Enregistrement « fin de charge » (202931.mp3) — fréquences mesurées (FFT + passages par zéro) :

| Ordre | Mesuré | Attendue (hypothèse 12 MHz/param) | Écart |
|---|---|---|---|
| 1 | 2665 Hz | 2667 Hz (4500) | 0.1 % |
| 2 | 3530 Hz | 3529 Hz (3400) | 0.03 % |
| 3 | 4000 Hz | 4000 Hz (3000) | 0 % |
| 4 | 2860 Hz | 2857 Hz (4200) | 0.1 % |
| 5 | 3160 Hz | 3158 Hz (3800) | 0.06 % |

→ **5 notes sur 5, correspondance parfaite.**

---

## 3. SUPPOSITION — la formule fréquence ↔ param

**Hypothèse principale : `fréquence = 12 000 000 ÷ param`**
(le param = période du timer, horloge 12 MHz).

- Validée **empiriquement sur les 5 notes** de la fin de charge (tableau ci-dessus).
- Mécanisme matériel exact **non décodé** : `sub_DE8A` calcule un rechargement =
  param + `R7` (où `R7` vient des SFR `0xE9`/`0xF9`) → SFR `0xEA`/`0xFA`.
  Le rôle de ces SFR et le sens du « + R7 » restent inconnus.
- **Ne colle PAS avec la banque des bips de touche** (params 1100-1600) :
  `12e6/1200 = 10000 Hz` serait inaudible, or les bips de touche s'entendent.
  → soit une autre formule pour la banque basse, soit une subtilité du timer.

**Hypothèses secondaires (non testées) :**
- banque basse : `fréquence ≈ param` (1 seul point : 1110 Hz mesuré pour param ≈ 1100)
- le compte à rebours des durées pourrait être prédivisé (~40×) par rapport au
  tick du timer — jamais vérifié

---

## 4. SUPPOSITIONS — les autres mélodies (d'après les enregistrements)

### Mélodie d'ERREUR (mauvais nombre de cellules — 6S tenté sur 1S)
- Enregistrement 203021.mp3 : **6 notes alternées** `[~3194, ~2666]×3`
  (haute-courte 0.28 s / grave-longue 0.45 s) — « sol mi sol mi sol mi ».
- **Hypothèse** : params `[3800, 4500]` (→ 3158 / 2667 Hz) — mais **aucune source
  firmware trouvée** pour cette alternance (les seuls usages de 4500/3800 sont
  dans `sub_c1bb`). ❓
- Première note de l'enregistrement : segment 2869 Hz (0.74 s) ≈ la fin de la
  mélodie de démarrage (2857 Hz = param 4200) fusionnée avec la 1ʳᵉ note d'erreur.

### Mélodie de DÉMARRAGE (« re fa sol »)
- Enregistrement 203040.mp3 : sons à 1110 Hz (0.4 s), 1120 Hz (1.8 s), faible
  1330 Hz (2.4 s), fort 2670 Hz (2.95 s). **Interprétation incertaine.** ❓
- Fin supposée = note 2857 Hz (param 4200, `sub_4794`).
- Les 1110/1120 Hz pourraient être des bips de touche (appuis sur START).

### Le bip du « D » (fin de flash)
- **Pas une mélodie** : produit par le **LDROM** (bootloader) qui accuse réception
  du reboot — indépendant de l'APROM et de ses réglages.

---

## 5. PROBLÈME NON RÉSOLU — `sub_e1af` muet hors contexte de charge

Nos essais (commandes `0x80` → jouer la mélodie depuis l'**état idle**) :

| Essai | Résultat |
|---|---|
| Lecteur bloquant + `sub_e31c` | bip joué mais **watchdog reset** (blocage boucle principale) |
| Lecteur non-bloquant (machine accrochée à la boucle principale @ `0x81D2`) + `sub_e1af` | **aucun son**, pas de reset ✓ (la mécanique marche) |
| Même machine + `sub_e31c` + bip de touche | **bip joué** ✓ (machine/hook/trigger validés) |
| Même machine + `sub_e1af` + porte `[0x35A]` retirée (NOP) | **toujours aucun son** ❓ |

→ La différence restante entre `sub_e31c` (marche) et `sub_e1af` (muet) :
**le flag `0x20.5`** (SETB pour les mélodies) et l'adresse de staging
(`0x5C9` vs `0x5D5`). Le mécanisme « mode mélodie » de l'ISR (machine à états
autour du SFR `0xDA` : valeurs `0x4D`/`0x02`) n'est **pas compris**.
Hypothèse : le mode mélodie dépend d'un état présent uniquement en fin de charge.

**Points à tester (dans l'ordre) :**
1. `sub_e1af` avec `SETB 0x20.5` remplacé par `CLR 0x20.5` → si ça sonne,
   le flag 0x20.5 est la cause.
2. Si ça sonne en mode « bip » : vérifier si le rendu (durées/rythme) est correct.
3. Sinon : l'adresse de staging `0x5C9` est peut-être écrasée par d'autres code
   (trouver les écrivains de `0x5C9`).

---

## 6. État actuel du chargeur (30 nov. 2026)

- Firmware **patché** : machine à mélodie non-bloquante en espace libre
  (`0xE500` machine, `0xE580` play_note, `0xE600` trigger, table @ `0xE5C0`),
  accrochée à la boucle principale (`0x81D2`), commande `0x80` → joue la table.
- Porte `[0x35A]` de `sub_e1af` **retirée** (NOP) — à reverter si besoin.
- Table actuelle = les 5 notes de la fin de charge (params exacts du firmware).
- Outils : `client_b6ac.py --melody [0|1|2]` (le sélecteur 1/2 n'est pas
  implémenté dans la machine actuelle).
- Analyse audio : `analyze_beeps.py` (FFT + passages par zéro sur WAV).
- Enregistrements : `20261130_20*.mp3` (fin, erreur, session complète, essais).
