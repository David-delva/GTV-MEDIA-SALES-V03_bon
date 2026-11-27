# Correspondance SQL (ancien backend Express) → models Django

Les fichiers `legacy-express/db/001` → `010` sont remplacés par les models Django et leurs migrations
(`backend/<app>/migrations/0001_initial.py`). Les tables n'ont pas de `db_table` explicite :
leur nom est `<app>_<model>` en minuscules (ex. `catalog_format`, `quotes_quoterequest`).

## Fichier SQL → contenu

| Fichier SQL | Contenu | Devient |
|---|---|---|
| `001_initial_schema.sql` | format, rate_card, rate_card_line, audience_dataset, client, project, trigger `updated_at` | `catalog.Format`, `pricing.RateCard`, `pricing.RateCardLine`, `audience.AudienceDataset`, `crm.Client`, `projects.Project` ; `updated_at` géré par `TimeStampedModel` (plus de trigger) |
| `002_users.sql` | user | `accounts.User` (`AbstractBaseUser` + `PermissionsMixin`) |
| `003_full_schema.sql` | 24 tables métier | voir tableau par table ci-dessous |
| `004_public_visitor.sql` | `quote_request.project_id` nullable, `campaign_brief`, `plan_snapshot`, `rate_card_id`, index partiels | champs et `Meta.indexes` de `quotes.QuoteRequest` / `quotes.TrackingToken` |
| `005_admin_management.sql` | e-mail unique sans casse, ligne tarifaire unique sans support | `UniqueConstraint(Lower("email"))`, `UniqueConstraint(condition=Q(support__isnull=True))` |
| `006_admin_clients.sql` | `client.is_active` | champ `crm.Client.is_active` |
| `007_revoke_sessions_on_password_reset.sql` | `user.password_version` | supprimé : Django invalide les sessions au changement de mot de passe ou à la désactivation |
| `008_project_followups.sql` | `project_follow_up` | `projects.ProjectFollowUp` |
| `009_multi_active_rate_cards.sql` | `rate_card.is_default` + unicité + CHECK | champ + `UniqueConstraint` + `CheckConstraint` sur `pricing.RateCard` |
| `010_expiry_reminder.sql` | `tracking_token.reminder_sent_at` | champ `quotes.TrackingToken.reminder_sent_at` |

## Table SQL → model Django

| Table SQL | Model Django | Table PostgreSQL |
|---|---|---|
| `user` | `accounts.User` | `accounts_user` |
| `format` | `catalog.Format` | `catalog_format` |
| `support` | `catalog.Support` | `catalog_support` |
| `program` | `catalog.Program` | `catalog_program` |
| `slot` | `catalog.Slot` | `catalog_slot` |
| `format_support` | `catalog.FormatSupport` | `catalog_formatsupport` |
| `rate_card` | `pricing.RateCard` | `pricing_ratecard` |
| `rate_card_line` | `pricing.RateCardLine` | `pricing_ratecardline` |
| `discount_rule` | `pricing.DiscountRule` | `pricing_discountrule` |
| `coefficient` | `pricing.Coefficient` | `pricing_coefficient` |
| `audience_dataset` | `audience.AudienceDataset` | `audience_audiencedataset` |
| `scoring_weight_set` | `scoring.ScoringWeightSet` | `scoring_scoringweightset` |
| `client` | `crm.Client` | `crm_client` |
| `advertiser` | `crm.Advertiser` | `crm_advertiser` |
| `contact` | `crm.Contact` | `crm_contact` |
| `project` | `projects.Project` | `projects_project` |
| `project_follow_up` | `projects.ProjectFollowUp` | `projects_projectfollowup` |
| `simulation` | `projects.Simulation` | `projects_simulation` |
| `assistant_session` | `assistant.AssistantSession` | `assistant_assistantsession` |
| `assistant_answer` | `assistant.AssistantAnswer` | `assistant_assistantanswer` |
| `recommendation` | `assistant.Recommendation` | `assistant_recommendation` |
| `quote_request` | `quotes.QuoteRequest` | `quotes_quoterequest` |
| `quote` | `quotes.Quote` | `quotes_quote` |
| `quote_line` | `quotes.QuoteLine` | `quotes_quoteline` |
| `appointment` | `quotes.Appointment` | `quotes_appointment` |
| `message` | `quotes.Message` | `quotes_message` |
| `document` | `quotes.Document` | `quotes_document` |
| `tracking_token` | `quotes.TrackingToken` | `quotes_trackingtoken` |
| `setting` | `core.Setting` | `core_setting` |
| `audit_log` | `core.AuditLog` | `core_auditlog` |
| `analytics_event` | `core.AnalyticsEvent` | `core_analyticsevent` |
| `notification` | `core.Notification` | `core_notification` |
| `import_job` | `core.ImportJob` | `core_importjob` |

Classes de base communes (`core/models.py`) : `UUIDModel` (clé primaire UUID), `TimeStampedModel`
(`created_at` / `updated_at`), `SoftDeleteModel` (suppression logique).

## Moteurs métier (TypeScript → Python)

| Express (`legacy-express/src/engine/`) | Django |
|---|---|
| `scoringEngine.ts` | `backend/scoring/engine/scoring_engine.py` |
| `scoringEngineFull.ts` | `backend/scoring/engine/scoring_engine_full.py` |
| `simulationCalculator.ts` | `backend/projects/engine/simulation_calculator.py` |
| `simulatorEngine.ts` | `backend/projects/engine/simulator_engine.py` (+ copie côté frontend : `frontend/src/engine/simulatorEngine.ts`) |

> Vérifier le nom exact des tables avec `make sqlmigrate APP=<app> NAME=0001`.
