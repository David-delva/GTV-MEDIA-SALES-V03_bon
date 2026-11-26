# GTV-MEDIA-SALES

Plateforme commerciale interactive de vente d'espaces publicitaires.

## Structure

```
Projet/
├── package.json             Workspaces npm (un seul node_modules à la racine)
├── .env.example             Modèle des variables (backend + frontend), commité
├── .env                     Valeurs réelles et secrets (jamais commité)
├── .env.development         Surcharges du mode développement (sans secret)
├── backend/                 API Express + PostgreSQL
│   ├── db/                  Migrations SQL (001 → 010)
│   ├── src/
│   │   ├── config/          database.ts (pool pg) · env.ts (variables validées)
│   │   ├── routes/          index.ts (/api/health) · auth.routes.ts (/api/auth/*)
│   │   ├── services/        authService.ts (login, vérification des sessions)
│   │   ├── middleware/      authenticate/requireRole, errorHandler, attemptLimiter
│   │   ├── errors/          AppError
│   │   ├── scripts/         createUser.ts (création de comptes)
│   │   ├── engine/          Moteurs de scoring / simulation + tests Jest
│   │   ├── types/           Types TypeScript
│   │   ├── app.ts           Création de l'application Express
│   │   └── server.ts        Point d'entrée (écoute sur PORT)
│   └── package.json
└── frontend/                Interface React + Vite + Tailwind
    ├── public/              Images statiques
    ├── src/
    │   ├── components/  hooks/  pages/  services/  store/  utils/
    │   ├── engine/          simulatorEngine (calcul des prix côté client)
    │   ├── types/
    │   ├── AppRouter.tsx  main.tsx  index.css
    ├── index.html  vite.config.ts  tailwind.config.cjs
    └── package.json
```

## Démarrage

Un seul `node_modules`, à la racine (npm workspaces). Toutes les commandes se lancent depuis la racine :

```bash
npm install                          # installe backend + frontend (un seul node_modules)
cp .env.example .env                 # renseigner DB_USER, DB_PASSWORD, DJANGO_SECRET_KEY

npm run dev                # backend (:3000) + frontend (:5173) en parallèle
npm run dev:backend        # backend seul
npm run dev:frontend       # frontend seul (proxy /api -> :3000)
npm test                   # tests Jest (backend/engine)
npm run typecheck          # TypeScript backend + frontend
npm run build              # build des deux
npm start                  # lance le backend compilé
```

Ajouter une dépendance à un workspace précis :
```bash
npm install <paquet> -w backend
npm install <paquet> -w frontend
```

## Variables d'environnement

Un seul jeu de fichiers, à la racine, lu par Django (`backend/gtvmediasales/env.py`) et par Vite (`envDir: '..'`) :

| Fichier | Rôle | Commité |
|---|---|---|
| `.env.example` | modèle complet | oui |
| `.env` | valeurs réelles et secrets | non |
| `.env.development` | surcharges du mode développement | oui (sans secret) |
| `.env.production` | surcharges de production (optionnel) | non |

Priorité : variables du système > `.env.<mode>` > `.env`. Seules les variables `VITE_*` sont exposées au navigateur.

## Base de données

Créer la base puis appliquer les migrations dans l'ordre (`001` à `010`) :

```bash
createdb gtv_media_sales
for f in backend/db/*.sql; do psql -d gtv_media_sales -f "$f"; done
```

Le nom de la base se règle uniquement par `DB_NAME` dans `.env` (racine).

## Connexion (authentification)

`POST /api/auth/login` avec `{ "email", "password" }` renvoie `{ "data": { "token", "user" } }` (JWT HS256, durée `JWT_EXPIRES_IN`).
Les erreurs ont toujours la forme `{ "error": { "code", "message" } }` :
`VALIDATION_ERROR` (400), `INVALID_CREDENTIALS` (401), `ACCOUNT_DISABLED` (403), `TOO_MANY_ATTEMPTS` (429, en-tête `Retry-After`).

- `GET /api/auth/me` (en-tête `Authorization: Bearer <token>`) renvoie l'utilisateur courant.
- Chaque requête authentifiée revérifie le compte en base : un compte désactivé ou un mot de passe réinitialisé (`password_version`) révoque immédiatement les sessions existantes.
- 5 échecs par couple IP + email, ou 30 par IP, bloquent la connexion 15 minutes (limiteur en mémoire : un seul processus).
- Les connexions réussies, refusées et échouées sur un compte existant sont écrites dans `audit_log`.
- Pour protéger une route : `router.get('/x', authenticate(authService), requireRole('ADMIN'), handler)`.

### Créer le premier compte

```bash
npm run create-user -- --email admin@gtv.ga --name "Admin GTV" --role ADMIN
```
Sans `NEW_USER_PASSWORD` dans l'environnement, un mot de passe aléatoire est généré et affiché une seule fois.

## Espace d'administration

La route `/admin` est réservée au rôle `ADMIN`. Elle regroupe les indicateurs, la gestion des grilles tarifaires, des comptes, des projets et des demandes visiteurs. Les grilles restent modifiables uniquement en brouillon; l'activation archive la grille précédente. La désactivation d'un compte prend effet sur les requêtes suivantes et ne peut pas supprimer le dernier administrateur actif.

Après les migrations `001` à `004`, appliquer `backend/db/005_admin_management.sql` pour garantir l'unicité des adresses e-mail sans distinction de casse et des lignes tarifaires sans support associé.
