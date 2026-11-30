#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Tiny i18n helper shared by the tools in this directory.

Behaviour
---------
  - default language: English
  - French is enabled by the -fr/--fr flag (--lang=fr works too)
  - -en/--en or --lang=en forces English back

T("english text", kw=...) returns the (possibly translated) text, formatted
with the given keyword arguments. T("same in both") is fine too.
"""
import os
import sys

_fr = False

FR = {
    # ---- shared
    "\n* done": "\n* terminé",
    "* done": "* terminé",
    "canceled": "annulé",
    "=== then flash ===": "=== flash ensuite ===",
    "# wait ~10 s": "# attendre ~10 s",

    # ---- tension_b6ac
    "CSV log file": "fichier CSV de journal",
    "* 1 Hz monitor — read-only (Ctrl-C to stop)\n":
        "* moniteur 1 Hz — lecture seule (Ctrl-C pour arrêter)\n",
    "State": "État",
    "-- read failed --": "-- lecture KO --",

    # ---- client_b6ac
    "* opened {vid:#06x}:{pid:#06x} iface {iface} — read-only polls":
        "* ouvert {vid:#06x}:{pid:#06x} iface {iface} — polls lecture seule",
    "* CMD 0x88 (USB_UPDATE) sent — the charger should re-enumerate as ISP":
        "* CMD 0x88 (USB_UPDATE) envoyé — le chargeur doit ré-énumérer en ISP",
    "ERROR: {st}": "ERREUR : {st}",
    "device {vid:#06x}:{pid:#06x} not found":
        "device {vid:#06x}:{pid:#06x} introuvable",
    "continuous poll duration in s": "durée du poll continu en s",
    "CSV log file (--loop mode)": "fichier CSV de log (mode --loop)",
    "print raw hex frames": "affiche les trames hex",
    "send CMD 0x88 → switch the charger to ISP mode (update)":
        "envoie CMD 0x88 → bascule le chargeur en mode ISP (update)",
    "play a melody via CMD 0x80 (0=finish, 1=error, 2=start)":
        "joue une mélodie via CMD 0x80 (0=fin, 1=erreur, 2=démarrage)",
    "* CMD 0x80 melody #{sel} sent — listen! (0=finish 1=error 2=start)":
        "* CMD 0x80 mélodie n°{sel} envoyée — écoute ! (0=fin 1=erreur 2=démarrage)",
    "send CMD 0x80 (EN_BUZZ) → beep + ISP mode":
        "envoie CMD 0x80 (EN_BUZZ) → bip + mode ISP",
    "* CMD 0x80 (EN_BUZZ) sent — beep? then ISP mode. "
    "Back to normal: python3 flasher_b6ac.py --reset-ap":
        "* CMD 0x80 (EN_BUZZ) envoyé — bip ? puis mode ISP. "
        "Retour normal : python3 flasher_b6ac.py --reset-ap",

    # ---- extract_b6ac
    "not an exe (missing MZ magic)": "pas un exe (magic MZ absent)",
    "missing PE signature": "signature PE absente",
    "unknown optional magic 0x{magic:04X}": "magic optionnel inconnu 0x{magic:04X}",
    "RVA 0x{rva:X} outside file": "RVA 0x{rva:X} hors fichier",
    "RVA 0x{rva:X} outside sections": "RVA 0x{rva:X} hors sections",
    "no resource section": "aucune section de ressources",
    "firmware resource not found (type BINARY, ID 133)":
        "ressource firmware introuvable (type BINARY, ID 133)",
    "* resource '{tname}' extracted from {f}":
        "* ressource '{tname}' extraite de {f}",
    "* resource: {n} bytes": "* ressource : {n} o",
    "  ⚠ size > 64 KB (APROM) — probably the wrong resource":
        "  ⚠ taille > 64 Ko (APROM) — probablement pas la bonne ressource",
    "* 16-bit sum: 0x{s:04X}": "* somme 16 bits : 0x{s:04X}",
    "* signature found: {label} ✓": "* signature trouvée : {label} ✓",
    "  ⚠ no recognized B6AC signature — check the resource":
        "  ⚠ aucune signature B6AC reconnue — vérifier la ressource",
    "  ⚠ first byte is not an LJMP — not a valid 8051 APROM":
        "  ⚠ le premier octet n'est pas un LJMP — pas un APROM 8051 valide",
    "✓ written to {out}": "✓ écrit dans {out}",
    "\n✓ written to {out}": "\n✓ écrit dans {out}",
    "* then flash: python3 firmware_update.py -i {out}":
        "* flash ensuite : python3 firmware_update.py -i {out}",
    "output file (default: <exe>_firmware.bin)":
        "fichier de sortie (défaut : <exe>_firmware.bin)",

    # ---- firmware_update
    "✗ cannot read {path}: {e}": "✗ impossible de lire {path} : {e}",
    "* file: {path}": "* fichier : {path}",
    "✗ empty file": "✗ fichier vide",
    "* size: {n} bytes": "* taille : {n} o",
    "✗ size > 65536 (64 KB APROM) — REFUSED":
        "✗ taille > 65536 (APROM 64 Ko) — REFUS",
    "  ↳ standard V1.13 size ✓": "  ↳ taille standard V1.13 ✓",
    "  ⚠ unusual size (standard = 58418 bytes)":
        "  ⚠ taille inhabituelle (standard = 58418 o)",
    "✗ first byte is not an LJMP (0x02) — probably not a valid image. "
    "Use --force to override.":
        "✗ le 1er octet n'est pas un LJMP (0x02) — image probablement invalide. "
        "--force pour ignorer.",
    "✗ reset vector target outside code range — REFUSED. Use --force to override.":
        "✗ cible du reset vector hors plage code — REFUS. --force pour ignorer.",
    "* diff vs stock V1.13: {n} bytes changed":
        "* diff vs V1.13 original : {n} octets modifiés",
    "* diff vs stock: different sizes ({a} vs {b})":
        "* diff vs original : tailles différentes ({a} vs {b})",
    "\n[1/5] entering ISP mode (CMD 0x88)…":
        "\n[1/5] entrée en mode ISP (CMD 0x88)…",
    "  ⚠ SiLabs bridge unavailable ({e}) — the charger may already be "
    "in ISP, continuing":
        "  ⚠ pont SiLabs indisponible ({e}) — le chargeur est peut-être déjà "
        "en ISP, on continue",
    "waiting for ISP mode": "attente du mode ISP",
    "[2/5] LDROM stabilization ({s} s)…":
        "[2/5] stabilisation du LDROM ({s} s)…",
    "stabilizing": "stabilisation",
    "[3/5] waiting for ISP mode (0x{vid:04X}:0x{pid:04X})…":
        "[3/5] recherche du mode ISP (0x{vid:04X}:0x{pid:04X})…",
    "✗ ISP mode not detected — replug/power the charger and re-run":
        "✗ mode ISP non détecté — rebrancher/allumer le chargeur et relancer",
    "  ✓ ISP detected — stabilizing…": "  ✓ ISP détecté — stabilisation…",
    "  ✓ START sent (size {n})": "  ✓ START envoyé (taille {n})",
    "  ✗ START rejected ({e}) — the LDROM is not ready; re-run the command "
    "as-is in ~15 s (never retry the START alone)":
        "  ✗ START refusé ({e}) — le LDROM n'est pas prêt ; relancer la commande "
        "telle quelle dans ~15 s (ne PAS retenter le START seul)",
    "  ✓ {n} chunks sent ({t:.1f}s)": "  ✓ {n} chunks envoyés ({t:.1f}s)",
    "  ✓ FIN sent — verifying…": "  ✓ FIN envoyé — vérification…",
    "✗ no verification reply — the charger stays in ISP, re-run":
        "✗ pas de réponse de vérification — le chargeur reste en ISP, relancer",
    "  * LDROM reply: checksum = 0x{rx:04X} (expected 0x{chk:04X})":
        "  * réponse LDROM : checksum = 0x{rx:04X} (attendu 0x{chk:04X})",
    "waiting for ISP (reboot)": "recherche ISP (reboot)",
    "  ⚠ ISP device gone (already rebooted?)":
        "  ⚠ device ISP absent (déjà rebooté ?)",
    "  ✓ 'D' sent": "  ✓ 'D' envoyé",
    "[5/5] health check…": "[5/5] contrôle de santé…",
    "waiting for charger": "attente du chargeur",
    "  ⚠ SiLabs bridge did not reappear — check the charger manually":
        "  ⚠ pont SiLabs non réapparu — vérifier le chargeur manuellement",
    "  ✓ charger alive: CoreType {core}, raw {raw}":
        "  ✓ chargeur vivant : CoreType {core}, raw {raw}",
    "  ⚠ no reply — re-check in a few seconds":
        "  ⚠ pas de réponse — re-vérifier dans quelques secondes",
    "Flash {img} ({n} bytes) ? [y/N] ": "Flasher {img} ({n} o) ? [o/N] ",
    "\n✗ FLASH NOT VERIFIED — the charger STAYS in ISP mode.":
        "\n✗ FLASH NON VÉRIFIÉ — le chargeur RESTE en mode ISP.",
    "  → re-run the command as-is in 10-30 s (no reboot, no power-cycle)":
        "  → relancer la commande telle quelle dans 10-30 s "
        "(pas de reboot, pas de coupure)",
    "\n✓✓ FLASH VERIFIED — sum 0x%04X confirmed by the LDROM":
        "\n✓✓ FLASH VÉRIFIÉ — somme 0x%04X confirmée par le LDROM",
    "* --no-reset: the charger stays in ISP":
        "* --no-reset : le chargeur reste en ISP",
    "firmware file (.bin)": "fichier firmware (.bin)",
    "no confirmation": "sans confirmation",
    "skip reset vector checks": "ignorer les contrôles de reset vector",
    "wait after entering ISP (s, default 12)":
        "attente après l'entrée ISP (s, défaut 12)",
    "do not reboot the APROM": "ne pas rebooter l'APROM",

    # ---- flasher_b6ac
    "* waiting for ISP mode (0x{vid:04X}:0x{pid:04X}) — CMD 0x88 or "
    "SYSTEM UPDATE menu…":
        "* attente du mode ISP (0x{vid:04X}:0x{pid:04X}) — CMD 0x88 ou "
        "menu SYSTEM UPDATE…",
    "ISP device 0E6A:030B not present": "device ISP 0E6A:030B absent",
    "✓ 'D' sent ({n} bytes) → reboot APROM":
        "✓ 'D' envoyé ({n} o) → reboot APROM",
    "✗ ISP mode not detected (0E6A:030B not present)":
        "✗ mode ISP non détecté (0E6A:030B absent)",
    "✓ charger detected in ISP mode (0x{vid:04X}:0x{pid:04X})":
        "✓ chargeur en mode ISP détecté (0x{vid:04X}:0x{pid:04X})",
    "  stabilizing {i}/3…": "  stabilisation {i}/3…",
    "  SetFeature OK ({n} bytes)": "  SetFeature OK ({n} o)",
    "* DFU channel ready — replies via GET_REPORT 0xA1 / EP 0x{ep:02X}":
        "* canal DFU prêt — réponses par GET_REPORT 0xA1 / EP 0x{ep:02X}",
    "* image {img}: {n} bytes, 16-bit sum = 0x{chk:04X}":
        "* image {img} : {n} o, somme 16 bits = 0x{chk:04X}",
    "✗ invalid image size (0 < size <= 65536)":
        "✗ taille d'image invalide (0 < size <= 65536)",
    "=== plan: START(0x33,{size}) + {n} chunks of 64 bytes + FIN(0x22) + "
    "GET_REPORT verify":
        "=== plan : START(0x33,{size}) + {n} chunks de 64 o + FIN(0x22) + "
        "vérification GET_REPORT",
    "* --dry-run: nothing written (add --flash --yes to flash)":
        "* --dry-run : rien d'écrit (ajoutez --flash --yes pour flasher)",
    "✗ --flash requires --yes": "✗ --flash exige --yes",
    "✓ START sent ({n} bytes) — size {size} = 0x{size:06X}":
        "✓ START envoyé ({n} o) — taille {size} = 0x{size:06X}",
    " (attempt {n})": " (essai {n})",
    "  START attempt {n}: {e} — single attempt only, aborting":
        "  START essai {n} : {e} — un seul essai, abandon",
    "✗ START rejected — DO NOT reboot; wait longer and re-run":
        "✗ START refusé — NE PAS rebooter ; attendre plus longtemps et retenter",
    "✓ {n} chunks sent": "✓ {n} chunks envoyés",
    "✓ FIN sent — verifying (GET_REPORT 0xA1)…":
        "✓ FIN envoyé — vérification (GET_REPORT 0xA1)…",
    "✗ no verification reply — DO NOT reboot, retry in ISP":
        "✗ pas de réponse de vérification — NE PAS rebooter, retenter en ISP",
    "* LDROM reply: {hex} — checksum read = 0x{rx:04X}":
        "* réponse LDROM : {hex} — checksum lu = 0x{rx:04X}",
    "\n✓✓ FLASH VERIFIED — {n} bytes, sum 0x{chk:04X} confirmed by the LDROM "
    "({t:.1f}s)":
        "\n✓✓ FLASH VÉRIFIÉ — {n} o, somme 0x{chk:04X} confirmée par le LDROM "
        "({t:.1f}s)",
    "\n✗ SUM MISMATCH (expected 0x{chk:04X}, read 0x{rx:04X}) — "
    "DO NOT reboot, retry in ISP":
        "\n✗ SOMME DIFFÉRENTE (attendu 0x{chk:04X}, lu 0x{rx:04X}) — "
        "NE PAS rebooter, retenter en ISP",
    "wait for the ISP device and test the channel":
        "attend le device ISP et teste le canal",
    "plan without writing": "plan sans écriture",
    "real flash": "flash réel",
    "confirm the real flash": "confirme le flash réel",
    "send 'D' (reboot APROM)": "envoie 'D' (reboot APROM)",
    "ISP mode wait timeout (s)": "timeout d'attente du mode ISP (s)",

    # ---- patcher_b6ac / patcherv2_b6ac
    "B6AC V2 FIRMWARE PATCHER": "PATCHEUR FIRMWARE B6AC V2",
    "PATCHER V2 — ALL FIELDS": "PATCHEUR V2 — TOUS LES CHAMPS",
    "OFFICIAL": "OFFICIEL",
    "NEW": "NOUVEAU",
    "BATT/PROGRAM (screen)": "BATT/PROGRAM (écran)",
    "IMAX-B6AC (info screen)": "IMAX-B6AC (écran info)",
    "SKYRC (info screen)": "SKYRC (écran info)",
    "FW: 1.13 (screen)": "FW: 1.13 (écran)",
    "USB version (minor)": "Version USB (minor)",
    "LiPo end voltage (mV)": "Fin charge LiPo (mV)",
    "LiPo discharge cutoff (mV)": "Cutoff décharge LiPo (mV)",
    "LiHV discharge cutoff (mV)": "Cutoff décharge LiHV (mV)",
    "LiFe discharge cutoff (mV)": "Cutoff décharge LiFe (mV)",
    "Pb discharge cutoff (mV)": "Cutoff décharge Pb (mV)",
    "↑/↓ move · Enter edit · Esc cancel · s save · q quit":
        "↑/↓ déplacer · Entrée éditer · Échap annuler · s sauver · q quitter",
    "⚠ unsaved changes": "⚠ modifications non sauvegardées",
    " ⚠ outside manual range (4180-4250)": " ⚠ hors plage manuel (4180-4250)",
    " ⚠ outside range ({a}-{b})": " ⚠ hors plage ({a}-{b})",
    "✓ {label} → {value}": "✓ {label} → {value}",
    "✓ saved: {file} — {n} bytes changed, sum 0x{s:04X}":
        "✓ sauvegardé : {file} — {n} octets modifiés, somme 0x{s:04X}",
    "unsaved changes — s to save, q to quit anyway":
        "modifications non sauvegardées — s pour sauver, q pour quitter quand même",
    "s to save, q to quit anyway": "s pour sauver, q pour quitter quand même",
    "field {cur}/{total} (thresholds {t} · strings {s})":
        "champ {cur}/{total} (seuils {t} · textes {s})",
    "no .bin image found — run first:":
        "image .bin introuvable — lance d'abord :",

    # ---- dis8051
    "; 8051 disassembly — {n} bytes, base {base}":
        "; désassemblage 8051 — {n} octets, base {base}",
    "; reachable code: {c} bytes; data: {d}":
        "; code atteignable: {c} octets ; données: {d}",
    "\n; ---------------- function {nm} ----------------":
        "\n; ---------------- fonction {nm} ----------------",
    "  ; data @0x{a:04X}": "  ; données @0x{a:04X}",
    "  ; -> data": "  ; -> données",
    "== {img}: {n} bytes, {f} LCALL functions detected ==":
        "== {img}: {n} octets, {f} fonctions LCALL détectées ==",
    "-- functions (address, called from n sites, size until next flow jump) --":
        "-- fonctions (adresse, appelée depuis n sites, taille jusqu'au prochain "
        "saut de flux) --",
    "{n} call(s): {sites}": "{n} appel(s): {sites}",
    "-- referenced strings (immediate DPTR) --":
        "-- chaînes référencées (DPTR immédiat) --",
    '  0x{t:04X}: "{s}"  <- from {sites}':
        '  0x{t:04X}: "{s}"  <- depuis {sites}',
    "-- referenced data tables (DPTR to non-code area, >= 8 bytes) --":
        "-- tables de données référencées (DPTR vers zone non-code, "
        ">= 8 octets) --",
    "  0x{a:04X}..0x{b:04X} ({n} bytes) <- from {sites}":
        "  0x{a:04X}..0x{b:04X} ({n} o) <- depuis {sites}",
    "-- JMP @A+DPTR sites (switch tables): {sites} --":
        "-- sites JMP @A+DPTR (tables de switch): {sites} --",
    "none": "aucun",
    "== constants >= 2, by decreasing frequency ==":
        "== constantes >= 2, par fréquence décroissante ==",
    "code={c} data={d} functions={f}": "code={c} data={d} fonctions={f}",
    "image base address (default 0)": "adresse de base de l'image (défaut 0)",
    "output prefix (default: <image>)": "préfixe de sortie (défaut : <image>)",

    # ---- patcher_melody
    " MELODY PATCHER B6AC V2 ": " PATCHER MÉLODIE B6AC V2 ",
    "OFFICIAL (read-only)": "OFFICIEL (lecture seule)",
    "NEW (solfège, e.g. do / sol7)": "NOUVEAU (solfège, ex. do / sol7)",
    "Note": "Note",
    "(unchanged)": "(inchangée)",
    "↑/↓ move · Enter edit · Esc cancel · s save · q quit":
        "↑/↓ déplacer · Entrée éditer · Échap annuler · s sauver · q quitter",
    "(empty field + Enter = keep the original note)":
        "(champ vide + Entrée = note d'origine)",
    "⚠ unsaved changes": "⚠ modifications non sauvegardées",
    "line {n}: original note kept": "ligne {n} : note d'origine conservée",
    "✓ line {n}: {note} → {p} ({f:.1f} Hz){w}":
        "✓ ligne {n} : {note} → {p} ({f:.1f} Hz){w}",
    " ⚠ outside 500-6000 Hz": " ⚠ hors plage 500-6000 Hz",
    "✓ saved {out} — {d} bytes changed, sum 0x{c:04X}":
        "✓ sauvegardé {out} — {d} octets modifiés, somme 0x{c:04X}",
    "unsaved changes — s to save, q to quit anyway":
        "modifications non sauvegardées — s pour sauver, q pour quitter quand même",
    "empty note": "note vide",
    "unknown note: {t!r} (do/re/mi/fa/sol/la/si)":
        "note inconnue : {t!r} (do/re/mi/fa/sol/la/si)",
    "param out of range: {p}": "param hors plage : {p}",
    '✗ invalid line: {l!r} (expected "note | note")':
        '✗ ligne invalide : {l!r} (attendu "note | note")',
    "✗ unexpected size: {n} (expected {s})":
        "✗ taille inattendue : {n} (attendu {s})",
    "✗ bad block signature at {a:#06x}":
        "✗ signature de bloc invalide à {a:#06x}",
    "✗ the machine table (0xE5C0) is not in this image":
        "✗ la table machine (0xE5C0) n'existe pas dans cette image",
    "✗ --config and --notes are mutually exclusive":
        "✗ --config et --notes sont exclusifs",
    "✗ the table must have 5 lines (found {n})":
        "✗ le tableau doit avoir 5 lignes (trouvé {n})",
    "✗ line {n}: column 1 = {c!r} but the image has {name}{oct} "
    "({p}, {cents:+.1f} cents) — --force to ignore":
        "✗ ligne {n} : colonne 1 = {c!r} mais l'image contient {name}{oct} "
        "({p}, {cents:+.1f} cents) — --force pour ignorer",
    "✗ provide --config, --notes or --restore":
        "✗ fournir --config, --notes ou --restore",
    "✗ 5 notes expected (found {n})": "✗ 5 notes attendues (trouvé {n})",
    "  ⚠ {n} = {f:.0f} Hz outside useful range (500-6000 Hz)":
        "  ⚠ {n} = {f:.0f} Hz hors plage utile (500-6000 Hz)",
    "✗ --durations: 5 values 1..255 expected":
        "✗ --durations : 5 valeurs 1..255 attendues",
    "* {inp}: {n} bytes — target {t}":
        "* {inp} : {n} o — cible {t}",
    "* dry-run: nothing written": "* dry-run : rien écrit",
    "✗ --out required (or --dry-run)": "✗ --out requis (ou --dry-run)",
    "✗ --out == --in: add --yes": "✗ --out == --in : ajouter --yes",
    "* {d} bytes changed — size {n} bytes — checksum {c:#06x}":
        "* {d} octets modifiés — taille {n} o — checksum {c:#06x}",
    "✗ checksum {c:#06x} != expected {e:#06x}":
        "✗ checksum {c:#06x} != attendu {e:#06x}",
    "* written {out}": "* écrit {out}",
    "\n=== then flash ===": "\n=== flash ensuite ===",
    "# wait ~10 s": "# attendre ~10 s",
    "source image (default: stock APROM)":
        "image source (défaut : APROM d'origine)",
    "output image": "image de sortie",
    "2-column note table": "tableau de notes 2 colonnes",
    '5 notes as text (e.g. "do do sol sol la")':
        '5 notes en texte (ex. "do do sol sol la")',
    "octave for the new notes (default 7)":
        "octave des nouvelles notes (défaut 7)",
    "5 durations in ticks (e.g. 60,60,60,60,90)":
        "5 durées en ticks (ex. 60,60,60,60,90)",
    "patch target": "cible du patch",
    "restore the SkyRC melody (official params)":
        "restaure la mélodie SkyRC (params officiels)",
    "ignore column-1 mismatches": "ignorer les écarts de la colonne 1",
    "show the plan without writing": "affiche le plan sans écrire",
    "allow --out == --in": "autorise --out == --in",
    "expected 16-bit checksum": "checksum 16 bits attendu",

    # ---- patcher_melodyv2
    " MELODY PATCHER V2 — 12 NOTES ": " PATCHER MÉLODIE V2 — 12 NOTES ",
    "OFFICIAL": "OFFICIEL",
    "NEW (solfège / silence)": "NOUVEAU (solfège / silence)",
    "DURATION": "DURÉE",
    "↑/↓ row · ←/→ column · Enter edit · Esc cancel · s save · q quit":
        "↑/↓ ligne · ←/→ colonne · Entrée éditer · Échap annuler · s sauver · q quitter",
    'note: do, re, mi, fa, sol, la, si (optional octave: do7) ; "silence" = muted slot':
        'note : do, re, mi, fa, sol, la, si (octave optionnelle : do7) ; '
        '« silence » = slot muet',
    "(new)": "(nouveau)",
    "silence": "silence",
    "orig {d}": "orig {d}",
    "eighth": "croche",
    "quarter": "noire",
    "line {n}: silence": "ligne {n} : silence",
    "✓ line {n}: {note} → {p} ({f:.1f} Hz)":
        "✓ ligne {n} : {note} → {p} ({f:.1f} Hz)",
    "set a note first (NEW column)": "définir d'abord une note (colonne NOUVEAU)",
    "line {n}: duration = {d}": "ligne {n} : durée = {d}",
    "✗ {n} notes maximum": "✗ {n} notes maximum",
    "✗ --durations must have as many values as --notes":
        "✗ --durations doit avoir autant de valeurs que --notes",
    "✗ unknown duration: {d!r} (q/e)": "✗ durée inconnue : {d!r} (q/e)",
    "* {inp}: {n} bytes — APROM v2 (12 slots)":
        "* {inp} : {n} o — APROM v2 (12 slots)",
    "* {n} bytes, {d} bytes changed, checksum {c:#06x}":
        "* {n} o, {d} octets modifiés, checksum {c:#06x}",
    "* restored {out} — {n} bytes, sum 0x{c:04X}":
        "* restauré {out} — {n} o, somme 0x{c:04X}",
    "# then test over USB: python3 client_b6ac.py --melody-1":
        "# puis tester par USB : python3 client_b6ac.py --melody-1",
    "✗ unexpected size: {n} (expected {a} or {b})":
        "✗ taille inattendue : {n} (attendu {a} ou {b})",
    "✗ unexpected site at {a:#06x}": "✗ site inattendu à {a:#06x}",
    "✗ free zone neither blank nor patched — --force to ignore":
        "✗ zone libre ni vierge ni patchée — --force pour ignorer",
    "unknown note: {t!r}": "note inconnue : {t!r}",
    "notes (max 12): do, re…, silence": "notes (max 12) : do, re…, silence",
    "durations: q(uarter)/e(ighth), one per note":
        "durées : n(oire)/c(roche), une par note",
    "non-interactive mode (no UI)": "mode non interactif (sans UI)",
    "restore the stock APROM": "restaurer l'APROM d'origine",
    "ignore safety checks": "ignorer les contrôles de sécurité",
}


def setup():
    """Set the language from the argv, strip the i18n flags from sys.argv."""
    global _fr
    kept = [sys.argv[0]]
    for a in sys.argv[1:]:
        if a in ("-fr", "--fr"):
            _fr = True
        elif a in ("-en", "--en"):
            _fr = False
        elif a.startswith("--lang="):
            _fr = a.split("=", 1)[1].lower().startswith("fr")
        else:
            kept.append(a)
    sys.argv[:] = kept


def T(text, **kw):
    """Translate (if French mode) and format the string with the kwargs."""
    if _fr:
        text = FR.get(text, text)
    return text.format(**kw) if kw else text
