# Deux interfaces de plus : Atelier et Carte

## Why

Comparer en conditions réelles deux partis opposés avant de choisir l'interface par défaut : la densité des outils professionnels, et une interface qui montre le cerveau comme un territoire.

## What Changes

- **Atelier** : arborescence, onglets, tableau de toutes les tâches filtré par écrit, liste « À traiter », barre d'état, palette de commandes, clavier partout.
- **Carte** : chaque lieu reçoit une surface selon ses tâches ouvertes et une teinte selon sa dernière activité ; on y entre en zoomant. Les décisions se prennent une par une, en plein écran. Une seule ligne sert à chercher, créer et parler à l'agent du lieu.
- Un choix unique à quatre entrées (Ancienne, Volets, Atelier, Carte), identique dans les paramètres de l'ancienne interface et des nouvelles.
- L'ancienne reste celle par défaut ; le téléphone ne change pas. Aucune route nouvelle.

## Capabilities

### Modified Capabilities

- `facades` : interface de bureau au choix.

## Impact

`interface/src/`, fichiers compilés `gb/web/nouvelle*`, paramètres de `gb/web/app.js`. Trois polices libres de plus (OFL), chargées par la seule interface qui les emploie.
