-- =============================================================================
-- Migration 010 — Colonne reminder_sent_at sur tracking_token
-- Permet de tracer l'envoi du rappel d'expiration (3 jours avant).
-- =============================================================================

ALTER TABLE tracking_token
  ADD COLUMN IF NOT EXISTS reminder_sent_at TIMESTAMPTZ DEFAULT NULL;
